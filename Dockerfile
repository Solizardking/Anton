# One image for Fly and for local use: the built web app and the API on port 8000.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Built into the web app. The server needs the same value when it runs.
ARG DYNAMIC_ENVIRONMENT_ID=
RUN DYNAMIC_ENVIRONMENT_ID="$DYNAMIC_ENVIRONMENT_ID" npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ANTON_DATA_DIR=/data ANTON_STATIC_DIR=/app/static ANTON_HOST=0.0.0.0 ANTON_PORT=8000
WORKDIR /app
COPY pyproject.toml README.md ./
COPY anton/ anton/
COPY anton_api/ anton_api/
RUN pip install --no-cache-dir ".[server]"
COPY --from=web /web/dist /app/static
COPY deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh && useradd -m app && mkdir -p /data && chown app:app /data
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
