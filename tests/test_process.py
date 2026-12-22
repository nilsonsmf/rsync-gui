import os
import signal
import sys
import time
import unittest
from pathlib import Path
from threading import Timer
from unittest.mock import patch

from src.core.job import JobState, exit_message, outcome
from src.core.process import Cancelled, ProcessRunner


def python(code):
    return [sys.executable, "-u", "-c", code]


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.runner = ProcessRunner(grace=0.05)

    def test_cancel_before_launch(self):
        self.runner.cancel()
        with patch("subprocess.Popen") as launch, self.assertRaises(Cancelled):
            self.runner.run(["rsync"], print)
        launch.assert_not_called()

    def test_output(self):
        lines = []
        code = r"import os; os.write(1, b'10%\r20%\r\nabc\xff\nlast'); exit(23)"
        self.assertEqual(self.runner.run(python(code), lines.append), 23)
        self.assertEqual(lines, ["10%", "20%", "abc\udcff", "last"])

    def test_launch_error(self):
        with self.assertRaises(FileNotFoundError):
            self.runner.run(["/nonexistent/rsync-gui-test"], print)

    def test_cancel_silent_child(self):
        for close in ("", "os.close(1); os.close(2); "):
            with self.subTest(close=close):
                runner = ProcessRunner(grace=0.05)
                timer = Timer(0.2, runner.cancel)
                timer.start()
                start = time.monotonic()
                try:
                    with self.assertRaises(Cancelled):
                        runner.run(python(f"import os,time; {close}time.sleep(5)"), print)
                finally:
                    timer.cancel()
                self.assertLess(time.monotonic() - start, 3)

    def test_escalation_and_descendant(self):
        # The parent exits on SIGINT. The child must still receive SIGKILL.
        code = """
import os, signal, time
if os.fork() == 0:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    print(os.getpid())
else:
    signal.signal(signal.SIGINT, lambda *_: os._exit(0))
time.sleep(5)
"""
        children = []

        def ready(line):
            children.append(int(line))
            self.runner.cancel()
            self.runner.cancel()

        with patch("os.killpg", wraps=os.killpg) as send:
            with self.assertRaises(Cancelled):
                self.runner.run(python(code), ready)
        self.assertEqual([call.args[1] for call in send.call_args_list],
                         [signal.SIGINT, signal.SIGTERM, signal.SIGKILL])
        self.assertEqual(len(children), 1)
        if sys.platform.startswith("linux"):
            status = Path(f"/proc/{children[0]}/stat")
            for _ in range(100):
                try:
                    if status.read_text().split()[2] == "Z":
                        return
                except (FileNotFoundError, ProcessLookupError):
                    return
                time.sleep(0.01)
            self.fail("Descendant still running")

    def test_consumer_failure_reaps_process(self):
        pids = []

        def consume(line):
            pids.append(int(line))
            raise ValueError("invalid preview")

        with self.assertRaisesRegex(ValueError, "invalid preview"):
            self.runner.run(python("import os,time; print(os.getpid()); time.sleep(5)"), consume)
        with self.assertRaises(ChildProcessError):
            os.waitpid(pids[0], os.WNOHANG)

    def test_outcomes(self):
        for code in (23, 24, 25):
            self.assertEqual(outcome(code, False), JobState.PARTIAL)
            self.assertEqual(outcome(code, True), JobState.FAILED)
        self.assertEqual(outcome(0, False), JobState.COMPLETED)
        self.assertEqual(outcome(0, True), JobState.SIMULATED)
        self.assertEqual(outcome(-15, False), JobState.FAILED)
        self.assertIn("signal 15", exit_message(-15))
        self.assertIn("timed out", exit_message(30))
