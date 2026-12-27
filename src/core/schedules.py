"""User timers for saved copy profiles. Never invoke a shell."""
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from .mirror_policy import MirrorPolicy
from .process import ProcessRunner
from .profiles import validate_name
from .storage import AtomicFile

DAYS = {"daily": "", "weekdays": "Mon..Fri ", **{
    day: day + " " for day in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")}}
PREFIX = "rsync-gui-"
MARK = "# Managed by rsync-gui v1\n"


def fingerprint(config):
    data = asdict(config)
    if not config.marker:
        for key in ("marker", "source_identity", "retention"):
            del data[key]  # Preserve existing 0.9.2 service fingerprints.
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def launcher_path():
    path = Path(os.environ.get("RSYNC_GUI_LAUNCHER", sys.argv[0])).absolute()
    if path.name != "rsync-gui" or not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError("Use the installed rsync-gui launcher to create a schedule.")
    return str(path)


def units(name, days, at, launcher, digest, policy=None):
    validate_name(name)
    if days not in DAYS or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at, re.ASCII):
        raise ValueError("Choose a valid day and local time (HH:MM).")
    if not Path(launcher).is_absolute() or any(c in launcher for c in '\n\r\0"\\'):
        raise ValueError("Unsupported launcher path.")
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Invalid profile fingerprint.")
    path = launcher.replace("%", "%%")
    extra = f" --mirror-policy {policy.token()}" if policy else ""
    service = MARK + f"""[Unit]
Description=Rsync GUI sync for {name}

[Service]
Type=oneshot
ExecStart=:"{path}" run {name} --scheduled --json --expected-profile {digest}{extra}
"""
    timer = MARK + f"""[Unit]
Description=Rsync GUI schedule for {name}

[Timer]
OnCalendar={DAYS[days]}*-*-* {at}:00
AccuracySec=1s
Persistent=false

[Install]
WantedBy=timers.target
"""
    return service, timer


def systemctl(*args):
    try:
        result = subprocess.run(["systemctl", "--user", "--no-pager", *args],
                                capture_output=True, text=True, timeout=8,
                                env={**os.environ, "LC_ALL": "C", "SYSTEMD_COLORS": "0"})
    except subprocess.TimeoutExpired as exc:
        raise OSError("Timed out waiting for the systemd user manager.") from exc
    if result.returncode:
        raise OSError(result.stderr.strip() or "Cannot contact the systemd user manager.")
    return result.stdout


def properties(output):
    result = {}
    for block in output.strip().split("\n\n"):
        row = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if "Id" in row:
            result[row["Id"]] = row
    return result


class Schedules:
    def __init__(self, profiles, history, directory=None, ctl=systemctl):
        self.profiles = profiles
        self.history = history
        self.ctl = ctl
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.directory = directory or config / "systemd/user"

    def _paths(self, name):
        validate_name(name)
        return tuple(self.directory / (PREFIX + name + suffix) for suffix in (".service", ".timer"))

    @staticmethod
    def _owned(path):
        if path.is_symlink():
            raise ValueError(f"Refusing symlink: {path}")
        if not path.exists():
            return None
        data = path.read_text(encoding="utf-8")
        if not data.startswith(MARK):
            raise ValueError(f"Unmanaged unit: {path}")
        return data

    @staticmethod
    def _policy(service):
        match = re.search(r" --mirror-policy (\S+)$", service or "", re.MULTILINE)
        if not match or re.fullmatch(r"[0-9]+:[0-9]+:[0-9a-f]{64}", match[1]):
            # Legacy timers authorized only limited deletions.
            return None
        return MirrorPolicy.parse(match[1])

    def authorized(self, name, digest, token):
        service, timer = map(self._owned, self._paths(name))
        policy = self._policy(service)
        if not policy:
            raise ValueError("Save the mirror schedule again to authorize unrestricted deletions.")
        if (not timer or token != policy.token()
                or f" --expected-profile {digest} --mirror-policy {token}\n" not in service):
            raise ValueError("Mirror schedule missing or changed. Authorize again.")
        return policy

    def _state(self, timers):
        if not timers:
            return {}
        output = self.ctl("show", "--property=Id,ActiveState,UnitFileState,NextElapseUSecRealtime",
                          *timers)
        return properties(output)

    def rows(self):
        profiles = self.profiles.all()
        names = set(profiles)
        for path in self.directory.glob(PREFIX + "*.timer"):
            if not path.is_symlink() and path.is_file() and path.read_text().startswith(MARK):
                names.add(path.stem[len(PREFIX):])
        timers = {}
        for name in sorted(names):
            service, timer = self._paths(name)
            if timer.exists():
                timers[name] = (self._owned(service) or "", self._owned(timer))
        states = self._state([path.name for n in timers for path in self._paths(n)])
        last = self.history.last_scheduled()
        result = []
        for name in sorted(names):
            cfg = profiles.get(name)
            job = last.get(name)
            policy = None
            service_failed = False
            state, calendar, upcoming = "Not scheduled", "", ""
            if name in timers:
                service, timer = timers[name]
                policy = self._policy(service)
                service_path, timer_path = self._paths(name)
                info = states.get(timer_path.name, {})
                service_failed = states.get(service_path.name, {}).get("ActiveState") == "failed"
                calendar = next((line[11:] for line in timer.splitlines()
                                 if line.startswith("OnCalendar=")), "")
                calendar = calendar.replace("*-*-* ", "").removesuffix(":00")
                active = info.get("ActiveState") == "active"
                enabled = info.get("UnitFileState") == "enabled"
                state = "Check timer"
                if active and enabled:
                    state = "Active"
                elif info.get("ActiveState") == "inactive" and info.get("UnitFileState") == "disabled":
                    state = "Paused"
                if active:
                    upcoming = info.get("NextElapseUSecRealtime", "")
                if not cfg or fingerprint(cfg) not in service:
                    state = "Profile changed" if cfg else "Profile missing"
                elif cfg.delete and not policy:
                    state = "Reauthorize"
                    upcoming = ""
            result.append(dict(profile=name, state=state, mirror=bool(cfg and cfg.delete),
                               calendar=calendar, next_run=upcoming,
                               running=self.profiles.running(name), service_failed=service_failed,
                               last_status=job.status if job else "",
                               last_finished=job.timestamp if job else ""))
        return result

    def run_now(self, name, expected):
        service, timer = self._paths(name)
        cfg = self.profiles.get(name)
        content = self._owned(service)
        if not content or not self._owned(timer) or fingerprint(cfg) != expected or expected not in content:
            raise ValueError("Save the schedule again before starting it.")
        if cfg.delete and not self._policy(content):
            raise ValueError("Missing mirror authorization.")
        if self.profiles.running(name):
            raise ValueError("Profile is already running.")
        self.ctl("start", "--no-block", service.name)

    def change(self, action, name, days="daily", at="", expected=None,
               allow_mirror=False):
        paths = self._paths(name)
        with AtomicFile(self.history.directory / "schedules")._locked():
            old = [self._owned(path) for path in paths]
            if action not in ("set", "pause", "resume", "remove"):
                raise ValueError("Unknown schedule action.")
            if action != "set" and not old[1]:
                raise ValueError("No schedule for this profile.")
            if action in ("set", "resume"):
                cfg = self.profiles.get(name)
                if cfg.delete and not allow_mirror:
                    raise ValueError("Mirrors require explicit authorization to delete files.")
                if allow_mirror and not cfg.delete:
                    raise ValueError("The selected profile is not a mirror.")
                cfg.validated()
                digest = fingerprint(cfg)
                if expected and expected != digest:
                    raise ValueError("Profile changed. Review its settings again.")
                if action == "resume" and digest not in (old[0] or ""):
                    raise ValueError("Profile changed. Save the schedule again.")
                policy = None
                if cfg.delete:
                    if action == "resume":
                        policy = self._policy(old[0])
                        if not policy:
                            raise ValueError("Save the schedule again to authorize mirroring.")
                    current = MirrorPolicy.capture(cfg, ProcessRunner().run)
                    if policy and current != policy:
                        raise ValueError("Directory changed. Review mounts and save the schedule again.")
                    policy = current
                if action == "set":
                    contents = units(name, days, at, launcher_path(), digest, policy)
            timer = paths[1].name
            info = self._state([timer]).get(timer, {}) if old[1] else {}
            if not old[1]:
                self.ctl("show", "--property=Version")
            enabled = info.get("UnitFileState") == "enabled"
            active = info.get("ActiveState") == "active"
            try:
                if action in ("pause", "remove", "set") and old[1]:
                    self.ctl("disable", "--now", timer)
                if action in ("set", "remove"):
                    self.directory.mkdir(parents=True, exist_ok=True)
                    for i, path in enumerate(paths):
                        if action == "remove":
                            path.unlink(missing_ok=True)
                        else:
                            AtomicFile(path)._write(contents[i].encode())
                    self.ctl("daemon-reload")
                if action in ("set", "resume"):
                    self.ctl("enable", "--now", timer)
            except OSError:
                try:
                    if paths[1].exists():
                        self.ctl("disable", "--now", timer)
                except OSError:
                    pass
                for path, content in zip(paths, old):
                    if content is None:
                        path.unlink(missing_ok=True)
                    else:
                        AtomicFile(path)._write(content.encode())
                self.ctl("daemon-reload")
                if enabled:
                    self.ctl("enable", timer)
                if active:
                    self.ctl("start", timer)
                raise
