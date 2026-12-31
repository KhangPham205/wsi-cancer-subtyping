#!/usr/bin/env bash
# Setup B (README.md): the API on this computer with sign-in on, for the HTTPS front door in Docker.
#
#   deploy/host-api.sh serve                   start the API on 127.0.0.1:8000
#   deploy/host-api.sh accounts set NAME       also: accounts remove NAME, accounts list
#
# WSI_DATA names the data folder; the default is data/ in this repository.
set -euo pipefail

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="$(cd -- "${WSI_DATA:-$REPO/data}" && pwd)"

export PYTHONPATH="$REPO/src/ai"
export WSI_AUTH_ENABLED=true
export WSI_AUTH_DB="$DATA/auth/auth.sqlite3"
export WSI_DATA_DIR="$DATA/raw"
export WSI_PROCESSED_DIR="$DATA/processed"
export WSI_MODELS_DIR="$DATA/models/checkpoints"
export WSI_ENCODER_WEIGHTS_DIR="$DATA/models/encoders"
export WSI_JOBS_DIR="$DATA/jobs"
export WSI_ASSISTANT_DIR="$DATA/assistant"
export WSI_INDEXES_DIR="$DATA/indexes/rag"

cd -- "$REPO/src/backend"
case "${1:-}" in
  serve) exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 ;;
  accounts) shift; exec .venv/bin/python -m app.auth_cli "$@" ;;
  *) echo "usage: deploy/host-api.sh serve | accounts {set NAME|remove NAME|list}" >&2; exit 2 ;;
esac
