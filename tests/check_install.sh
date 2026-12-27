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

# The packaged CLI must share profiles across install scopes without Qt.
export HOME="$sandbox/cli-home"
unset DISPLAY WAYLAND_DISPLAY
mkdir -p "$HOME/source" "$HOME/dest"
echo example > "$HOME/source/data"
"$launcher" save docs "$HOME/source" "$HOME/dest"
"$launcher" run docs --dry-run --json
test ! -e "$HOME/dest/data"
"$sandbox/usr/local/bin/rsync-gui" run docs --scheduled --json
cmp "$HOME/source/data" "$HOME/dest/data"
"$launcher" logs docs --json | /usr/bin/python3 -c 'import json, sys; assert [j["status"] for j in json.load(sys.stdin)] == ["Completed", "Simulated"]'
test -f "$HOME/.config/rsync-gui/history.sqlite3"
"$launcher" logs docs --origin scheduled --json | /usr/bin/python3 -c 'import json, sys; row, = json.load(sys.stdin); assert row["status"] == "Completed"'

# Exercise installed launchers with an isolated manager stub. No host timers.
export XDG_CONFIG_HOME="$HOME/.config"
mkdir -p "$HOME/bin"
printf '#!/bin/sh\nexit 0\n' > "$HOME/bin/systemctl"
chmod +x "$HOME/bin/systemctl"
export PATH="$HOME/bin:$PATH"
units="$XDG_CONFIG_HOME/systemd/user"
for exe in "$launcher" "$sandbox/usr/local/bin/rsync-gui"; do
    "$exe" schedule set docs --days weekdays --at 02:00
    grep -F -- "\"$exe\" run docs --scheduled" "$units/rsync-gui-docs.service"
    systemd-analyze verify "$units/rsync-gui-docs.timer" "$units/rsync-gui-docs.service"
    "$exe" schedule remove docs
    test ! -e "$units/rsync-gui-docs.timer"
    if "$exe" run docs --scheduled --expected-profile wrong; then
        echo "Changed profile unexpectedly accepted" >&2
        exit 1
    fi
done

# The manager is stubbed. Run the generated service command only in the sandbox.
"$launcher" save sandbox-mirror "$HOME/source" "$HOME/dest" --mirror
echo stale > "$HOME/dest/extra"
"$launcher" schedule set sandbox-mirror --days Fri --at 02:00 --allow-mirror --max-delete 1 --max-percent 50
systemd-analyze verify "$units/rsync-gui-sandbox-mirror.timer" "$units/rsync-gui-sandbox-mirror.service"
/usr/bin/python3 - "$units/rsync-gui-sandbox-mirror.service" "$launcher" <<'PY'
from pathlib import Path
import shlex
import subprocess
import sys

args = shlex.split(Path(sys.argv[1]).read_text().split("ExecStart=:")[1])
assert args[0] == sys.argv[2]
subprocess.run(args, check=True, timeout=15)
PY
test ! -e "$HOME/dest/extra"
cmp "$HOME/source/data" "$HOME/dest/data"
"$launcher" schedule remove sandbox-mirror
