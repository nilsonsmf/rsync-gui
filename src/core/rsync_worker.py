import os
import re
import subprocess
import time
from dataclasses import dataclass
from threading import Event

from PyQt6.QtCore import QThread, pyqtSignal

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
    progress_updated = pyqtSignal(int)
    output_line = pyqtSignal(str)

    def __init__(self, config: RsyncConfig, approved: Preview | None = None):
        super().__init__()
        self._config = config
        self._approved = approved
        self._cancel = Event()
        self._process: subprocess.Popen | None = None
        self.result: RsyncResult | Preview | None = None
        self.error = ""

    def run(self) -> None:
        try:
            plan = prepare(self._config, self._execute, self._approved)
            if isinstance(plan, Preview):
                self.result = plan
                return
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
        except (OSError, ValueError, RuntimeError) as exc:
            self.error = str(exc)

    def _execute(self, args, consume) -> int:
        if self._cancel.is_set():
            raise InterruptedError("Cancelled")
        with subprocess.Popen(
            ["rsync", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, encoding="utf-8", errors="surrogateescape",
            env={**os.environ, "LC_ALL": "C"},
        ) as process:
            self._process = process
            try:
                if self._cancel.is_set():
                    process.terminate()
                for line in process.stdout:
                    line = line.rstrip("\r\n")
                    self.output_line.emit(line.encode(errors="backslashreplace").decode())
                    consume(line)
                return process.wait()
            finally:
                if process.poll() is None:
                    process.kill()
                self._process = None

    def stop(self) -> None:
        self._cancel.set()
        process = self._process
        if process and process.poll() is None:
            process.terminate()
