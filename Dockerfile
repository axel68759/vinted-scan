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
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ src/
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist /app/web/dist
RUN useradd --system --uid 10001 vscan
USER vscan
ENV PATH=/app/.venv/bin:$PATH VSCAN_WEB_DIST=/app/web/dist
CMD ["vscan-api"]

# Image de bout en bout : la même, plus les dépendances de dev et le faux Vinted (tests/).
FROM app AS e2e
USER root
RUN uv sync --frozen
COPY tests/ tests/
USER vscan
