import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.config import RsyncConfig
from src.core.progress_parser import OutputBuffer, Progress, RsyncProgressParser


class ProgressTests(unittest.TestCase):
    def test_progress(self):
        parse = RsyncProgressParser.parse
        self.assertEqual(parse("  32,768   12%   1.50MB/s   0:02:34  "),
                         Progress(32768, 12, "1.50MB/s", "0:02:34"))
        self.assertEqual(parse("32768 80% 1024 B/s 123:45:02"),
                         Progress(32768, 80, "1024 B/s", "123:45:02"))
        self.assertIsNone(parse("10 2% 0.00kB/s ??:??:??").remaining)

    def test_summary_is_not_eta(self):
        for phase in ("to-chk", "ir-chk"):
            line = f"1,238,099B 54% 150KB/s 0:00:08 (xfr#5, {phase}=169/396)"
            self.assertEqual(RsyncProgressParser.parse(line),
                             Progress(1238099, 54, "150KB/s", None))

    def test_non_progress(self):
        for line in ("", "10 50%", "File: 100 2% 10MB/s 0:01:00",
                     "100 101% 1MB/s 0:00:00", "100 99% 10MB/s 0:60:00",
                     "sent 10 bytes received 30 bytes", "*deleting  |x"):
            self.assertIsNone(RsyncProgressParser.parse(line))

    def test_buffer(self):
        buf = OutputBuffer(2)
        for i in range(10000):
            buf.append(str(i))
            buf.update(Progress(i, 20, "1MB/s", None))
        progress, lines = buf.drain()
        self.assertEqual(progress.transferred, 9999)
        self.assertEqual(lines, "9998\n9999")
        self.assertEqual(buf.drain(), (None, ""))
        buf.append("\udcff")
        self.assertEqual(buf.drain()[1], r"\udcff")

    def test_modes(self):
        self.assertIn("--info=progress2", RsyncConfig().build_args())
        self.assertNotIn("--progress", RsyncConfig().build_args())
        for listing in (True, False):
            args = RsyncConfig(dry_run=True, delete=True).build_args(listing=listing)
            self.assertNotIn("--info=progress2", args)
            if listing:
                self.assertIn("--out-format=%i|%n", args)

    @unittest.skipUnless(shutil.which("rsync"), "rsync unavailable")
    def test_real_aggregate(self):
        with TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "src", Path(tmp) / "dst"
            src.mkdir()
            dst.mkdir()
            for name in ("first", "second"):
                (src / name).write_bytes(b"X" * 262144)
            args = RsyncConfig(str(src), str(dst)).validated().build_args()
            output = subprocess.check_output(["rsync", *args], text=True,
                                             env={**os.environ, "LC_ALL": "C"}, timeout=10)
            samples = [p for line in output.splitlines() if (p := RsyncProgressParser.parse(line))]
            self.assertTrue(samples, output)
            self.assertEqual(samples[-1].transferred, 524288, output)
            self.assertEqual(samples[-1].percent, 100, output)
