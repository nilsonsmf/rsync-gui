"""Self-contained destination operations. Also runs via python3 -I over SSH."""
import base64
import json
import os
import re
import shutil
import stat
import sys
import time
import uuid
from pathlib import Path

MARKER = ".rsync-gui-id"
ARCHIVE = ".rsync-gui-versions"
DAYS = (0, 7, 15, 30, 90)
GENERATION = re.compile(r"[0-9]{10,12}-[a-f0-9]{32}")


def physical(path):
    if path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError("Use an existing physical directory without symlinks.")
    return path


def read_id(path):
    if not stat.S_ISREG(path.lstat().st_mode) or path.stat().st_size > 64:
        raise ValueError("Invalid marker file.")
    value = path.read_text().strip()
    if not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("Unrecognized destination marker.")
    return value


def create_id(path, value):
    with path.open("x") as stream:
        stream.write(value + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def generation(root, key, token):
    if not GENERATION.fullmatch(key):
        raise ValueError("Invalid version identifier.")
    folder = physical(root / key)
    if read_id(folder / "owner") != token:
        raise ValueError("Unmanaged version directory.")
    return physical(folder / "data")


def file_totals(data):
    """Sum regular file sizes on the destination without following links."""
    count = size = 0
    pending = [data]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                elif entry.is_file(follow_symlinks=False):
                    size += entry.stat(follow_symlinks=False).st_size
                    count += 1
    return count, size


def operate(action, destination, token="", days=0, key="", relative=""):
    dst = physical(Path(destination))
    if dst == Path("/") or days not in DAYS:
        raise ValueError("Invalid destination or retention.")
    marker = dst / MARKER
    root = dst / ARCHIVE
    if action == "enroll" and not token:
        if not marker.exists():
            if root.exists() or root.is_symlink():
                raise ValueError("An archive already exists without its marker. Check the mount.")
            create_id(marker, uuid.uuid4().hex)
        token = read_id(marker)
    if not token or not marker.exists() or read_id(marker) != token:
        raise ValueError("Destination marker missing or changed. Check the mount.")
    if action == "check":
        return token
    if action == "enroll" and days and not root.exists():
        root.mkdir(mode=0o700)
        create_id(root / "owner", token)
    if action == "enroll" and not days:
        return token
    if not root.exists() and action in ("list", "summary"):
        return []
    physical(root)
    if root.stat().st_dev != dst.stat().st_dev or read_id(root / "owner") != token:
        raise ValueError("Unexpected archive volume or owner.")
    if action == "enroll":
        return token
    if action == "begin":
        name = f"{int(time.time())}-{uuid.uuid4().hex}"
        folder = root / name
        folder.mkdir(mode=0o700)
        create_id(folder / "owner", token)
        (folder / "data").mkdir()
        return str(folder / "data")
    if action in ("list", "summary", "prune"):
        names = []
        for folder in sorted(root.iterdir(), reverse=True):
            if not GENERATION.fullmatch(folder.name):
                continue
            data = generation(root, folder.name, token)
            stamp = int(folder.name.split("-")[0])
            if action == "prune" and days and stamp < time.time() - days * 86400:
                # Never cross a mount or remove unrecognized top-level contents.
                if set(folder.iterdir()) != {data, folder / "owner"}:
                    continue
                if any(os.path.ismount(d) for d, _, _ in os.walk(folder)):
                    continue
                shutil.rmtree(folder)
            elif action == "summary":
                try:
                    if any(data.iterdir()):
                        names.append([folder.name, *file_totals(data)])
                except OSError:
                    names.append([folder.name, None, None])
            elif any(data.iterdir()):
                names.append(folder.name)
        return names
    data = generation(root, key, token)
    if action == "files":
        return [str(p.relative_to(data)) for p in sorted(data.rglob("*"))
                if stat.S_ISREG(p.lstat().st_mode)]
    if action == "restore":
        path = data / relative
        if (not relative or Path(relative).is_absolute() or ".." in Path(relative).parts
                or path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode)):
            raise ValueError("Only regular archived files can be restored.")
        with path.open("rb") as stream:
            shutil.copyfileobj(stream, sys.stdout.buffer)
        return None
    raise ValueError("Unknown archive operation.")


if __name__ == "__main__":
    try:
        request = json.loads(base64.b64decode(sys.argv[1]))
        result = operate(**request)
        if result is not None:
            print(json.dumps(result, ensure_ascii=True))
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
