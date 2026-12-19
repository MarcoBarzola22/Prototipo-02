# Build context: raíz del repo (ver docker-compose.yml y .dockerignore).
FROM python:3.12.16-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MIGRATIONS_DIR=/app/migrations
WORKDIR /app

# OCR local (Tesseract + español). Sin servicios externos.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa \
    && rm -rf /var/lib/apt/lists/*

COPY api/pyproject.toml ./
COPY api/app ./app
RUN pip install --no-cache-dir . && useradd --system --uid 10001 app
COPY db/migrations ./migrations

# Tests: solo con `docker compose --profile test run --rm tests`. La imagen de la API no lleva pytest.
FROM base AS test
RUN pip install --no-cache-dir ".[test]"
COPY api/tests ./tests
ENV COVERAGE_FILE=/tmp/.coverage
USER app
CMD ["pytest", "--cov=app.validators", "--cov-report=term-missing", "--cov-fail-under=100"]

FROM base AS api
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
