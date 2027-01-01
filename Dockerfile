FROM node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS frontend
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build
FROM python:3.12-alpine3.25@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
LABEL org.opencontainers.image.version="0.7.8-beta.1"
ARG APP_UID=1000
ARG APP_GID=1000
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend SPDTAG_STATIC_DIR=/app/frontend/dist SPDTAG_DATA_DIR=/data SPDTAG_MUSIC_DIR=/music SPDTAG_PORT=8080
RUN apk upgrade --no-cache && apk add --no-cache --upgrade chromaprint ca-certificates tzdata 'krb5-libs>=1.22.5-r0' 'sqlite-libs>=3.54.1-r1' 'busybox>=1.38.0-r13' 'busybox-binsh>=1.38.0-r13' 'ssl_client>=1.38.0-r13' \
    && addgroup -g "$APP_GID" spdtag && adduser -D -H -u "$APP_UID" -G spdtag -h /data -s /sbin/nologin spdtag \
    && mkdir -p /app /data /music && chown "$APP_UID:$APP_GID" /data /music
WORKDIR /app
COPY requirements.txt requirements.lock.txt LICENSE NOTICE.md ./
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt -c requirements.lock.txt
COPY backend/ backend/
COPY --from=frontend /src/dist frontend/dist
# A private host checkout can have mode 0700 directories / 0600 files.
# Normalize only immutable application code/assets, never /data or /music.
RUN chmod -R a+rX /app/backend /app/frontend/dist
USER spdtag
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s CMD ["python", "-m", "spdsongtag.healthcheck"]
CMD ["python","-m","spdsongtag"]
