#!/bin/bash
# Replaces the database by a backup. It saves the current database first.
#
#     sudo bash deploy/restore.sh /var/backups/cf-coach/cf-coach-2027-01-31_211700.dump
set -euo pipefail
file="$(realpath "${1:?Give the backup file.}")"
[[ -f "$file" ]] || { echo "$file does not exist."; exit 1; }
cd "$(dirname "$0")/.."

docker compose up -d --wait db
bash deploy/backup.sh
docker compose stop backend
docker compose exec -T db sh -c 'dropdb -U "$POSTGRES_USER" --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error' < "$file"
docker compose up -d --wait
echo "Restored $file."
