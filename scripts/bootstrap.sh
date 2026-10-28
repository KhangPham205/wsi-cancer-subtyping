#!/usr/bin/env bash
set -euo pipefail
# Clean-venv bootstrap of the WSI project (Phase 18, D-21).
#
#   bash scripts/bootstrap.sh [--python PATH] [--allow-python-minor] [--venv DIR] [--recreate]
#                             [--extras ml,rag,rag-build,report,dev] [--with-frontend] [--dry-run]
#
# Run it with bash (the files are mode 100644; nothing relies on exec bits).  The repository is located from this
# file, never from the working directory, and every path is quoted because the checkout path may contain spaces.
#
# Steps: (1) pre-check "import venv, ensurepip"; (2) create the venv; (3) pip install with the committed constraints
# file, src/ai[<extras>] and src/backend[dev], both editable; (4) npm ci in src/frontend with --with-frontend;
# (5) doctor.py --scope install.  Everything is validated before the first side effect.
#
# It installs Python and npm packages only.  It never downloads weights, models or data (that is documented
# separately), and --dry-run prints each command shell-quoted and runs none.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname -- "$SCRIPT_DIR")"

PYTHON_ARG=""
ALLOW_MINOR=0
VENV_ARG=""
RECREATE=0
EXTRAS_ARG=""
WITH_FRONTEND=0
DRY_RUN=0

CONSTRAINTS_REL="requirements/constraints-linux-py312.txt"
AI_PYPROJECT_REL="src/ai/pyproject.toml"
DOCTOR_REL="src/backend/scripts/doctor.py"

usage() {
  cat <<'EOF'
usage: bash scripts/bootstrap.sh [--python PATH] [--allow-python-minor] [--venv DIR] [--recreate]
                                 [--extras ml,rag,rag-build,report,dev] [--with-frontend] [--dry-run]

  --python PATH          interpreter for the venv (default: the first python3.12 on PATH)
  --allow-python-minor   accept an interpreter that is not Python 3.12 (the constraints were frozen on 3.12)
  --venv DIR             venv directory (default: src/backend/.venv); an existing one is refused without --recreate
  --recreate             delete the existing venv first (only a directory holding pyvenv.cfg is ever deleted)
  --extras LIST          comma-separated extras of src/ai (default: every extra it declares, except dev);
                         src/backend is always installed with [dev]
  --with-frontend        also run npm ci in src/frontend
  --dry-run              print every command, shell-quoted, and run none
EOF
}

die() {
  printf 'bootstrap: %s\n' "$*" >&2
  exit 1
}

usage_error() {
  printf 'bootstrap: %s\n' "$*" >&2
  usage >&2
  exit 2
}

need_value() { # need_value FLAG ARG_COUNT
  [[ "$2" -ge 2 ]] || usage_error "$1 needs a value"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --python) need_value "$1" "$#"; PYTHON_ARG="$2"; shift 2 ;;
    --allow-python-minor) ALLOW_MINOR=1; shift ;;
    --venv) need_value "$1" "$#"; VENV_ARG="$2"; shift 2 ;;
    --recreate) RECREATE=1; shift ;;
    --extras) need_value "$1" "$#"; EXTRAS_ARG="$2"; shift 2 ;;
    --with-frontend) WITH_FRONTEND=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage_error "unknown argument: $1" ;;
  esac
done

# --- interpreter ----------------------------------------------------------------------------------------------
if [[ -z "$PYTHON_ARG" ]]; then
  PYTHON_ARG="$(command -v python3.12 || true)"
  [[ -n "$PYTHON_ARG" ]] || die "no python3.12 on PATH; install Python 3.12 or pass --python PATH"
fi
PYTHON="$(command -v -- "$PYTHON_ARG" || true)"
[[ -n "$PYTHON" && -x "$PYTHON" ]] || die "interpreter not found or not executable: $PYTHON_ARG"

PY_VERSION="$("$PYTHON" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')" \
  || die "could not query the version of $PYTHON"
PY_MINOR="${PY_VERSION%.*}"
if [[ "$PY_MINOR" != "3.12" && "$ALLOW_MINOR" -ne 1 ]]; then
  die "interpreter $PYTHON is Python $PY_VERSION, not 3.12 (the constraints were frozen on 3.12); use a 3.12 interpreter or pass --allow-python-minor"
fi

# --- venv location --------------------------------------------------------------------------------------------
if [[ -z "$VENV_ARG" ]]; then
  VENV="$REPO/src/backend/.venv"
