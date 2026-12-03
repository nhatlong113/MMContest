# SmartMarket AI — one container: FastAPI backend + built React frontend (Render free tier, ≤ 512 MB RAM).
FROM node:22.11-bookworm-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    OMP_NUM_THREADS=1 MALLOC_ARENA_MAX=2
RUN pip install --no-cache-dir uv==0.5.11
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
COPY data/ /app/data/
COPY models/ /app/models/
COPY --from=web /app/frontend/dist /app/frontend/dist
ENV FRONTEND_DIST=/app/frontend/dist DATA_DIR=/app/data MODELS_DIR=/app/models APP_ENV=production COOKIE_SECURE=true
EXPOSE 8000
CMD ["sh", "-c", "exec /app/backend/.venv/bin/uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
