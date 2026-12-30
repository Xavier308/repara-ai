# Repara AI

Reconstrucción de RepairMate (https://github.com/Xavier308/RepairMate_2025, Django + React) para diagnosticar máquinas con sus manuales. Proyecto de portafolio: un recruiter debe poder crear una cuenta y probarlo. Responde a Xavier en español.

## Stack
- `backend/`: FastAPI, SQLAlchemy 2 async (asyncpg), Alembic, uv. Python 3.13.
- `backend/repara/worker.py`: worker sobre la tabla `jobs` de Postgres. Entrega al menos una vez, así que los handlers deben ser idempotentes.
- `frontend/`: React + Vite + TypeScript + TanStack Query. FastAPI sirve el build.
- Una sola imagen de Docker para web y worker.
- Railway con `.railway/railway.ts`. No crear `railway.json` ni `railway.toml`: Railway los retiró.

## Comandos
Desde `backend/`, con `docker compose up -d db` corriendo:
- `uv run pytest` (usa la base `repara_test`; ver README)
- `uv run ruff check . && uv run ruff format --check .`
- `uv run alembic upgrade head` y `uv run alembic check`

Desde `frontend/`: `npm run build` (incluye chequeo de tipos).

## Decisiones tomadas
- Solo usuarios. Sin organizaciones ni `org_id`.
- Se empieza con datos de ejemplo; no se migra la base vieja.
- Todo en Railway: Postgres con pgvector y Storage Buckets (S3). Sin AWS ni Redis.
- LLM por OpenRouter con modelos de pago baratos. Embeddings locales con FastEmbed, `multilingual-e5-small`.
- Una sola librería de íconos: `lucide-react`.

## Reglas
- Los listados van paginados y sin N+1: máximo 5 queries por request, con un test que las cuente.
- Todo acceso a datos filtra por el usuario actual. Un recurso ajeno responde 404, y hay un test por recurso.
- Cada cambio de modelo lleva su migración.
- GitHub Actions está desactivado (solo corre a mano). Antes de cada PR hay que correr todos los comandos de arriba; Railway valida la imagen de Docker al desplegar.
- Trabajar en una rama por fase y abrir un PR; no hacer push directo a `main`.

## Fases
- F0 base (hecha)
- F1 auth, modelo de datos, CRUD y archivos (hecha)
- **F2 templates copy-on-write y seed (siguiente)**
- F3 búsqueda híbrida
- F4 frontend portado
- F5 ingesta de PDFs con OCR
- F6 asistente con citas
- F7 evaluación y README

## Cómo está organizado `backend/repara/`
- `security.py`: contraseñas, JWT, `CurrentUser` y límites por IP (en memoria: un solo proceso web).
- `access.py`: `get_owned` y `owned`. Usarlos en todo endpoint que toque datos de una máquina.
- `machines.py`, `files.py`, `auth.py`: endpoints. `schemas.py`: entradas y salidas.
- `storage.py`: bucket. Borrar una fila de `files` encola el borrado del objeto con un trigger (migración 0002), así que nunca hay que borrar objetos a mano.

## F2
- `POST /api/machines/{template_id}/fork`: idempotente; crea solo una fila en `machines` con `forked_from_id`. No copia issues.
- Un fork hereda por query los issues del template. Editar uno heredado crea un issue propio con `overrides_issue_id`.
- `GET /api/machines?tab=templates` excluye los que el usuario ya personalizó.
- Los templates son de solo lectura para los usuarios.
- Seed idempotente a partir de `repairmate_backend/api/management/commands/machine_data/` del repo viejo (Haas, Bambu, Cobas, ARS, Breville).
