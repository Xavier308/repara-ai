# Repara AI

Diagnóstico de máquinas con sus propios manuales: historial de fallas, búsqueda híbrida y un asistente que cita manual y página.

**Estado:** F2. La API tiene cuentas (también de invitado), máquinas, issues, soluciones, pasos, archivos y cinco máquinas de ejemplo que cada usuario puede personalizar. Todavía no hay pantallas ni asistente.

## Arquitectura

```
React (estático) ──► FastAPI ──► Postgres (datos, pgvector, cola de trabajos)
                                    ▲
                        Worker ─────┘
```

Web y worker usan la misma imagen de Docker con distinto comando. La cola vive en Postgres, sin Redis.

### Templates

Las máquinas de ejemplo son templates compartidos y de solo lectura. Al personalizar uno se crea **una sola fila** que hereda sus issues por query. Un issue se copia solo cuando el usuario lo edita, así que:

- Nunca aparece la misma máquina dos veces.
- Las mejoras a un template llegan a todos, sin pisar lo que cada uno editó.

Los datos están en `backend/repara/seed/templates.json` y se aplican en cada deploy.

### Archivos

El navegador sube directo al bucket, sin pasar por la API:

1. `POST /api/files/presign` valida permisos, tipo, tamaño y cuota, y devuelve una firma válida 15 minutos.
2. El navegador envía el archivo al bucket con esa firma.
3. `POST /api/files/{id}/complete` comprueba el contenido y lo hace visible.

Al borrar una máquina, un issue o un paso, el worker borra sus archivos del bucket. También limpia las subidas que nunca se confirmaron.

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
uv run python -m repara.seed                # máquinas de ejemplo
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

La infraestructura está en `.railway/railway.ts`: Postgres, bucket, web y worker. Requiere la CLI de Railway 5.42.1 o posterior.

```bash
npm install --prefix .railway
railway login
railway init                # crea el proyecto y enlaza esta carpeta
railway config plan         # muestra los cambios sin aplicarlos
railway config apply
railway domain --service web
```

Railway necesita acceso al repositorio de GitHub. Después, cada push a `main` despliega solo.
