#!/bin/bash
# Cria os bancos auxiliares no primeiro start do Postgres.
# O WA-AKG usa MySQL (container próprio), então não entra aqui.
# Roda via /docker-entrypoint-initdb.d apenas com o volume vazio.
set -euo pipefail

for db in n8n nod; do
  exists="$(psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres -tAc \
    "SELECT 1 FROM pg_database WHERE datname = '${db}'")"
  if [[ "$exists" == "1" ]]; then
    echo "banco ${db} já existe, pulando"
  else
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres -c "CREATE DATABASE ${db}"
  fi
done
