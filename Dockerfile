FROM python:3.13-slim

WORKDIR /app

COPY requirements-api.txt .
RUN python -m pip install --no-cache-dir -r requirements-api.txt

COPY src/ ./src/
ENV PYTHONPATH=/app/src
