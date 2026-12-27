from pathlib import Path
import re
from dataclasses import dataclass

from .storage import Storage
from .protection import destination_lock, verify, operation

from .job import JobState, outcome
from .process import Cancelled, ProcessRunner
from .config import REMOTE, RsyncConfig
from .preview import Preview, PreviewFailed, prepare
from .progress_parser import OutputBuffer, RsyncProgressParser


@dataclass
class RsyncResult:
    return_code: int = 0
    bytes_sent: int | None = None
    bytes_received: int | None = None


_TOTALS = re.compile(r"^sent +([0-9]+) bytes +received +([0-9]+) bytes(?: +|$)")


class SyncEngine:
    def __init__(self, config: RsyncConfig, approved: Preview | None = None,
                 phase_changed=None, output=None):
        self.phase_changed = phase_changed or (lambda state: None)
        self._config = config
        self._approved = approved
        self._runner = ProcessRunner()
        self.output = output or OutputBuffer()
        self.state = JobState.STARTING
        self.result: RsyncResult | Preview | None = None
        self.error = ""
        self.exit_code = None
        self.archive_status = ""

    def run(self, authorize=None) -> None:
        try:
            with destination_lock(self._config.destination):
                self._sync(authorize)
        except Cancelled:
            self.state = JobState.CANCELLED
        except Exception as exc:
            blocked = authorize and self.state in (JobState.PREVIEWING, JobState.STARTING)
            self.state = JobState.BLOCKED if blocked else JobState.FAILED
            if isinstance(exc, PreviewFailed):
                self.exit_code = exc.code
            self.error = f"{type(exc).__name__}: {exc}"

    def _sync(self, authorize):
        self._runner.check_cancelled()
        if not self._config.dry_run:
            self.state = JobState.PREVIEWING
            self.phase_changed(self.state)
        verify(self._config)
        if authorize:
            from .mirror_policy import scheduled_plan
            policy = authorize()
            plan = scheduled_plan(self._config, self._execute, self._runner.run, policy)
            if authorize() != policy:
                raise ValueError("Mirror authorization changed during preview.")
        else:
            plan = prepare(self._config, self._execute, self._approved, self._runner.run)
        self._runner.check_cancelled()
        if isinstance(plan, Preview):
            self.state = JobState.AWAITING_CONFIRMATION
            self.result = plan
            return
        verify(self._config)
        if self._config.retention and not self._config.dry_run:
            archive = operation(self._config, "begin")
            plan[:0] = ["--backup", "--backup-dir=" + archive]
        self._runner.check_cancelled()
        self.state = JobState.RUNNING
        self.phase_changed(self.state)
        result = RsyncResult()

        def parse(line):
            progress = RsyncProgressParser.parse(line)
            if progress is not None:
                self.output.update(progress)
                return
            self.output.append(line)
            if totals := _TOTALS.match(line):
                result.bytes_sent, result.bytes_received = map(int, totals.groups())

        result.return_code = self._execute(plan, parse)
        self.exit_code = result.return_code
        self.result = result
        self.state = outcome(result.return_code, self._config.dry_run)
        if self.state is JobState.COMPLETED and self._config.retention:
            try:
                keys = operation(self._config, "prune")
                self.archive_status = "created" if Path(archive).parent.name in keys else "empty"
            except Exception as exc:
                self.archive_status = "unknown"
                self.error = f"Sync completed. Version cleanup failed: {exc}"

    def _execute(self, args, consume) -> int:
        def output(line):
            if self.state is JobState.PREVIEWING:
                self.output.append(f"[Preview] {line}")
            consume(line)

        return self._runner.run(["rsync", *args], output)

    def stop(self) -> None:
        self._runner.cancel()

    @property
    def status(self):
        if self.state is JobState.AWAITING_CONFIRMATION:
            return "Cancelled"
        return self.state.name.title()

    def record(self, elapsed, profile="", origin="gui"):
        cfg = self._config
        flags = [name for name in ("dry_run", "delete", "compress", "partial")
                 if getattr(cfg, name)]
        if self.archive_status:
            flags.extend([f"retention_days={cfg.retention}", f"archive={self.archive_status}"])
        if self.state is JobState.BLOCKED:
            flags.append("blocked=" + self.error.partition(": ")[2][:512])
        destination = cfg.destination
        if not destination.startswith("/") and not REMOTE.fullmatch(destination):
            destination = "(invalid destination)"
        return Storage.make_record(
            source=cfg.source if cfg.source.startswith("/") else "(invalid source)",
            destination=destination, options=" ".join(flags),
            bytes_sent=getattr(self.result, "bytes_sent", None),
            bytes_received=getattr(self.result, "bytes_received", None),
            elapsed_seconds=int(elapsed), status=self.status, exit_code=self.exit_code,
            profile=profile, origin=origin,
        )
