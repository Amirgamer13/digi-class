#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -f .env ]; then echo "Missing .env"; exit 1; fi
set -a
. ./.env
set +a
mkdir -p backups
stamp="$(date +%Y%m%d-%H%M%S)"
docker compose exec -T db pg_dump -U "${POSTGRES_USER:-digiclass}" "${POSTGRES_DB:-digiclass}" > "backups/digiclass-${stamp}.sql"
echo "Backup written to backups/digiclass-${stamp}.sql"
