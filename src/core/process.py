"""POSIX subprocess supervision. Only the worker touches the process handle."""

import os
import re
import selectors
import signal
import subprocess
import time
from threading import Event
from typing import Callable


class Cancelled(Exception):
    pass


class ProcessRunner:
    def __init__(self, grace: float = 1.0):
        self._stop = Event()
        self._grace = grace

    def cancel(self) -> None:
        self._stop.set()

    def check_cancelled(self) -> None:
        if self._stop.is_set():
            raise Cancelled

    def run(self, command: list[str], consume: Callable[[str], None]) -> int:
        self.check_cancelled()
        with subprocess.Popen(
            command, start_new_session=True, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env={**os.environ, "LC_ALL": "C"},
        ) as process:
            try:
                self._read(process.stdout, consume)
                # A process can close its output before it finishes.
                while True:
                    self.check_cancelled()
                    try:
                        return process.wait(timeout=0.05)
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.returncode is None:
                    self._shutdown(process)

    def _read(self, stream, consume) -> None:
        pending = b""
        with selectors.DefaultSelector() as selector:
            selector.register(stream, selectors.EVENT_READ)
            while True:
                self.check_cancelled()
                if not selector.select(timeout=0.05):
                    continue
                chunk = os.read(stream.fileno(), 65536)
                if not chunk:
                    if pending:
                        consume(pending.decode("utf-8", "surrogateescape"))
                    return
                lines = re.split(rb"[\r\n]", pending + chunk)
                pending = lines.pop()
                if len(pending) > 1024 * 1024:
                    raise ValueError("Unexpectedly long process output line.")
                for line in lines:
                    if line:
                        self.check_cancelled()
                        consume(line.decode("utf-8", "surrogateescape"))

    def _shutdown(self, process: subprocess.Popen) -> None:
        # Keep the leader unreaped until the last signal. Its PID cannot be
        # reused while we address children that outlive it in the same group.
        try:
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
                os.killpg(process.pid, sig)
                if sig != signal.SIGKILL:
                    time.sleep(self._grace)
        except ProcessLookupError:
            pass
        finally:
            process.wait()
