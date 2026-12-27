"""Headless profile commands. No Qt imports."""

import json
import signal
import sys
import time
from dataclasses import asdict, replace

from .core.config import RsyncConfig
from .core.job import JobState, exit_message


class Console:
    def __init__(self, quiet):
        self.quiet = quiet

    def append(self, line):
        if not self.quiet:
            print(line, flush=True)

    def update(self, progress):
        if sys.stderr.isatty() and not self.quiet:
            print(f"{progress.percent}%  {progress.rate}  ETA {progress.remaining or '—'}",
                  file=sys.stderr)


def add_commands(parser):
    commands = parser.add_subparsers(dest="command")
    schedule = commands.add_parser("schedule", help="Manage systemd user timers")
    actions = schedule.add_subparsers(dest="action", required=True)
    actions.add_parser("list").add_argument("--json", action="store_true")
    for action in ("set", "pause", "resume", "remove"):
        cmd = actions.add_parser(action)
        cmd.add_argument("name")
        if action in ("set", "resume"):
            cmd.add_argument("--allow-mirror", action="store_true",
                             help="Authorize unattended overwrites and deletions for this mirror")
        if action == "set":
            cmd.add_argument("--max-delete", type=int, default=50)
            cmd.add_argument("--max-percent", type=int, default=10)
            cmd.add_argument("--at", required=True, metavar="HH:MM")
            cmd.add_argument("--days", default="daily", help="daily, weekdays or Mon through Sun")
    for name, help_text in (
        ("save", "Create or replace a profile"),
        ("list", "List saved profiles"),
        ("show", "Show the settings of a profile"),
        ("remove", "Remove a profile without touching its data"),
        ("run", "Run a saved profile"),
        ("status", "Show active profiles and latest results"),
        ("logs", "Show recent job summaries"),
    ):
        cmd = commands.add_parser(name, help=help_text)
        if name != "list":
            cmd.add_argument("name", **({"nargs": "?"} if name in ("logs", "status") else {}))
        if name == "save":
            cmd.add_argument("source")
            cmd.add_argument("destination")
            cmd.add_argument("--replace", action="store_true", help="Allow replacing an existing profile")
            cmd.add_argument("--mirror", action="store_true", help="Manual mirrors require GUI confirmation")
            cmd.add_argument("--compress", action="store_true")
            cmd.add_argument("--partial", action="store_true")
            cmd.add_argument("--bwlimit", default="", metavar="KIB_PER_SECOND")
            cmd.add_argument("--extra", default="", help="Allowed rsync arguments, e.g. --extra=--checksum")
        if name == "run":
            import argparse
            cmd.add_argument("--mirror-policy", help=argparse.SUPPRESS)
            cmd.add_argument("--expected-profile", help=argparse.SUPPRESS)
            cmd.add_argument("--scheduled", action="store_true",
                             help="Label this invocation as started by an external scheduler")
            cmd.add_argument("--dry-run", action="store_true")
        if name == "logs":
            cmd.add_argument("--origin", choices=("gui", "cli", "scheduled", "legacy"))
            cmd.add_argument("--issues", action="store_true", help="Blocks, failures, partial transfers and cancellations")
            cmd.add_argument("--limit", type=int, default=100)
            cmd.add_argument("--offset", type=int, default=0)
        if name in ("list", "show", "run", "status", "logs"):
            cmd.add_argument("--json", action="store_true", help="Write machine-readable output")


def emit(value, machine):
    if machine:
        print(json.dumps(value, ensure_ascii=True))
        return
    rows = value if isinstance(value, list) else [value]
    if not rows:
        print("No entries.")
    for row in rows:
        print("  ".join(f"{key}={str(val)!r}" for key, val in row.items() if val not in ("", None)))


