# Image unique pour le scraper et l'API (qui sert aussi le build du dashboard).
FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.13-slim AS app
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
# --no-dev en production ; l'image e2e passe UV_EXTRA= pour avoir httpx (faux proxies).
ARG UV_EXTRA=--no-dev
RUN uv sync --frozen $UV_EXTRA --no-install-project
COPY src/ src/
RUN uv sync --frozen $UV_EXTRA
COPY --from=web /web/dist /app/web/dist
RUN useradd --system --uid 10001 vscan
USER vscan
ENV PATH=/app/.venv/bin:$PATH VSCAN_WEB_DIST=/app/web/dist
CMD ["vscan-api"]
