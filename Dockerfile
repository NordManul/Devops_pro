FROM python:3.13-slim AS runtime

WORKDIR /app

COPY requirements-api.txt .
RUN python -m pip install --no-cache-dir -r requirements-api.txt

COPY src/ ./src/
COPY api/ ./api/
COPY dashboard/index.html ./dashboard/
COPY dashboard/static/ ./dashboard/static/
COPY models/url-phishing-v1.json.gz ./models/url-phishing-v1.json.gz
COPY data/demo/demo_history.sqlite ./data/demo/demo_history.sqlite
ENV PYTHONPATH=/app/src

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --create-home --shell /usr/sbin/nologin app
USER app:app

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS tracing
USER root
COPY requirements-tracing.txt .
RUN python -m pip install --no-cache-dir -r requirements-tracing.txt \
    && python -m pip check
USER app:app
ENV OTEL_TRACES_EXPORTER=none \
    OTEL_METRICS_EXPORTER=none \
    OTEL_LOGS_EXPORTER=none
CMD ["opentelemetry-instrument", "python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS app
