import argparse
import os
import re
import subprocess
import tempfile

from . import __version__


def check():
    output = subprocess.check_output(["rsync", "--version"], text=True, timeout=10)
    match = re.search(r"rsync\s+version\s+(\d+)\.(\d+)", output)
    if not match or tuple(map(int, match.groups())) < (3, 1):
        raise SystemExit("Rsync GUI requires rsync 3.1 or later.")
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(HOME=home, QT_QPA_PLATFORM="offscreen",
                          XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home, XDG_RUNTIME_DIR=home)
        from PyQt6.QtWidgets import QApplication
        from .core.theme import DarkTheme
        from .ui.main_window import MainWindow

        app = QApplication(["rsync-gui"])
        DarkTheme.apply(app)
        window = MainWindow()
        window.close()
        app.processEvents()
        print(f"Rsync GUI {__version__} OK")


def main():
    parser = argparse.ArgumentParser(prog="rsync-gui")
    parser.add_argument("--version", action="version", version=f"Rsync GUI {__version__}")
    parser.add_argument("--check", action="store_true", help="Test rsync and the GUI offscreen")
    from .cli import add_commands, dispatch
    add_commands(parser)
    args = parser.parse_args()
    if args.check and args.command:
        parser.error("--check cannot be combined with a profile command")
    if args.command:
        return dispatch(args)
    if args.check:
        check()
    else:
        from .app import main as launch
        launch()


if __name__ == "__main__":
    raise SystemExit(main())