def run_profile(store, history, args):
    import yaml
    from .core.engine import SyncEngine

    with store.acquire(args.name):
        config = replace(store.get(args.name), dry_run=args.dry_run)
        from .core.schedules import Schedules, fingerprint
        authorize = None
        if args.mirror_policy and args.scheduled and not args.dry_run and args.expected_profile:
            def authorize():
                if not config.delete or fingerprint(config) != args.expected_profile or store.get(args.name) != config:
                    raise ValueError("Profile changed. Review and save the schedule again.")
                return Schedules(store, history).authorized(
                    args.name, args.expected_profile, args.mirror_policy)
        elif args.expected_profile and fingerprint(config) != args.expected_profile:
            raise ValueError("Profile changed. Review and save the schedule again.")
        elif config.delete and not config.dry_run:
            raise ValueError("Mirror requires confirmation in the GUI. Use --dry-run to preview.")
        engine = SyncEngine(config, output=Console(args.json))
        started = time.monotonic()
        previous = {sig: signal.signal(sig, lambda *_: engine.stop())
                    for sig in (signal.SIGINT, signal.SIGTERM)}
        try:
            engine.run(authorize)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
        record = engine.record(time.monotonic() - started, args.name,
                               "scheduled" if args.scheduled else "cli")
        try:
            history.add_job(record)
        except (OSError, yaml.YAMLError, ValueError) as exc:
            print(f"Could not save history: {exc}", file=sys.stderr)
        if args.scheduled:
            from .core.notifications import notify
            notify(record)
        if history.warning:
            print(history.warning, file=sys.stderr)
        emit(asdict(record), args.json)
        if engine.error:
            print(engine.error, file=sys.stderr)
        if engine.state is JobState.CANCELLED:
            return 130
        if engine.exit_code is None:
            return 1
        if engine.exit_code:
            print(exit_message(engine.exit_code), file=sys.stderr)
        return engine.exit_code if engine.exit_code >= 0 else 128 - engine.exit_code


def dispatch(args):
    import yaml
    from .core.profiles import ProfileStore
    from .core.storage import Storage

    profiles, history = ProfileStore(), Storage()
    try:
        if args.command == "schedule":
            from .core.schedules import Schedules
            timers = Schedules(profiles, history)
            if args.action == "list":
                emit(timers.rows(), args.json)
            else:
                timers.change(args.action, args.name, getattr(args, "days", "daily"),
                              getattr(args, "at", ""), allow_mirror=getattr(args, "allow_mirror", False),
                              maximum=getattr(args, "max_delete", 50), percent=getattr(args, "max_percent", 10))
                print(f"Schedule updated for {args.name}")
        elif args.command == "save":
            cfg = RsyncConfig(source=args.source, destination=args.destination,
                              delete=args.mirror, compress=args.compress, partial=args.partial,
                              bwlimit=args.bwlimit, extra_options=args.extra)
            profiles.save(args.name, cfg, args.replace)
            print(f"Saved {args.name}")
        elif args.command == "remove":
            profiles.remove(args.name)
            print(f"Removed {args.name}")
        elif args.command == "list":
            emit([{"name": name, "source": cfg.source, "destination": cfg.destination,
                   "mode": "mirror" if cfg.delete else "copy"}
                  for name, cfg in profiles.all().items()], args.json)
        elif args.command == "show":
            data = asdict(profiles.get(args.name))
            del data["dry_run"]
            emit(data, args.json)
        elif args.command == "run":
            return run_profile(profiles, history, args)
        elif args.command == "logs":
            from .core.storage import RETENTION
            if not 1 <= args.limit <= RETENTION or not 0 <= args.offset <= RETENTION:
                raise ValueError(f"Use a limit of 1–{RETENTION} and an offset of 0–{RETENTION}.")
            jobs = history.get_job_history(profile=args.name, origin=args.origin, issues=args.issues,
                                           limit=args.limit, offset=args.offset)
            if history.warning:
                print(history.warning, file=sys.stderr)
                if history.read_failed:
                    return 2
            emit([asdict(j) for j in jobs], args.json)
        else:
            names = profiles.all()
            if args.name:
                profiles.get(args.name)
                names = [args.name]
            rows = []
            for name, (last, real, success) in history.latest(names).items():
                rows.append({"name": name, "running": profiles.running(name),
                             "last_status": last.status if last else "No history",
                             "last_finished": last.timestamp if last else None,
                             "last_origin": last.origin if last else None,
                             "last_sync_status": real.status if real else None,
                             "last_sync_finished": real.timestamp if real else None,
                             "last_success": success.timestamp if success else None})
            if history.warning:
                print(history.warning, file=sys.stderr)
            emit(rows, args.json)
        return 0
    except (ValueError, OSError, RuntimeError, yaml.YAMLError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
