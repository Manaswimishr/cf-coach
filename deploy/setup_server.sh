#!/bin/bash
# Prepares a new Ubuntu server (22.04 or newer). Run it once, in the project folder:
#
#     sudo bash deploy/setup_server.sh https://your-domain.example
#
# It installs Docker and gVisor, writes .env and starts a backup every night. Safe to repeat: an
# existing .env is never changed.
set -euo pipefail
cd "$(dirname "$0")/.."

APP_URL="${1:-}"
if [[ $EUID -ne 0 ]]; then echo "Please run this with sudo."; exit 1; fi
if [[ ! "$APP_URL" =~ ^https://[a-z0-9.-]+$ ]]; then
    echo "Give the address of the app, without a slash at the end:"
    echo "sudo bash deploy/setup_server.sh https://your-domain.example"
    exit 1
fi

echo "== Programs"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
# unattended-upgrades installs security updates of Ubuntu by itself.
apt-get install -yq ca-certificates curl cron git openssl unattended-upgrades zstd
if ! command -v docker > /dev/null; then
    # From Docker itself: https://docs.docker.com/engine/install/ubuntu/
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc]" \
        "https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
        > /etc/apt/sources.list.d/docker.list
    apt-get update -q
    apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

echo "== gVisor, the second wall around strangers' code"
bash deploy/install_gvisor.sh
if [[ ! -f /etc/docker/daemon.json ]]; then
    # The "local" log driver deletes old logs, so that they cannot fill the disk.
    cat > /etc/docker/daemon.json << 'JSON'
{
  "log-driver": "local",
  "runtimes": { "runsc": { "path": "/opt/gvisor/runsc" } }
}
JSON
    service docker restart
elif ! grep -q /opt/gvisor/runsc /etc/docker/daemon.json; then
    echo "/etc/docker/daemon.json exists already. Add the runtime \"runsc\" to it by hand:"
    echo '  "runtimes": { "runsc": { "path": "/opt/gvisor/runsc" } }'
    exit 1
fi

echo "== Settings"
if [[ ! -f .env ]]; then
    (umask 077; cat > .env << ENV
# Secrets. Only root can read this file. After a change: sudo docker compose up -d --wait
POSTGRES_USER=cfcoach
POSTGRES_PASSWORD=$(openssl rand -hex 24)
POSTGRES_DB=cfcoach
APP_URL=$APP_URL
COMPOSE_FILE=docker-compose.yml:docker-compose.server.yml

# The switch of the public visualizer: true or false
VISUALIZER_ENABLED=false

GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
CODEFORCES_CLIENT_ID=
CODEFORCES_CLIENT_SECRET=
ENV
    )
    echo "Wrote .env with a new database password."
else
    echo ".env exists already and was not changed."
fi

echo "== Every night at 21:17 UTC: backup and clean-up"
cat > /etc/cron.d/cf-coach << CRON
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
17 21 * * * root bash "$PWD/deploy/nightly.sh" > /var/log/cf-coach-nightly.log 2>&1
CRON

echo
echo "Ready. Next: put your keys into .env (sudo nano .env), then run: sudo bash deploy/deploy.sh"