else
  case "$VENV_ARG" in
    /*) VENV="$VENV_ARG" ;;
    *) VENV="$PWD/$VENV_ARG" ;;
  esac
fi
VENV="${VENV%/}"
[[ -n "$VENV" ]] || die "refusing to use / as the venv directory"

REMOVE_VENV=0
if [[ -e "$VENV" || -L "$VENV" ]]; then
  [[ "$RECREATE" -eq 1 ]] || die "venv already exists: $VENV (pass --recreate to replace it, or --venv DIR for another location)"
  [[ -d "$VENV" && ! -L "$VENV" && -f "$VENV/pyvenv.cfg" ]] \
    || die "refusing to delete $VENV: it is not a venv directory (no pyvenv.cfg)"
  [[ "$VENV" != "$REPO" && "$VENV" != "${HOME:-/nonexistent}" ]] || die "refusing to delete $VENV"
  REMOVE_VENV=1
fi

# --- extras (validated against src/ai/pyproject.toml with the chosen interpreter) -----------------------------
[[ -f "$REPO/$AI_PYPROJECT_REL" ]] || die "missing $REPO/$AI_PYPROJECT_REL"
DECLARED_TEXT="$("$PYTHON" -c '
import sys, tomllib
with open(sys.argv[1], "rb") as handle:
    document = tomllib.load(handle)
print("\n".join(document["project"].get("optional-dependencies", {})))
' "$REPO/$AI_PYPROJECT_REL")" || die "could not read the extras declared in $AI_PYPROJECT_REL"
mapfile -t DECLARED <<<"$DECLARED_TEXT"

declare -a AI_EXTRAS=()
if [[ -z "$EXTRAS_ARG" ]]; then
  for extra in "${DECLARED[@]}"; do
    if [[ -n "$extra" && "$extra" != "dev" ]]; then
      AI_EXTRAS+=("$extra")
    fi
  done
else
  IFS=',' read -r -a REQUESTED <<<"$EXTRAS_ARG"
  for extra in "${REQUESTED[@]}"; do
    found=0
    for known in "${DECLARED[@]}"; do
      if [[ "$extra" == "$known" ]]; then
        found=1
      fi
    done
    [[ "$found" -eq 1 ]] \
      || die "undeclared extra '$extra'; src/ai/pyproject.toml declares: $(IFS=,; printf '%s' "${DECLARED[*]}")"
    # dev is the backend's: src/backend is always installed with [dev], so it is not repeated for src/ai.
    if [[ "$extra" != "dev" ]]; then
      AI_EXTRAS+=("$extra")
    fi
  done
fi
AI_SPEC="src/ai"
if [[ "${#AI_EXTRAS[@]}" -gt 0 ]]; then
  AI_SPEC="src/ai[$(IFS=,; printf '%s' "${AI_EXTRAS[*]}")]"
fi
BACKEND_SPEC="src/backend[dev]"

# --- constraints ----------------------------------------------------------------------------------------------
CONSTRAINTS_OK=1
if [[ ! -f "$REPO/$CONSTRAINTS_REL" ]]; then
  CONSTRAINTS_OK=0
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf 'bootstrap: warning: %s is missing; a real run would refuse (it is generated by src/backend/scripts/freeze_constraints.py)\n' \
      "$REPO/$CONSTRAINTS_REL" >&2
  else
    die "missing constraints file $REPO/$CONSTRAINTS_REL (pip install -c needs it; generate it with src/backend/scripts/freeze_constraints.py)"
  fi
fi

# --- execution ------------------------------------------------------------------------------------------------
run() { # run CMD ARGS...: print it shell-quoted under --dry-run, else execute
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '+'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

run_in() { # run_in DIR CMD ARGS...: the same, from DIR
  local dir="$1"
  shift
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '+ cd %q &&' "$dir"
    printf ' %q' "$@"
    printf '\n'
  else
    (cd -- "$dir" && "$@")
  fi
}

step() {
  printf '[%s] %s\n' "$1" "$2"
}

if [[ "$DRY_RUN" -eq 1 ]]; then
  printf 'bootstrap dry run (nothing is created or installed)\n'
  printf 'repository: %q\ninterpreter: %q (Python %s)\nvenv: %q\n' "$REPO" "$PYTHON" "$PY_VERSION" "$VENV"
fi

step "1/5" "pre-check: the interpreter can build a venv"
run "$PYTHON" -c 'import venv, ensurepip'

step "2/5" "create the venv"
if [[ "$REMOVE_VENV" -eq 1 ]]; then
  run rm -rf -- "$VENV"
fi
run "$PYTHON" -m venv "$VENV"

step "3/5" "install src/ai and src/backend (editable, constrained)"
run_in "$REPO" "$VENV/bin/python" -m pip install -c "$CONSTRAINTS_REL" -e "$AI_SPEC" -e "$BACKEND_SPEC"

if [[ "$WITH_FRONTEND" -eq 1 ]]; then
  step "4/5" "install the frontend from the lockfile"
  run_in "$REPO/src/frontend" npm ci
else
  step "4/5" "frontend install skipped (pass --with-frontend)"
fi

step "5/5" "doctor --scope install"
run_in "$REPO" "$VENV/bin/python" "$DOCTOR_REL" --scope install

if [[ "$DRY_RUN" -eq 1 && "$CONSTRAINTS_OK" -eq 0 ]]; then
  printf 'bootstrap: dry run complete (constraints file still missing)\n'
fi
