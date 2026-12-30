# --- Frontend ---
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Dependencias de Python ---
FROM python:3.13-slim AS deps
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev

# --- Imagen final: la misma para web y worker, solo cambia el comando ---
FROM python:3.13-slim
ENV PATH="/app/backend/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app/backend
RUN useradd --system --no-create-home repara
COPY --from=deps /app/backend/.venv ./.venv
COPY backend/ ./
COPY --from=frontend /app/frontend/dist /app/frontend/dist
USER repara
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn repara.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
