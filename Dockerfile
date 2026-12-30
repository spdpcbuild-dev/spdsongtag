FROM node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS frontend
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
LABEL org.opencontainers.image.version="0.7.6-beta.1"
ARG APP_UID=1000
ARG APP_GID=1000
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend SPDTAG_STATIC_DIR=/app/frontend/dist SPDTAG_DATA_DIR=/data SPDTAG_MUSIC_DIR=/music SPDTAG_PORT=8080
RUN apt-get update && apt-get install -y --no-install-recommends libchromaprint-tools ca-certificates && rm -rf /var/lib/apt/lists/* \
    && groupadd -g "$APP_GID" spdtag && useradd --no-log-init -u "$APP_UID" -g "$APP_GID" -d /data -s /usr/sbin/nologin spdtag \
    && mkdir -p /app /data /music && chown "$APP_UID:$APP_GID" /data /music
WORKDIR /app
COPY requirements.txt requirements.lock.txt LICENSE NOTICE.md ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements.lock.txt
COPY backend/ backend/
COPY --from=frontend /src/dist frontend/dist
# A private host checkout can have mode 0700 directories / 0600 files.
# Normalize only immutable application code/assets, never /data or /music.
RUN chmod -R a+rX /app/backend /app/frontend/dist
USER spdtag
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s CMD ["python", "-m", "spdsongtag.healthcheck"]
CMD ["python","-m","spdsongtag"]
