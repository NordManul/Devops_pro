"""Локальный REST API для анализа копии истории Chromium."""

from __future__ import annotations

import logging
import os
import pickle
import shutil
import tempfile
from contextlib import asynccontextmanager, nullcontext
from http import HTTPStatus
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from api.metrics import install_metrics
from browser_threat_detector.analysis.analyzer import DEFAULT_THRESHOLD, analyze_history
from browser_threat_detector.analysis.url_model import URLModel
from browser_threat_detector.ingestion.history_reader import HistoryError, read_history

ROOT = Path(__file__).resolve().parents[1]
DEMO_PATH = ROOT / "data/demo/demo_history.sqlite"
BUNDLED_MODEL = ROOT / "models/url-phishing-v1.json.gz"
DASHBOARD = ROOT / "dashboard"
DEFAULT_MAX_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_ROWS = 5000
MULTIPART_OVERHEAD = 64 * 1024
logger = logging.getLogger(__name__)

try:
    from opentelemetry import trace
except ImportError:
    tracer = None
else:
    tracer = trace.get_tracer(__name__)


class BodyTooLarge(MultiPartException):
    pass


def _positive_int(name: str, default: int) -> int:
    value = int(os.environ.get(name, default))
    if value < 1:
        raise ValueError(f"{name} must be positive")
    return value


async def _limited_body(request: Request, limit: int):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise BodyTooLarge("Upload exceeds the configured limit")
        yield chunk


def _history_span(name: str):
    if tracer is None:
        return nullcontext()
    return tracer.start_as_current_span(
        name, record_exception=False, set_status_on_exception=False
    )


def _analyze_path(
    path, mode, filename, model, threshold, max_rows, max_bytes, duration
):
    with duration.labels(mode=mode).time():
        with _history_span("history.read_sqlite"):
            result = read_history(path, max_rows=max_rows, max_bytes=max_bytes)
        with _history_span("history.analyze"):
            payload = analyze_history(result, model, threshold=threshold)
    payload["source"] = {
        "filename": filename,
        "size_bytes": path.stat().st_size,
        "mode": mode,
    }
    return payload


def _analyze_upload(upload, model, threshold, max_rows, max_bytes, duration):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "upload.sqlite"
        with _history_span("history.copy_upload"), path.open("wb") as target:
            shutil.copyfileobj(upload.file, target)
        return _analyze_path(
            path,
            "upload",
            upload.filename,
            model,
            threshold,
            max_rows,
            max_bytes,
            duration,
        )


def _error(status: HTTPStatus, code: str, detail: str):
    return JSONResponse(status_code=status, content={"error": code, "detail": detail})


def create_app(model=None, model_path: str | None = None) -> FastAPI:
    max_bytes = _positive_int("HISTORY_MAX_BYTES", DEFAULT_MAX_BYTES)
    max_rows = _positive_int("HISTORY_MAX_ROWS", DEFAULT_MAX_ROWS)
    threshold_override = os.environ.get("PREDICTION_THRESHOLD")
    threshold = float(threshold_override) if threshold_override is not None else None
    if threshold is not None and not 0 <= threshold <= 1:
        raise ValueError("PREDICTION_THRESHOLD must be between 0 and 1")
    demo_path = Path(os.environ.get("DEMO_HISTORY_PATH", DEMO_PATH))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.model = model
        path = Path(model_path or os.environ.get("MODEL_PATH") or BUNDLED_MODEL)
        if model is None:
            try:
                if path.suffixes[-2:] == [".json", ".gz"]:
                    app.state.model = URLModel.load(path)
                else:
                    # Only use pickle artifacts from a trusted local source.
                    with path.open("rb") as handle:
                        candidate = pickle.load(handle)
                    if not callable(getattr(candidate, "predict_proba", None)):
                        raise TypeError("The classifier must implement predict_proba")
                    app.state.model = candidate
            except Exception:
                logger.warning("Unable to load the configured URL classifier")
        default = (
            app.state.model.threshold
            if isinstance(app.state.model, URLModel)
            else DEFAULT_THRESHOLD
        )
        app.state.prediction_threshold = default if threshold is None else threshold
        yield

    app = FastAPI(title="Browser History Analyzer", version="1.0.0", lifespan=lifespan)
    analysis_duration = install_metrics(app)
    app.mount(
        "/dashboard/static",
        StaticFiles(directory=DASHBOARD / "static"),
        name="dashboard-static",
    )

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(
            DASHBOARD / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'self'; base-uri 'none'; form-action 'self'",
            },
        )

    app.state.model = model

    @app.exception_handler(HistoryError)
    async def history_error(_request: Request, exc: HistoryError):
        return _error(exc.http_status, exc.code, str(exc))

    @app.get("/health")
    def health():
        return {"status": "ok", "model_loaded": app.state.model is not None}

    @app.post(
        "/api/analyze",
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "required": ["file"],
                            "properties": {
                                "file": {"type": "string", "format": "binary"}
                            },
                        }
                    }
                },
            }
        },
    )
    async def analyze(request: Request):
        content_type, _ = parse_options_header(request.headers.get("content-type"))
        if content_type != b"multipart/form-data":
            return _error(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                "file_required",
                "Укажите файл в поле file",
            )

        limit = max_bytes + MULTIPART_OVERHEAD
        content_length = request.headers.get("content-length", "")
        if (
            content_length.isascii()
            and content_length.isdecimal()
            and int(content_length) > limit
        ):
            raise BodyTooLarge("Upload exceeds the configured limit")

        try:
            form = await MultiPartParser(
                request.headers,
                _limited_body(request, limit),
                max_files=1,
                max_fields=1,
            ).parse()
        except BodyTooLarge:
            raise
        except (MultiPartException, MultipartParseError):
            return _error(
                HTTPStatus.BAD_REQUEST,
                "invalid_multipart",
                "Не удалось прочитать загрузку",
            )

        try:
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                return _error(
                    HTTPStatus.UNPROCESSABLE_ENTITY,
                    "file_required",
                    "Укажите файл в поле file",
                )
            if upload.size is not None and upload.size > max_bytes:
                raise BodyTooLarge("Upload exceeds the configured limit")
            return await run_in_threadpool(
                _analyze_upload,
                upload,
                app.state.model,
                app.state.prediction_threshold,
                max_rows,
                max_bytes,
                analysis_duration,
            )
        finally:
            await form.close()

    @app.exception_handler(BodyTooLarge)
    async def upload_too_large(_request: Request, _exc: BodyTooLarge):
        return _error(
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            "history_too_large",
            f"Размер файла превышает лимит {max_bytes} байт",
        )

    @app.get("/api/demo")
    def demo():
        if not demo_path.is_file():
            return _error(
                HTTPStatus.NOT_FOUND,
                "demo_not_found",
                "Демонстрационная история не найдена",
            )
        return _analyze_path(
            demo_path,
            "demo",
            demo_path.name,
            app.state.model,
            app.state.prediction_threshold,
            max_rows,
            max_bytes,
            analysis_duration,
        )

    return app


app = create_app()
