#!/usr/bin/env bash
# Integration test on Linux, without writing to the runner's real home or /opt.
set -euo pipefail
project="$(cd "$(dirname "$0")/.." && pwd)"
sandbox="$(mktemp -d)"
trap 'rm -rf -- "$sandbox"' EXIT
export HOME="$sandbox/test home"
mkdir -p "$HOME/.config/rsync-gui"
config="$HOME/.config/rsync-gui/config.yaml"
echo 'job_history: []' > "$config"
cp "$config" "$sandbox/before"
cd "$sandbox"
installer="$project/install.sh"
launcher="$HOME/.local/bin/rsync-gui"
bash "$installer" --user
first="$(readlink -f "$launcher")"
"$launcher" --version
"$launcher" --check
bash "$installer" --user
second="$(readlink -f "$launcher")"
test "$first" != "$second"
"$launcher" --check
bash "$installer" --user --rollback
test "$(readlink -f "$launcher")" = "$first"
# A dependency failure must not replace the active environment.
if PIP_NO_INDEX=1 PIP_NO_CACHE_DIR=1 bash "$installer" --user; then
    echo "Unexpectedly installed with no package source" >&2
    exit 1
fi
test "$(readlink -f "$launcher")" = "$first"
"$launcher" --check
cmp "$config" "$sandbox/before"

cd "$project"
/usr/bin/python3 -m src --check
/usr/bin/python3 - "$sandbox" <<'PY'
import sys
from pathlib import Path
from install import Installer

base = Path(sys.argv[1])
installer = Installer(base / "opt/rsync-gui", base / "usr/local", True)
installer.run()
PY
cd "$sandbox"
"$sandbox/usr/local/bin/rsync-gui" --check
cmp "$config" "$sandbox/before"
