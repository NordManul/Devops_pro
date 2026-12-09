from time import perf_counter

from fastapi import FastAPI, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)

MONITORED_ROUTES = {"/health", "/api/demo", "/api/analyze"}


def install_metrics(app: FastAPI) -> Histogram:
    registry = CollectorRegistry()
    requests = Counter(
        "api_http_requests_total",
        "Completed HTTP requests",
        ("route", "status"),
        registry=registry,
    )
    duration = Histogram(
        "api_http_request_duration_seconds",
        "HTTP request duration in seconds",
        ("route",),
        registry=registry,
    )

    analysis_duration = Histogram(
        "api_history_analysis_duration_seconds",
        "SQLite read and analysis duration in seconds",
        ("mode",),
        registry=registry,
    )

    @app.middleware("http")
    async def record_request(request: Request, call_next):
        route = request.url.path
        if route not in MONITORED_ROUTES:
            return await call_next(request)

        started = perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            requests.labels(route=route, status=str(status)).inc()
            duration.labels(route=route).observe(perf_counter() - started)

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(
            generate_latest(registry),
            headers={"Content-Type": CONTENT_TYPE_LATEST},
        )

    return analysis_duration
