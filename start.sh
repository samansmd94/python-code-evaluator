#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PYTHON="$ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "Missing .venv/bin/python. Follow the Python setup in README.md first." >&2
  exit 1
fi

cd "$ROOT"
exec "$PYTHON" -u "$ROOT/scripts/dev_launcher.py" "$@"
