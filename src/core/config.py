import os
import re
import shlex
from dataclasses import dataclass, replace
from pathlib import Path


DEFAULT_RSYNC_OPTIONS = ["-av", "--no-human-readable", "--out-format=File: %n%L"]
FLAGS = {"--checksum", "--update", "--ignore-existing", "--one-file-system"}
REMOTE = re.compile(r"(?:[\w.][\w.-]*@)?[a-zA-Z0-9][a-zA-Z0-9.-]*:(/[^\s]*)")


def safe_remote_path(path: str) -> bool:
    return bool(re.fullmatch(r"/[a-zA-Z0-9_./-]+", path)
                and Path(path).parts[1:] and ".." not in Path(path).parts)


def extra_args(text: str) -> list[str]:
    args = shlex.split(text)
    for arg in args:
        if arg in FLAGS:
            continue
        name, _, pattern = arg.partition("=")
        if name not in {"--exclude", "--include"} or not pattern or "\0" in pattern:
            raise ValueError(f"Unsupported option: {arg}")
    return args


@dataclass(frozen=True)
class RsyncConfig:
    source: str = ""
    destination: str = ""
    extra_options: str = ""
    dry_run: bool = False
    delete: bool = False
    compress: bool = False
    partial: bool = False
    bwlimit: str = ""
    marker: str = ""
    source_identity: str = ""
    retention: int = 0

    def validated(self) -> "RsyncConfig":
        extra_args(self.extra_options)
        if (type(self.retention) is not int or self.retention not in (0, 7, 15, 30, 90)
                or (self.retention and not self.marker)
                or bool(self.marker) != bool(self.source_identity)
                or (self.marker and not re.fullmatch("[a-f0-9]{32}", self.marker))):
            raise ValueError("Invalid profile protection settings.")
        if self.bwlimit and not re.fullmatch(r"[1-9][0-9]{0,8}", self.bwlimit):
            raise ValueError("Bandwidth must be a positive integer in KiB/s.")
        if not Path(self.source).is_absolute():
            raise ValueError("Select an absolute local source path.")
        src = Path(self.source).resolve(strict=True)
        if not src.is_dir() or not os.access(src, os.R_OK | os.X_OK):
            raise ValueError("Source must be a readable directory.")
        if self.delete and not any(entry.name not in {".rsync-gui-id", ".rsync-gui-versions"}
                                   for entry in src.iterdir()):
            raise ValueError("Cannot mirror an empty source. Check the mount.")
        remote = REMOTE.fullmatch(self.destination)
        if remote:
            path = remote[1]
            if not safe_remote_path(path) or ".rsync-gui-versions" in Path(path).parts:
                raise ValueError("Choose a non-root remote directory without special characters.")
            if self.delete:
                host = self.destination.split(":", 1)[0]
                path = "/" + "/".join(Path(path).parts[1:])
                return replace(self, source=str(src), destination=host + ":" + path)
            return replace(self, source=str(src))
        target = Path(self.destination)
        if not target.is_absolute():
            raise ValueError("Use an absolute path or [user@]host:/directory.")
        dst = target.resolve(strict=self.delete)
        if ".rsync-gui-versions" in dst.parts:
            raise ValueError("Cannot sync into the version archive.")
        if dst == Path("/") or src == dst or src in dst.parents or dst in src.parents:
            raise ValueError("Root, identical and overlapping directories are unsafe.")
        parent = dst if dst.exists() else dst.parent
        if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
            raise ValueError("Destination or its parent must be a writable directory.")
        return replace(self, source=str(src), destination=str(dst))

    def build_args(self, approved: int | None = None, *, listing: bool = False) -> list[str]:
        args = ["-a", "--itemize-changes", "--out-format=%i|%n"] if listing else list(DEFAULT_RSYNC_OPTIONS)
        if self.dry_run:
            args.append("--dry-run")
        elif not listing:
            args.append("--info=progress2")
        if self.delete:
            args.append("--delete")
            if not self.dry_run:
                if approved is None or approved < 0:
                    raise ValueError("Deletion preview required.")
                args.append(f"--max-delete={approved or -1}")
        if self.compress:
            args.append("-z")
        if self.partial:
            args.append("--partial")
        if self.bwlimit:
            args.append(f"--bwlimit={self.bwlimit}")
        args.extend(["--exclude=.rsync-gui-id", "--exclude=.rsync-gui-versions"])
        args.extend(extra_args(self.extra_options))
        return [*args, "--", self.source.rstrip("/") + "/", self.destination]
