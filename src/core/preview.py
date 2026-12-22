import os
import re
from dataclasses import dataclass, replace

from .config import RsyncConfig
from .job import exit_message


class PreviewFailed(ValueError):
    def __init__(self, code: int):
        self.code = code
        super().__init__(f"Preview failed: {exit_message(code)}. No synchronization started.")


@dataclass(frozen=True)
class Preview:
    config: RsyncConfig
    directories: tuple
    deletions: tuple[str, ...]


def identities(config: RsyncConfig) -> tuple:
    return tuple((s.st_dev, s.st_ino) for s in
                 (os.stat(config.source), os.stat(config.destination)))


def preview(config: RsyncConfig, execute) -> Preview:
    cfg = config.validated()
    before = identities(cfg)
    args = replace(cfg, dry_run=True).build_args(listing=True)
    removed = []

    def collect(line):
        if line.startswith("*deleting"):
            match = re.fullmatch(r"\*deleting *\|(.+)", line)
            if not match:
                raise ValueError("Unrecognized deletion output.")
            removed.append(match[1])
            if len(removed) > 1000:
                raise ValueError("More than 1000 deletions. Review the directories.")

    code = execute(args, collect)
    if code:
        raise PreviewFailed(code)
    if before != identities(cfg):
        raise ValueError("Directory changed during preview.")
    return Preview(cfg, before, tuple(sorted(removed)))


def prepare(config: RsyncConfig, execute, approved: Preview | None):
    cfg = config.validated()
    if cfg.delete and not cfg.dry_run:
        current = preview(cfg, execute)
        if approved is None:
            return current
        if current != approved or cfg.validated() != cfg:
            raise ValueError("Preview changed. Review the operation again.")
        return cfg.build_args(len(current.deletions))
    return cfg.build_args()
