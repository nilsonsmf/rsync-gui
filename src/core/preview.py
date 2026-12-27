import os
import re
from dataclasses import dataclass, replace

from .config import REMOTE, RsyncConfig
from .remote import guarded_args, probe
from .protection import space_check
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


def identities(config: RsyncConfig, run) -> tuple:
    def local(path):
        info = os.stat(path)
        return info.st_dev, info.st_ino

    source = local(config.source)
    if REMOTE.fullmatch(config.destination):
        return source, probe(config, run)
    return source, local(config.destination)


def checked_args(cfg, directories, **kwargs):
    args = cfg.build_args(**kwargs)
    if REMOTE.fullmatch(cfg.destination):
        return guarded_args(cfg, args, directories[1])
    return args


def preview(config: RsyncConfig, execute, run=None) -> Preview:
    cfg = config.validated()
    before = identities(cfg, run)
    args = checked_args(replace(cfg, dry_run=True), before, listing=True)
    args[:0] = ["--stats", "--no-human-readable"]
    removed = []

    def collect(line):
        if line.startswith("*deleting"):
            match = re.fullmatch(r"\*deleting *\|(.+)", line)
            if not match:
                raise ValueError("Unrecognized deletion output.")
            removed.append(match[1])
            if len(removed) > 1000:
                raise ValueError("More than 1000 deletions. Review the directories.")

    code = estimate(cfg, args, execute, run, collect)
    if code:
        raise PreviewFailed(code)
    if before != identities(cfg, run):
        raise ValueError("Directory changed during preview.")
    return Preview(cfg, before, tuple(sorted(removed)))


def prepare(config: RsyncConfig, execute, approved: Preview | None, run=None):
    cfg = config.validated()
    if cfg.delete and not cfg.dry_run:
        current = preview(cfg, execute, run)
        if approved is None:
            return current
        if current != approved or cfg.validated() != cfg:
            raise ValueError("Preview changed. Review the operation again.")
        return checked_args(cfg, current.directories, approved=len(current.deletions))
    if cfg.delete and REMOTE.fullmatch(cfg.destination):
        return checked_args(cfg, identities(cfg, run))
    if not cfg.dry_run:
        args = ["--stats", *replace(cfg, dry_run=True).build_args()]
        code = estimate(cfg, args, execute, run)
        if code:
            raise PreviewFailed(code)
    return cfg.build_args()


def estimate(cfg, args, execute, run, collect=None):
    required = None

    def parse(line):
        nonlocal required
        match = re.fullmatch(r"Total transferred file size: ([0-9,]+) bytes", line)
        if match:
            required = int(match[1].replace(",", ""))
        if collect:
            collect(line)

    code = execute(args, parse)
    if not code and required is not None:
        space_check(cfg, required, run)
    return code
