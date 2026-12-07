# syntax=docker/dockerfile:1

# ---- 1. build the web app (one self-contained aiki.html) ----
FROM python:3.12-slim AS web
WORKDIR /web
COPY web/build.py ./
COPY web/src ./src
RUN python build.py

# ---- 2. the server image ----
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY server/requirements.txt ./
RUN pip install -r requirements.txt
COPY server/ ./
COPY --from=web /web/dist/aiki.html /app/web/aiki.html
RUN useradd --create-home --uid 10001 aiki && mkdir -p /data/files && chown -R aiki /data /app
USER aiki
ENV ENV=prod WEB_FILE=/app/web/aiki.html STORAGE_DIR=/data/files PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/healthz',timeout=4)"
# Migrations run on start (AUTO_MIGRATE). The proxy flags make the real client IP visible behind Render, Fly, nginx, etc.
CMD ["sh", "-c", "exec uvicorn aiki.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
