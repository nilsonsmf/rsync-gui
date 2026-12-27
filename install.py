"""Linux installer. Activate a tested release by replacing one launcher link."""

import argparse
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
APP = "rsync-gui"


def atomic_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temp:
            temp.write(data)
            temp.flush()
            os.fchmod(temp.fileno(), 0o644)
            os.fsync(temp.fileno())
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def check(launcher):
    subprocess.run([launcher, "--check"], check=True, timeout=60, cwd="/")


class Installer:
    def __init__(self, root, prefix, system):
        self.root = Path(root)
        self.releases = self.root / "releases"
        self.launcher = Path(prefix) / "bin" / APP
        share = Path(prefix) / "share"
        self.desktop = share / "applications" / "rsync-gui.desktop"
        self.icon = share / "icons/hicolor/scalable/apps/rsync-gui.svg"
        self.system = system

    def current(self):
        link = self.launcher
        if not link.is_symlink():
            if link.exists():
                raise OSError(f"Refusing to replace an unrelated file: {link}")
            return None
        target = link.resolve(strict=True)
        if not self.managed(target):
            raise OSError(f"Unrecognized launcher target: {target}")
        return target

    def managed(self, target):
        if self.system and target == self.root / APP:
            return True  # Legacy /opt/rsync-gui/rsync-gui launcher.
        return (target.name == APP and target.parent.parent == self.releases
                and (target.parent / ".rsync-gui-release").is_file())

    def activate(self, target):
        self.launcher.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.launcher.parent) as directory:
            link = Path(directory) / APP
            link.symlink_to(target)
            os.replace(link, self.launcher)

    def build(self, release):
        launcher = release / APP
        if self.system:
            # Use the distribution's Qt and YAML packages. Never run pip as root.
            package = release / "rsync_gui"
            for source in (ROOT / "src").rglob("*.py"):
                dest = package / source.relative_to(ROOT / "src")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, dest)
            launcher.write_text(
                "#!/usr/bin/python3 -I\n"
                "import sys\nfrom pathlib import Path\n"
                "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
                "from rsync_gui.__main__ import main\nraise SystemExit(main())\n"
            )
            launcher.chmod(0o755)
        else:
            env = release / "venv"
            subprocess.run([sys.executable, "-m", "venv", env], check=True)
            python = env / "bin/python"
            pip = [python, "-I", "-m", "pip"]
            with tempfile.TemporaryDirectory() as directory:
                # Keep build products out of the checkout, even on read-only media.
                source = Path(directory)
                for name in ("pyproject.toml", "README.md", "requirements.txt"):
                    shutil.copyfile(ROOT / name, source / name)
                shutil.copytree(ROOT / "src", source / "src",
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                subprocess.run([*pip, "install", "--only-binary=:all:", "-r",
                                "requirements.txt", "."], cwd=source, check=True)
            subprocess.run([*pip, "check"], check=True)
            launcher.write_text(
                "#!/bin/sh\n"
                'dir=$(dirname "$(readlink -f "$0")") || exit 1\n'
                'export RSYNC_GUI_LAUNCHER="$0"\n'
                'exec "$dir/venv/bin/python" -I -m rsync_gui "$@"\n'
            )
            launcher.chmod(0o755)
        return launcher

    def desktop_entry(self):
        path = str(self.launcher)
        if any(ch in path for ch in '\n\r\\"$`'):
            raise OSError("Unsupported character in desktop launcher path")
        path = path.replace("%", "%%")
        return ("[Desktop Entry]\nName=Rsync GUI\nComment=Graphical interface for rsync\n"
                f'Exec="{path}"\nIcon=rsync-gui\nTerminal=false\nType=Application\n'
                "Categories=Utility;FileTransfer;\nStartupNotify=true\n").encode()

    def publish(self, launcher):
        originals = {}
        try:
            for path, data in ((self.icon, (ROOT / "icons/rsync-gui.svg").read_bytes()),
                               (self.desktop, self.desktop_entry())):
                if path.is_symlink():
                    raise OSError(f"Refusing to replace a symlink: {path}")
                previous = path.read_bytes() if path.exists() else None
                if previous is not None and not self.launcher.is_symlink() and previous != data:
                    raise OSError(f"Refusing to overwrite existing desktop integration: {path}")
                if previous != data:
                    atomic_file(path, data)
                    originals[path] = previous
            self.activate(launcher)
        except Exception:
            for path, previous in originals.items():
                if previous is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_file(path, previous)
            raise

    def install(self, current):
        release = Path(tempfile.mkdtemp(prefix="release-", dir=self.releases))
        try:
            launcher = self.build(release)
            check(launcher)
            if current:
                (release / "previous").symlink_to(current)
            (release / ".rsync-gui-release").touch()
            if self.system:
                release.chmod(0o755)
            self.publish(launcher)
        finally:
            # Never remove a release if the launcher switch already succeeded.
            if self.launcher.resolve() != release / APP:
                shutil.rmtree(release)

    def rollback(self, current):
        if not current or current == self.root / APP:
            raise OSError("No previous installation available")
        previous = current.parent / "previous"
        if not previous.is_symlink():
            raise OSError("No previous installation available")
        target = previous.resolve(strict=True)
        if not self.managed(target) or not os.access(target, os.X_OK):
            raise OSError("Invalid rollback target")
        if target == self.root / APP:
            # Pre-0.6 launchers have no --check flag and would open the GUI.
            subprocess.run([self.root / ".venv/bin/python", "-I", "-c",
                            "import sys; sys.path.insert(0, sys.argv[1]); import src.app",
                            self.root], cwd="/", check=True, timeout=30)
        else:
            check(target)
        self.activate(target)

    def run(self, rollback=False):
        if self.root.is_symlink() or self.releases.is_symlink():
            raise OSError("The installation root and releases must be real directories")
        self.releases.mkdir(parents=True, exist_ok=True)
        with (self.root / ".install.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OSError("Another installation is in progress") from None
            current = self.current()
            if rollback:
                self.rollback(current)
            else:
                self.install(current)
        print(f"Active launcher: {self.launcher} -> {self.launcher.resolve()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--user", action="store_true", help="Install for the current user")
    mode.add_argument("--system", action="store_true", help="Install for all users as root")
    parser.add_argument("--rollback", action="store_true", help="Restore the previous release")
    args = parser.parse_args()
    system = os.geteuid() == 0
    if args.system and not system:
        parser.error("Use sudo for --system")
    if args.user and system:
        parser.error("Run --user without sudo")
    if sys.version_info < (3, 10):
        parser.error("Python 3.10 or later is required")
    if system:
        os.umask(0o022)
        installer = Installer("/opt/rsync-gui", "/usr/local", True)
    else:
        prefix = Path.home().resolve() / ".local"
        installer = Installer(prefix / "share" / APP, prefix, False)
    try:
        if not args.rollback and not shutil.which("rsync"):
            raise OSError("Install rsync 3.1+ before running the installer")
        installer.run(args.rollback)
    except (OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Installation failed: {exc}")


if __name__ == "__main__":
    main()
