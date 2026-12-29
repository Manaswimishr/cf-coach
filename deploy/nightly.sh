#!/bin/bash
# Started by /etc/cron.d/cf-coach every night. The result is in /var/log/cf-coach-nightly.log
set -euo pipefail
cd "$(dirname "$0")/.."

bash deploy/backup.sh
docker compose run --rm -T tools python scripts/clean_up.py
