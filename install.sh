#!/usr/bin/env bash
set -euo pipefail
if (( EUID == 0 )); then
    export PATH=/usr/sbin:/usr/bin:/sbin:/bin
fi
ROOT="$(dirname "$(readlink -f "$0")")"
exec python3 -I "$ROOT/install.py" "$@"
