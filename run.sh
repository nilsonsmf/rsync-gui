#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
if (( EUID == 0 )); then
    echo "Run the development launcher without sudo." >&2
    exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Python 3.10+ required")'
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
if ! cmp -s requirements.txt .venv/.installed-requirements; then
    .venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
    .venv/bin/python -m pip check
    cp requirements.txt .venv/.installed-requirements
fi
exec .venv/bin/python -m src "$@"
