#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env. Edit POSTGRES_PASSWORD before starting."
  exit 1
fi
docker compose up -d --build
echo "DigiClass is starting. Open http://localhost:${DIGICLASS_PORT:-8080}"
