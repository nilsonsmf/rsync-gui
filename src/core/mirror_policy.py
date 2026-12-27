"""Limits and directory binding for explicitly authorized mirror timers."""
import hashlib
import json
import re
import shlex
from dataclasses import dataclass

from .config import REMOTE
from .preview import identities, prepare, preview
from .remote import SSH, _directory


@dataclass(frozen=True)
class MirrorPolicy:
    maximum: int
    percent: int
    binding: str

    def __post_init__(self):
        if (type(self.maximum) is not int or not 0 <= self.maximum <= 1000
                or type(self.percent) is not int or not 0 <= self.percent <= 100):
            raise ValueError("Choose 0–1000 deletions and 0–100 percent.")
        if not re.fullmatch("[0-9a-f]{64}", self.binding):
            raise ValueError("Invalid directory binding.")

    @classmethod
    def parse(cls, token):
        maximum, percent, binding = token.split(":")
        return cls(int(maximum), int(percent), binding)

    @classmethod
    def capture(cls, cfg, run, maximum, percent):
        cfg = cfg.validated()
        if not cfg.delete or cfg.dry_run:
            raise ValueError("Expected a mirror profile.")
        return cls(maximum, percent, binding(cfg, identities(cfg, run)))

    def token(self):
        return f"{self.maximum}:{self.percent}:{self.binding}"

    def limit(self, files):
        return min(self.maximum, files * self.percent // 100)

    def verify(self, cfg, directories):
        if binding(cfg, directories) != self.binding:
            raise ValueError("Source or destination changed. Check mounts and authorize again.")


def binding(cfg, directories):
    data = json.dumps([cfg.source, cfg.destination, directories])
    return hashlib.sha256(data.encode()).hexdigest()


def file_count(cfg, directories, run):
    # Stream one marker per regular file. Never parse names or accept a partial count.
    marker = r"f\n"
    expression = ["-name", ".rsync-gui-versions", "-prune", "-o", "-name", ".rsync-gui-id",
                  "-prune", "-o", "-type", "f", "-printf", marker]
    if REMOTE.fullmatch(cfg.destination):
        host, check = _directory(cfg)
        script = (check + f'test "$identity" = {directories[1]} && '
                  + "exec find . " + shlex.join(expression))
        command = [*SSH, "--", host, "sh -c " + shlex.quote(script)]
    else:
        command = ["find", cfg.destination, *expression]
    count = 0

    def collect(line):
        nonlocal count
        if line != "f":
            raise ValueError("Unexpected output while counting destination files.")
        count += 1

    if run(command, collect):
        raise ValueError("Could not count destination files. Check permissions and GNU find.")
    return count


def scheduled_plan(config, execute, run, policy):
    cfg = config.validated()
    policy.verify(cfg, identities(cfg, run))
    first = preview(cfg, execute, run)
    policy.verify(cfg, first.directories)
    count = len(first.deletions)
    if count:
        limit = policy.maximum
        if count <= limit:
            limit = policy.limit(file_count(cfg, first.directories, run))
        if count > limit:
            raise ValueError(f"Preview lists {count} deletions. Schedule allows {limit}.")
    # The interactive confirmation path already repeats the entire preview,
    # compares directories and deletion names and sets --max-delete.
    return prepare(config, execute, first, run)
