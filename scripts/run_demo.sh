#!/usr/bin/env bash
set -euo pipefail
# Loopback-only demo launcher (Phase 18, D-23, D-18).
#
#   bash scripts/run_demo.sh [--no-build] [--port-ui 4173] [--dry-run]
#
# Run it with bash.  The repository is located from this file, never from the working directory, and every path is
# quoted because the checkout path may contain spaces.
#
# 1. "doctor.py --scope runtime" must exit 0.  It checks the shell environment only (it never opens src/backend/.env), so
#    a test double set only in that file is not seen at this step.  2. The frontend is built when dist/index.html is
#    missing or older than src/ (skip with --no-build).  3. The API (uvicorn, no --reload) and the UI (vite preview with
#    the /api proxy) start on 127.0.0.1 only, after both ports are checked free.  4. Logs go to
#    data/logs/demo-<ts>-{api,ui}.log.  5. The script waits for /api/health, then runs the live test-mode check:
#    "demo_smoke.py guard" reads what the running API reports (assistant-status/1) and refuses the demo, stopping both
#    process groups and naming switches only, when a test double is reported or the status cannot be read.  6. It prints
#    the UI address and stops both process groups on exit.  The API port is fixed at 8000 because the vite preview proxy
#    target is fixed in vite.config.ts.  A switch that leaves no mark in the status (see docs/DEV_GUIDE.md section 9) is
#    seen by neither layer.
#
# It downloads nothing (no weights, models or data; vite is run with npx --no-install).  --dry-run prints the plan and
# the environment and starts nothing.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname -- "$SCRIPT_DIR")"
BACKEND="$REPO/src/backend"
FRONTEND="$REPO/src/frontend"
VENV_PY="$BACKEND/.venv/bin/python"
DOCTOR="$BACKEND/scripts/doctor.py"
DEMO_SMOKE="$BACKEND/scripts/demo_smoke.py"
LOG_DIR="$REPO/data/logs"

HOST="127.0.0.1"
API_PORT=8000
UI_PORT=4173
API_URL="http://$HOST:$API_PORT"
NO_BUILD=0
DRY_RUN=0

usage() {
  cat <<'EOF'
usage: bash scripts/run_demo.sh [--no-build] [--port-ui 4173] [--dry-run]

  --no-build       do not build the frontend (dist/index.html must already exist)
  --port-ui PORT   UI port (default 4173); the API always uses 8000
  --dry-run        print the plan and the environment, start nothing
EOF
}

die() {
  printf 'run_demo: %s\n' "$*" >&2
  exit 1
}

