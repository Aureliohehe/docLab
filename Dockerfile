FROM node:24-bookworm-slim AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.12-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-chi-sim \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev
COPY backend/alembic.ini ./
COPY backend/doclab ./doclab
COPY backend/migrations ./migrations
COPY --from=frontend /src/dist /app/web
RUN install -d -m 0700 -o 10001 -g 10001 /data
USER 10001:10001
ENV DOCLAB_DATA_DIR=/data DOCLAB_STATIC_DIR=/app/web DOCLAB_WORKSPACE_MODE=browser PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "doclab.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
