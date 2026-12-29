#!/bin/bash
# Saves the database in /var/backups/cf-coach and deletes backups older than 7 days.
set -euo pipefail
cd "$(dirname "$0")/.."

FOLDER="${BACKUP_FOLDER:-/var/backups/cf-coach}"
umask 077 # only root can read the files
mkdir -p "$FOLDER"
file="$FOLDER/cf-coach-$(date -u +%Y-%m-%d_%H%M%S).dump"

# The database container knows its own user and database names.
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "$file.part"
# Can it be read? An error must not leave a file that looks like a good backup.
docker compose exec -T db pg_restore --list < "$file.part" > /dev/null
mv "$file.part" "$file"
find "$FOLDER" -name "cf-coach-*.dump*" -mtime +6 -delete
echo "Saved $file ($(du -h "$file" | cut -f1))."