usage_error() {
  printf 'run_demo: %s\n' "$*" >&2
  usage >&2
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-build) NO_BUILD=1; shift ;;
    --port-ui)
      [[ $# -ge 2 ]] || usage_error "--port-ui needs a value"
      UI_PORT="$2"
      shift 2
      ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage_error "unknown argument: $1" ;;
  esac
done

[[ "$UI_PORT" =~ ^[0-9]{1,5}$ ]] && (( UI_PORT >= 1024 && UI_PORT <= 65535 )) \
  || usage_error "--port-ui must be a port number from 1024 to 65535"
[[ "$UI_PORT" -ne "$API_PORT" ]] || usage_error "--port-ui must differ from the API port $API_PORT"

STAMP="$(date +%Y%m%d-%H%M%S)"
API_LOG="$LOG_DIR/demo-$STAMP-api.log"
UI_LOG="$LOG_DIR/demo-$STAMP-ui.log"
DOCTOR_JSON="$LOG_DIR/demo-$STAMP-doctor.json"

frontend_build_needed() { # 0 (true) when dist/index.html is missing or older than anything under src/
  [[ ! -f "$FRONTEND/dist/index.html" ]] && return 0
  [[ -n "$(find "$FRONTEND/src" -type f -newer "$FRONTEND/dist/index.html" -print -quit 2>/dev/null)" ]]
}

plan() { # plan [cd DIR] [ENV=VALUE ...] CMD...: print one shell-quoted plan line
  printf '+'
  printf ' %q' "$@"
  printf '\n'
}

if [[ "$DRY_RUN" -eq 1 ]]; then
  printf 'run_demo dry run (nothing is built or started)\n'
  printf 'repository: %q\nlogs: %q and %q\n' "$REPO" "$API_LOG" "$UI_LOG"
  printf 'environment for the UI: WSI_API_PROXY_TARGET=%s\n' "$API_URL"
  printf '[1] require the runtime doctor to pass\n'
  plan "$VENV_PY" "$DOCTOR" --scope runtime --json "$DOCTOR_JSON"
  printf '[2] frontend build\n'
  if [[ "$NO_BUILD" -eq 1 ]]; then
    printf '    skipped (--no-build)\n'
  elif frontend_build_needed; then
    printf '+ cd %q &&' "$FRONTEND"
    printf ' %q' npm run build
    printf '\n'
  else
    printf '    dist/index.html is up to date; no build needed\n'
  fi
  printf '[3] both ports must be free before anything starts: %s %s\n' "$API_PORT" "$UI_PORT"
  printf '[4] start the API and the UI on %s\n' "$HOST"
  printf '+ cd %q &&' "$BACKEND"
  printf ' %q' "$VENV_PY" -m uvicorn app.main:app --host "$HOST" --port "$API_PORT"
  printf ' > %q\n' "$API_LOG"
  printf '+ cd %q && env WSI_API_PROXY_TARGET=%q' "$FRONTEND" "$API_URL"
  printf ' %q' npx --no-install vite preview --host "$HOST" --port "$UI_PORT" --strictPort
  printf ' > %q\n' "$UI_LOG"
  printf '[5] wait for %s/api/health, then check what the running API reports (a test double or an unreadable status refuses the demo and stops both servers)\n' "$API_URL"
  plan "$VENV_PY" "$DEMO_SMOKE" guard --base-url "$API_URL"
  printf '[6] print http://localhost:%s\n' "$UI_PORT"
  exit 0
fi

# --- pre-flight ------------------------------------------------------------------------------------------------
[[ -x "$VENV_PY" ]] || die "missing $VENV_PY; run: bash scripts/bootstrap.sh"
mkdir -p -- "$LOG_DIR"

printf '[1] runtime doctor\n'
"$VENV_PY" "$DOCTOR" --scope runtime --json "$DOCTOR_JSON" \
  || die "doctor --scope runtime did not pass; the demo is refused (report: $DOCTOR_JSON)"

command -v node >/dev/null 2>&1 || die "node is not on PATH"
command -v npx >/dev/null 2>&1 || die "npx is not on PATH"

printf '[2] frontend build\n'
if [[ "$NO_BUILD" -eq 1 ]]; then
  [[ -f "$FRONTEND/dist/index.html" ]] || die "--no-build was given but $FRONTEND/dist/index.html does not exist"
elif frontend_build_needed; then
  [[ -d "$FRONTEND/node_modules" ]] || die "frontend dependencies are missing; run: bash scripts/bootstrap.sh --with-frontend"
  (cd -- "$FRONTEND" && npm run build)
else
  printf '    dist/index.html is up to date\n'
fi

port_in_use() { # port_in_use PORT: true when something accepts a connection on loopback
  (exec 3<>"/dev/tcp/$HOST/$1") 2>/dev/null
}
for port in "$API_PORT" "$UI_PORT"; do
  if port_in_use "$port"; then
    die "port $port is already in use on $HOST; stop the process using it first"
  fi
done

# --- start ----------------------------------------------------------------------------------------------------
API_PID=""
UI_PID=""
CLEANED=0

stop_group() { # stop_group PID: TERM the process group, then KILL it if it lingers
  local pid="$1" waited=0
  [[ -n "$pid" ]] || return 0
  kill -TERM -- "-$pid" 2>/dev/null || return 0
  while kill -0 -- "-$pid" 2>/dev/null && [[ "$waited" -lt 50 ]]; do
    sleep 0.1
    waited=$((waited + 1))
  done
  kill -KILL -- "-$pid" 2>/dev/null || true
}

cleanup() {
  [[ "$CLEANED" -eq 0 ]] || return 0
  CLEANED=1
  trap - EXIT INT TERM HUP
  stop_group "$UI_PID"
  stop_group "$API_PID"
}
trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM HUP

set -m # job control: every background job is its own process group, so the whole tree can be stopped

printf '[3] starting the API on %s:%s (log: %s)\n' "$HOST" "$API_PORT" "$API_LOG"
(cd -- "$BACKEND" && exec "$VENV_PY" -m uvicorn app.main:app --host "$HOST" --port "$API_PORT") >"$API_LOG" 2>&1 &
API_PID=$!

printf '[3] starting the UI on %s:%s (log: %s)\n' "$HOST" "$UI_PORT" "$UI_LOG"
(cd -- "$FRONTEND" && WSI_API_PROXY_TARGET="$API_URL" exec npx --no-install vite preview \
  --host "$HOST" --port "$UI_PORT" --strictPort) >"$UI_LOG" 2>&1 &
UI_PID=$!

printf '[4] waiting for %s/api/health\n' "$API_URL"
healthy=0
for _ in $(seq 1 120); do
  kill -0 "$API_PID" 2>/dev/null || die "the API exited during start-up; see $API_LOG"
  kill -0 "$UI_PID" 2>/dev/null || die "the UI exited during start-up; see $UI_LOG"
  if "$VENV_PY" -c '
import sys, urllib.request
try:
    sys.exit(0 if urllib.request.urlopen(sys.argv[1], timeout=2).status == 200 else 1)
except Exception:
    sys.exit(1)
' "$API_URL/api/health" 2>/dev/null; then
    healthy=1
    break
  fi
  sleep 1
done
[[ "$healthy" -eq 1 ]] || die "the API did not become healthy within 120 s; see $API_LOG"

printf '[5] live test-mode check (what the running API reports)\n'
if ! "$VENV_PY" "$DEMO_SMOKE" guard --base-url "$API_URL" >/dev/null; then
  die "the running API reports a test double or its status cannot be read (the switch names are in the line above); the demo is refused and both servers are stopped"
fi
printf '    no test double reported\n'

printf '[6] ready: http://localhost:%s  (API %s; Ctrl-C stops both)\n' "$UI_PORT" "$API_URL"
while kill -0 "$API_PID" 2>/dev/null && kill -0 "$UI_PID" 2>/dev/null; do
  sleep 1
done
die "the API or the UI stopped; see $API_LOG and $UI_LOG"
