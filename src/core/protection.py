"""Per-destination locking, mount checks and version storage."""
import base64
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from . import vault
from .config import REMOTE, safe_remote_path
from .remote import SSH


def endpoint(destination):
    remote = REMOTE.fullmatch(destination)
    if remote:
        if not safe_remote_path(remote[1]):
            raise ValueError("Unsafe SSH path.")
        return destination.split(":", 1)[0], "/" + "/".join(Path(remote[1]).parts[1:])
    if not destination.startswith("/"):
        raise ValueError("Expected an absolute path.")
    return "", str(Path(destination).resolve())


@contextmanager
def destination_lock(destination):
    host, path = endpoint(destination)
    name = hashlib.sha256(f"{host.lower()}:{path}".encode()).hexdigest()
    locks = Path.home() / ".config/rsync-gui/destinations"
    locks.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (locks / name).open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another job is using this destination.") from None
        yield


def source_id(path):
    s = os.stat(path)
    return f"{s.st_dev}:{s.st_ino}"


def command(cfg, action, **extra):
    host, path = endpoint(cfg.destination)
    request = dict(action=action, destination=path, token=cfg.marker, days=cfg.retention, **extra)
    payload = base64.b64encode(json.dumps(request).encode()).decode()
    if host:
        script = Path(vault.__file__).read_text()
        return [*SSH, "--", host, shlex.join(["python3", "-I", "-c", script, payload])]
    return [sys.executable, "-I", vault.__file__, payload]


def operation(cfg, action, **extra):
    result = subprocess.run(command(cfg, action, **extra), capture_output=True, timeout=60,
                            stdin=subprocess.DEVNULL)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip()[-512:] or "Destination check failed.")
    value = json.loads(result.stdout)
    if action == "begin":
        _, dst = endpoint(cfg.destination)
        archive = Path(value)
        if (archive.name != "data" or archive.parent.parent != Path(dst) / vault.ARCHIVE
                or not vault.GENERATION.fullmatch(archive.parent.name)):
            raise ValueError("Invalid version path returned by the destination.")
    return value


def enroll(cfg, days):
    validated = cfg.validated()
    with destination_lock(cfg.destination):
        token = operation(replace(cfg, retention=days), "enroll")
        return replace(cfg, marker=token, retention=days, source_identity=source_id(validated.source))


def verify(cfg):
    if cfg.marker:
        if source_id(cfg.source) != cfg.source_identity:
            raise ValueError("Source directory changed. Check the mount.")
        operation(cfg, "check")


def restore(cfg, key, relative, output):
    target = Path(output).absolute()
    if not target.is_absolute() or target.exists() or target.is_symlink():
        raise ValueError("Choose a new file. Existing files are never overwritten.")
    host, path = endpoint(cfg.destination)
    protected = [Path(cfg.source).resolve()]
    if not host:
        protected.append(Path(path))
    if any(p in target.resolve().parents for p in protected):
        raise ValueError("Restore outside both sync folders.")
    with destination_lock(cfg.destination), tempfile.NamedTemporaryFile(dir=target.parent) as tmp:
        result = subprocess.run(command(cfg, "restore", key=key, relative=relative),
                                stdin=subprocess.DEVNULL, stdout=tmp, stderr=subprocess.PIPE)
        if result.returncode:
            raise ValueError(result.stderr.decode(errors="replace")[-512:])
        os.fsync(tmp.fileno())
        os.link(tmp.name, target)


def available(cfg, run):
    host, path = endpoint(cfg.destination)
    if not host:
        return shutil.disk_usage(path if os.path.exists(path) else Path(path).parent).free
    lines = []
    script = (f"p={shlex.quote(path)}; test -d \"$p\" || p=$(dirname \"$p\"); "
              'test -w "$p" && command -v rsync >/dev/null && stat -fLc "%a %S" "$p"')
    code = run([*SSH, "--", host, "sh -c " + shlex.quote(script)], lines.append)
    if code == 255:
        raise ValueError("SSH connection failed. Check the host key, network and key authentication.")
    if code or not lines or not re.fullmatch(r"[0-9]+ [0-9]+", lines[-1]):
        raise ValueError("Cannot check remote free space. Check permissions, rsync and GNU stat.")
    blocks, size = map(int, lines[-1].split())
    return blocks * size


def space_check(cfg, required, run):
    free = available(cfg, run)
    if required > free:
        raise ValueError(f"Insufficient destination space. Estimated {required:,} bytes, {free:,} available.")
