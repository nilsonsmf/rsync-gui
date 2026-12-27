"""Directory binding for explicitly authorized mirror timers."""
import hashlib
import json
import re
from dataclasses import dataclass

from .preview import identities, prepare, preview


@dataclass(frozen=True)
class MirrorPolicy:
    binding: str

    def __post_init__(self):
        if not re.fullmatch("[0-9a-f]{64}", self.binding):
            raise ValueError("Invalid directory binding.")

    @classmethod
    def parse(cls, token):
        if not token.startswith("v2:"):
            raise ValueError("Save this mirror schedule again to authorize unrestricted deletions.")
        return cls(token[3:])

    @classmethod
    def capture(cls, cfg, run):
        cfg = cfg.validated()
        if not cfg.delete or cfg.dry_run:
            raise ValueError("Expected a mirror profile.")
        return cls(binding(cfg, identities(cfg, run)))

    def token(self):
        return f"v2:{self.binding}"

    def verify(self, cfg, directories):
        if binding(cfg, directories) != self.binding:
            raise ValueError("Source or destination changed. Check mounts and authorize again.")


def binding(cfg, directories):
    data = json.dumps([cfg.source, cfg.destination, directories])
    return hashlib.sha256(data.encode()).hexdigest()


def scheduled_plan(config, execute, run, policy):
    cfg = config.validated()
    policy.verify(cfg, identities(cfg, run))
    first = preview(cfg, execute, run)
    policy.verify(cfg, first.directories)
    # The interactive confirmation path already repeats the entire preview,
    # compares directories and deletion names and sets --max-delete.
    return prepare(config, execute, first, run)
