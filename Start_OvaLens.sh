#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

unset PYTHONHOME PYTHONPATH

VENV_PY="$SCRIPT_DIR/.venv/bin/python"
if [[ ! -x "$VENV_PY" ]]; then
  echo "OvaLens needs its project Python environment."
  echo "Run: python3 -m venv --system-site-packages .venv"
  echo "Then: .venv/bin/python -m pip install -r edge/requirements.txt"
  exit 1
fi

exec "$VENV_PY" "$SCRIPT_DIR/edge/launcher.py" "$@"
