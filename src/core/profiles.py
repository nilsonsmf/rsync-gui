"""Named sync settings shared by the desktop app and the command line."""

import fcntl
import re
from dataclasses import asdict, fields
from pathlib import Path

import yaml

from .config import RsyncConfig
from .storage import AtomicFile, CONFIG_PATH


def validate_name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
        raise ValueError("Use 1–64 letters, digits, dots, hyphens or underscores. Start with a letter or digit.")


class ProfileStore(AtomicFile):
    def __init__(self, directory=CONFIG_PATH.parent):
        super().__init__(Path(directory) / "profiles.yaml")

    def all(self):
        try:
            data = yaml.safe_load(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (yaml.YAMLError, ValueError, RecursionError, OverflowError) as exc:
            raise ValueError("Cannot read profiles.yaml. Original file preserved.") from exc
        if (not isinstance(data, dict) or set(data) != {"version", "profiles"}
                or type(data["version"]) is not int or data["version"] != 1
                or not isinstance(data["profiles"], dict)):
            raise ValueError("Unsupported profiles.yaml format. Original file preserved.")
        profiles = {}
        schema = {f.name: type(f.default) for f in fields(RsyncConfig) if f.name != "dry_run"}
        for name, values in data["profiles"].items():
            validate_name(name)
            if isinstance(values, dict) and not ({"marker", "source_identity", "retention"} & values.keys()):
                values = dict(values, marker="", source_identity="", retention=0)
            if (not isinstance(values, dict) or set(values) != set(schema)
                    or any(type(values[k]) is not kind for k, kind in schema.items())):
                raise ValueError(f"Invalid settings for profile {name}.")
            profiles[name] = RsyncConfig(**values)
        return profiles

    def get(self, name):
        validate_name(name)
        try:
            return self.all()[name]
        except KeyError:
            raise ValueError(f"Unknown profile: {name}") from None

    def _save(self, profiles):
        entries = {}
        for name, cfg in profiles.items():
            settings = asdict(cfg)
            del settings["dry_run"]
            if not cfg.marker:
                for key in ("marker", "source_identity", "retention"):
                    del settings[key]
            entries[name] = settings
        payload = yaml.safe_dump({"version": 1, "profiles": entries}, allow_unicode=True)
        self._write(payload.encode())

    def save(self, name, config, overwrite=False):
        validate_name(name)
        config.validated()
        with self._locked():
            profiles = self.all()
            if name in profiles and not overwrite:
                raise FileExistsError(f"Profile {name} already exists.")
            previous = profiles.get(name)
            if previous and previous.marker and not config.marker:
                raise ValueError("Protected profile. Load it before editing or save a new profile.")
            profiles[name] = config
            self._save(profiles)

    def protect(self, name, original, days):
        from .protection import enroll
        with self.acquire(name):
            if self.get(name) != original:
                raise ValueError("Profile changed. Refresh and try again.")
            cfg = enroll(original, days)
            with self._locked():
                profiles = self.all()
                if profiles.get(name) != original:
                    raise ValueError("Profile changed while checking the destination.")
                profiles[name] = cfg
                self._save(profiles)
            return cfg

    def remove(self, name):
        validate_name(name)
        with self._locked():
            profiles = self.all()
            if name not in profiles:
                raise ValueError(f"Unknown profile: {name}")
            del profiles[name]
            self._save(profiles)

    def acquire(self, name):
        """The caller keeps this file open for the whole job, including previews."""
        validate_name(name)
        directory = self._path.parent / "running"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        stream = (directory / (name + ".lock")).open("a")
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            stream.close()
            raise BlockingIOError(f"Profile {name} is already running.") from None
        return stream

    def running(self, name):
        try:
            with self.acquire(name):
                return False
        except BlockingIOError:
            return True
