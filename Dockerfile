# Build the React bundle from source so the image always contains the matching UI.
FROM node:22-alpine AS frontend-builder
WORKDIR /app
COPY static ./static
COPY web/package*.json ./web/
COPY web/src ./web/src
WORKDIR /app/web
RUN npm ci --no-audit --no-fund \
    && npm run build

# Small Python runtime image.
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    HOST=0.0.0.0
WORKDIR /app

COPY requirements.txt requirements-hosting.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements-hosting.txt \
    && groupadd --system uems \
    && useradd --system --gid uems --home-dir /app --shell /usr/sbin/nologin uems

COPY --chown=uems:uems . .
COPY --from=frontend-builder --chown=uems:uems /app/static ./static
RUN mkdir -p /app/data && chown -R uems:uems /app

USER uems
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8000')+'/healthz', timeout=3)" || exit 1

# One worker is intentional: import-preview tokens are held in process memory.
CMD ["sh", "-c", "exec gunicorn --workers 1 --threads 8 --timeout 120 --graceful-timeout 30 --bind 0.0.0.0:${PORT} run:app"]
