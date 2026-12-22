import re
from dataclasses import dataclass

from PyQt6.QtCore import QThread, pyqtSignal

from .job import JobState, outcome
from .process import Cancelled, ProcessRunner
from .config import RsyncConfig
from .preview import Preview, PreviewFailed, prepare
from .progress_parser import OutputBuffer, RsyncProgressParser


@dataclass
class RsyncResult:
    return_code: int = 0
    bytes_sent: int | None = None
    bytes_received: int | None = None


_TOTALS = re.compile(r"^sent +([0-9]+) bytes +received +([0-9]+) bytes(?: +|$)")


class RsyncWorker(QThread):
    phase_changed = pyqtSignal(object)

    def __init__(self, config: RsyncConfig, approved: Preview | None = None):
        super().__init__()
        self._config = config
        self._approved = approved
        self._runner = ProcessRunner()
        self.output = OutputBuffer()
        self.state = JobState.STARTING
        self.result: RsyncResult | Preview | None = None
        self.error = ""
        self.exit_code = None

    def run(self) -> None:
        try:
            self._runner.check_cancelled()
            if self._config.delete and not self._config.dry_run:
                self.state = JobState.PREVIEWING
                self.phase_changed.emit(self.state)
            plan = prepare(self._config, self._execute, self._approved)
            self._runner.check_cancelled()
            if isinstance(plan, Preview):
                self.state = JobState.AWAITING_CONFIRMATION
                self.result = plan
                return
            self.state = JobState.RUNNING
            self.phase_changed.emit(self.state)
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
        except Cancelled:
            self.state = JobState.CANCELLED
        except Exception as exc:
            # Exceptions must never escape the Python entry point of a QThread.
            self.state = JobState.FAILED
            if isinstance(exc, PreviewFailed):
                self.exit_code = exc.code
            self.error = f"{type(exc).__name__}: {exc}"

    def _execute(self, args, consume) -> int:
        def output(line):
            if self.state is JobState.PREVIEWING:
                self.output.append(f"[Preview] {line}")
            consume(line)

        return self._runner.run(["rsync", *args], output)

    def stop(self) -> None:
        self._runner.cancel()
