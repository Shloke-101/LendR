# Build context is the repository root (see docker-compose files), so the image can
# also bundle the worker agent as a download for members.

FROM node:20-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Downloadable worker: https://<domain>/downloads/lendr-worker.zip
FROM alpine:3.20 AS worker-zip
RUN apk add --no-cache zip
WORKDIR /pkg/lendr-worker
COPY worker/*.py ./
COPY worker/requirements.txt /tmp/requirements.txt
COPY worker/WORKER_README.txt ./README.txt
# Ship only runtime dependencies (no test tooling).
RUN grep -viE '^pytest' /tmp/requirements.txt > requirements.txt \
 && cd /pkg && zip -qr lendr-worker.zip lendr-worker

FROM nginx:1.27-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY --from=worker-zip /pkg/lendr-worker.zip /usr/share/nginx/html/downloads/lendr-worker.zip
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
