#!/bin/bash
# Gets the newest code and starts it. Use it for the first start and for every update:
#
#     sudo bash deploy/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

# In a function, so that bash has read everything before "git pull" may change this file.
main() {
    git pull --ff-only
    bash deploy/install_gvisor.sh
    docker compose build --pull
    docker compose up -d --wait --remove-orphans
    docker image prune --force > /dev/null # the old versions
    bash deploy/check_sandbox.sh
    docker compose ps
}

main
exit
