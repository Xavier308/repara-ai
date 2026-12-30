# Repara AI

Diagnóstico de máquinas con sus propios manuales: historial de fallas, búsqueda híbrida y un asistente que cita manual y página.

**Estado:** F0, la base del proyecto. Todavía no hay cuentas, máquinas ni asistente.

## Arquitectura

```
React (estático) ──► FastAPI ──► Postgres (datos, pgvector, cola de trabajos)
                                    ▲
                        Worker ─────┘
```

Web y worker usan la misma imagen de Docker con distinto comando. La cola vive en Postgres, sin Redis.

## Correr todo con Docker

```bash
docker compose up --build
```

La app queda en http://localhost:8000 y la documentación de la API en http://localhost:8000/api/docs.

## Desarrollo

Requiere [uv](https://docs.astral.sh/uv/) y Node 22.

```bash
docker compose up -d db
cp .env.example backend/.env

cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn repara.main:app --reload    # terminal 1
uv run python -m repara.worker             # terminal 2

cd frontend
npm install
npm run dev                                # terminal 3, http://localhost:5173
```

Tests (la base de tests se crea una sola vez):

```bash
docker compose exec db createdb -U repara repara_test
cd backend && uv run pytest
```

Nueva migración: `uv run alembic revision --autogenerate -m "descripcion"`.

## Desplegar en Railway

La infraestructura está en `.railway/railway.ts`: Postgres, web y worker. Requiere la CLI de Railway 5.42.1 o posterior.

```bash
npm install --prefix .railway
railway login
railway init                # crea el proyecto y enlaza esta carpeta
railway config plan         # muestra los cambios sin aplicarlos
railway config apply
railway domain --service web
```

Railway necesita acceso al repositorio de GitHub. Después, cada push a `main` despliega solo.
