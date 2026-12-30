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
- Trabajar en una rama por fase y abrir un PR; no hacer push directo a `main`.

## Fases
- F0 base (hecha)
- **F1 auth, modelo de datos, CRUD y archivos (siguiente)**
- F2 templates copy-on-write y seed
- F3 búsqueda híbrida
- F4 frontend portado
- F5 ingesta de PDFs con OCR
- F6 asistente con citas
- F7 evaluación y README

## F1
**Modelo**
- `users`: email único sin distinguir mayúsculas (NULL en invitados), password_hash (NULL en invitados), is_guest, created_at.
- `machines`: owner_id (NULL solo en templates), forked_from_id NULL, is_template, name, model, series, manufacturer, category, department, machine_type, description, created_at. `UNIQUE (owner_id, forked_from_id)`.
- `issues`: machine_id, created_by, title, description, keywords text[], overrides_issue_id NULL.
- `solutions`: issue_id, title, description, difficulty, est_time.
- `steps`: solution_id, position, text.
- `files`: owner_id, storage_key, mime, size y tres FK reales NULL (machine_id, issue_id, step_id) con un CHECK de que exactamente una tiene valor.
- `search` y `embedding` se agregan en F3, no antes.

**API**
- `POST /api/auth/register`, `/api/auth/login`, `/api/auth/guest` y `GET /api/auth/me`. JWT con `JWT_SECRET` (obligatorio, sin valor por defecto) y contraseñas con Argon2. Límite por IP en registro e invitado.
- `GET /api/machines?q=&page=`: ligero, con `issue_count` y `thumbnail_url`, sin issues anidados.
- `GET /api/machines/{id}`: detalle con issues, soluciones y pasos usando `selectinload`.
- CRUD de máquinas, issues, soluciones y pasos.
- `POST /api/files/presign`: subida directa al bucket. Validar tipo y tamaño, y confirmar el objeto antes de guardarlo como disponible.

**Infraestructura:** agregar el bucket y `JWT_SECRET` a `.railway/railway.ts`. Verificar en la documentación de Railway cómo se referencian las credenciales del bucket.

**Terminado cuando:** pasan los tests (aislamiento entre usuarios y conteo de queries incluidos), `alembic check` está limpio y el CI está en verde.

El fork de templates es F2; las pantallas son F4.
