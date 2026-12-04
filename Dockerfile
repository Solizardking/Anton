# Single image: builds the frontend, serves it and the API from one uvicorn on :8000.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ARISTOTLE_MODE=mock ARISTOTLE_APP_DATA_DIR=/data ARISTOTLE_APP_STATIC_DIR=/app/static \
    ARISTOTLE_APP_HOST=0.0.0.0 ARISTOTLE_APP_PORT=8000
WORKDIR /app
COPY pyproject.toml README.md ./
COPY aristotle_solana/ aristotle_solana/
COPY aristotle_api/ aristotle_api/
RUN pip install --no-cache-dir ".[server]"
COPY --from=web /web/dist /app/static
RUN useradd -m app && mkdir -p /data && chown app /data
USER app
EXPOSE 8000
CMD ["python", "-m", "aristotle_api"]
