#!/bin/bash
# Checks on this server that C++ code runs inside gVisor, and that GDB works there. The public
# visualizer may be switched on only if this ends with "OK".
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "NOT OK: $1. Keep VISUALIZER_ENABLED=false."; exit 1; }

docker compose config | grep -q "SANDBOX_RUNTIME: runsc" || fail "the runner does not use gVisor"
docker run --rm --runtime=runsc --network=none cf-coach-visualizer cat /proc/version \
    | grep -qi gvisor || fail "gVisor does not run"
docker compose exec -T backend python - << 'PYTHON' || fail "a test program was not recorded"
import os, httpx2
from app.services.visualizer import record
code = "#include <iostream>\nint main() {\n  int a = 6;\n  a *= 7;\n  std::cout << a;\n}\n"
result = record(httpx2.Client(timeout=35), os.environ["RUNNER_URL"], code, "")
assert (result.status, result.output) == ("finished", "42"), result.message
assert result.steps[-1].variables[0].value == "42", result.steps
PYTHON
echo "OK: code runs inside gVisor, and GDB can record it."
