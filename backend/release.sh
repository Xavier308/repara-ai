#!/bin/sh
# Corre antes de cada deploy: migraciones y templates de ejemplo.
set -e
alembic upgrade head
python -m repara.seed
