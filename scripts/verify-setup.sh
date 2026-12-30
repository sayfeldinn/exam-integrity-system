#!/usr/bin/env bash
# verify-setup.sh — M0-28 toolchain + port check (Linux / macOS / WSL).
# Usage: ./scripts/verify-setup.sh
# Exit 0 when all required checks pass, 1 otherwise. Missing infra/.env is a
# warning (run this before `cp infra/.env.example infra/.env`).
set -u

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR" || exit 1

FAILS=0
WARNS=0

pass() { printf '  [OK]   %s\n' "$1"; }
warn() { printf '  [WARN] %s\n' "$1"; WARNS=$((WARNS + 1)); }
fail() { printf '  [FAIL] %s\n' "$1"; FAILS=$((FAILS + 1)); }

# version_ge <actual> <minimum> — true if actual >= minimum (numeric dotted).
version_ge() {
  [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n1)" = "$2" ]
}

# Read a KEY from infra/.env (if present), else default.
env_value() {
  key="$1"
  default="$2"
  if [ -f infra/.env ]; then
    val="$(grep -E "^[[:space:]]*${key}=" infra/.env | tail -n1 | cut -d= -f2- | tr -d '\r' | tr -d '"' | xargs 2>/dev/null || true)"
    if [ -n "$val" ]; then
      printf '%s' "$val"
      return
    fi
  fi
  printf '%s' "$default"
}

# port_in_use <port> — returns 0 when something is listening on 127.0.0.1:<port>.
port_in_use() {
  port="$1"
  if command -v python3 >/dev/null 2>&1; then
    python3 - "$port" <<'PY'
import socket
import sys

port = int(sys.argv[1])
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    sock.bind(("127.0.0.1", port))
except OSError:
    sys.exit(0)  # in use
finally:
    sock.close()
sys.exit(1)  # free
PY
    return $?
  fi
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | grep -qE "[:.]${port}[[:space:]]"
  elif command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
  else
    return 1
  fi
}

echo "Exam Integrity System — setup check ($(uname -s 2>/dev/null || echo unknown OS))"
echo

# --- Required tools -------------------------------------------------------
echo "Toolchain:"

if command -v node >/dev/null 2>&1; then
  node_v="$(node --version 2>/dev/null | sed 's/^v//')"
  if version_ge "$node_v" "20.0.0"; then
    pass "node v$node_v (>= 20)"
  else
    fail "node v$node_v is too old — need >= 20 (.nvmrc)"
  fi
else
  fail "node not found — install Node.js 20+ (.nvmrc)"
fi

PYTHON_BIN=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PYTHON_BIN="$candidate"
    break
  fi
done
if [ -n "$PYTHON_BIN" ]; then
  py_v="$("$PYTHON_BIN" -c 'import sys; print(".".join(map(str, sys.version_info[:3])))' 2>/dev/null)"
  if version_ge "$py_v" "3.11.0"; then
    pass "$PYTHON_BIN $py_v (>= 3.11; project pins 3.11.8 via uv)"
  else
    fail "$PYTHON_BIN $py_v is too old — need >= 3.11 (.python-version 3.11.8)"
  fi
else
  fail "python3 not found — install Python 3.11 and uv"
fi

if command -v uv >/dev/null 2>&1; then
  uv_v="$(uv --version 2>/dev/null | awk '{print $2}')"
  pass "uv $uv_v"
else
  warn "uv not found — install uv (https://docs.astral.sh/uv/) for services/api"
fi

if command -v git >/dev/null 2>&1; then
  git_v="$(git --version 2>/dev/null | awk '{print $3}')"
  if version_ge "$git_v" "2.40.0"; then
    pass "git $git_v (>= 2.40)"
  else
    warn "git $git_v is older than 2.40 — consider upgrading"
  fi
else
  fail "git not found"
fi

if command -v docker >/dev/null 2>&1; then
  docker_v="$(docker --version 2>/dev/null | sed -nE 's/.*version ([0-9]+(\.[0-9]+)*).*/\1/p')"
  [ -z "$docker_v" ] && docker_v="0.0.0"
  if version_ge "$docker_v" "20.0.0"; then
    pass "docker $docker_v (>= 20)"
  else
    fail "docker $docker_v is too old — need Docker >= 20"
  fi

  if docker compose version >/dev/null 2>&1; then
    compose_v="$(docker compose version --short 2>/dev/null | sed 's/^v//')"
    pass "docker compose $compose_v"
  else
    fail "docker compose plugin not found — install Docker Desktop / docker-compose-plugin"
  fi

  if docker info >/dev/null 2>&1; then
    pass "docker daemon reachable"
  else
    fail "docker daemon not reachable — start Docker Desktop / enable docker service (Linux: sudo systemctl start docker; group: sudo usermod -aG docker \$USER)"
  fi
else
  fail "docker not found — install Docker Desktop (Windows WSL2 / macOS) or Docker Engine (Linux) >= 20"
fi

# --- Env file -------------------------------------------------------------
echo
echo "Environment:"
if [ -f infra/.env ]; then
  pass "infra/.env exists"
else
  warn "infra/.env missing — run: cp infra/.env.example infra/.env (never commit it)"
fi

# --- Ports ----------------------------------------------------------------
echo
echo "Ports (read from infra/.env when present):"
WEB_PORT="$(env_value WEB_PORT 5173)"
API_PORT="$(env_value API_PORT 8000)"
POSTGRES_PORT="$(env_value POSTGRES_PORT 5432)"

for pair in "web:$WEB_PORT" "api:$API_PORT" "postgres:$POSTGRES_PORT"; do
  name="${pair%%:*}"
  port="${pair##*:}"
  if [ -z "$port" ] || ! [ "$port" -eq "$port" ] 2>/dev/null; then
    fail "$name port '$port' is not a valid number (check infra/.env)"
    continue
  fi
  if port_in_use "$port"; then
    fail "$name port $port is already in use — stop the other process or change the *_PORT in infra/.env"
  else
    pass "$name port $port is free"
  fi
done

# --- Summary --------------------------------------------------------------
echo
if [ "$FAILS" -eq 0 ]; then
  if [ "$WARNS" -gt 0 ]; then
    echo "Setup check passed with $WARNS warning(s). Next: cp infra/.env.example infra/.env && docker compose -f infra/docker-compose.yml up --build"
  else
    echo "All checks passed. Next: docker compose -f infra/docker-compose.yml up --build"
  fi
  exit 0
fi

echo "Setup check FAILED: $FAILS required check(s) failed, $WARNS warning(s). Fix the [FAIL] items above."
exit 1
