import re
import time
from dataclasses import dataclass

from PyQt6.QtCore import QThread, pyqtSignal

from .job import JobState, outcome
from .process import Cancelled, ProcessRunner
from .config import RsyncConfig
from .preview import Preview, prepare
from .progress_parser import RsyncProgressParser


@dataclass
class RsyncResult:
    return_code: int = 0
    bytes_sent: int = 0
    bytes_received: int = 0
    elapsed_seconds: float = 0.0
    options: str = ""


_SENT_RE = re.compile(r"sent\s+([\d,]+)\s+bytes")
_RECV_RE = re.compile(r"received\s+([\d,]+)\s+bytes")


class RsyncWorker(QThread):
    phase_changed = pyqtSignal(object)
    progress_updated = pyqtSignal(int)
    output_line = pyqtSignal(str)

    def __init__(self, config: RsyncConfig, approved: Preview | None = None):
        super().__init__()
        self._config = config
        self._approved = approved
        self._runner = ProcessRunner()
        self.state = JobState.STARTING
        self.result: RsyncResult | Preview | None = None
        self.error = ""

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
            result = RsyncResult(options=" ".join(plan))
            start = time.monotonic()

            def parse(line):
                percent = RsyncProgressParser.parse(line)
                if percent is not None:
                    self.progress_updated.emit(percent)
                if sent := _SENT_RE.search(line):
                    result.bytes_sent = int(sent[1].replace(",", ""))
                if received := _RECV_RE.search(line):
                    result.bytes_received = int(received[1].replace(",", ""))

            result.return_code = self._execute(plan, parse)
            result.elapsed_seconds = time.monotonic() - start
            self.result = result
            self.state = outcome(result.return_code, self._config.dry_run)
        except Cancelled:
            self.state = JobState.CANCELLED
        except Exception as exc:
            # Exceptions must never escape the Python entry point of a QThread.
            self.state = JobState.FAILED
            self.error = f"{type(exc).__name__}: {exc}"

    def _execute(self, args, consume) -> int:
        def output(line):
            self.output_line.emit(line.encode(errors="backslashreplace").decode())
            consume(line)

        return self._runner.run(["rsync", *args], output)

    def stop(self) -> None:
        self._runner.cancel()
