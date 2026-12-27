import fcntl
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from install import APP, Installer, atomic_file
from src import __version__


class InstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="rsync gui ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.installer = Installer(self.home / "data", self.home / "local", False)
        self.version = "first"

    def fake_build(self, release):
        launcher = release / APP
        launcher.write_text(f"#!/bin/sh\necho {self.version}\n")
        launcher.chmod(0o755)
        return launcher

    def install_first(self):
        with patch.object(self.installer, "build", self.fake_build):
            self.installer.run()
        return self.installer.current()

    def test_update_and_rollback(self):
        first = self.install_first()
        self.version = "second"
        second = self.install_first()
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_file())
        self.assertIn(f'Exec="{self.installer.launcher}"', self.installer.desktop.read_text())
        self.installer.run(rollback=True)
        self.assertEqual(self.installer.current(), first)
        self.assertTrue(second.exists())
        with self.assertRaisesRegex(OSError, "No previous"):
            self.installer.run(rollback=True)
        self.assertEqual(self.installer.current(), first)

    def test_build_failure(self):
        first = self.install_first()
        with patch.object(self.installer, "build", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.installer.run()
        self.assertEqual(self.installer.current(), first)
        self.assertEqual(list(self.installer.releases.iterdir()), [first.parent])

    def test_failed_check_does_not_activate(self):
        first = self.install_first()
        with patch.object(self.installer, "build", self.fake_build), \
                patch("install.check", side_effect=subprocess.CalledProcessError(1, "check")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.installer.run()
        self.assertEqual(self.installer.current(), first)
        self.assertEqual(list(self.installer.releases.iterdir()), [first.parent])

    def test_launcher_failure_restores_desktop_files(self):
        first = self.install_first()
        self.installer.desktop.write_text("old desktop")
        self.installer.icon.write_text("old icon")
        with patch.object(self.installer, "activate", side_effect=OSError("read-only")):
            with self.assertRaises(OSError):
                self.install_first()
        self.assertEqual(self.installer.current(), first)
        self.assertEqual(self.installer.desktop.read_text(), "old desktop")
        self.assertEqual(self.installer.icon.read_text(), "old icon")

    def test_refuse_unrelated_launcher(self):
        atomic_file(self.installer.launcher, b"unrelated")
        with self.assertRaisesRegex(OSError, "unrelated"):
            self.installer.run()
        self.assertEqual(self.installer.launcher.read_bytes(), b"unrelated")

    def test_refuse_external_rollback_target(self):
        first = self.install_first()
        (first.parent / "previous").symlink_to("/bin/true")
        with self.assertRaisesRegex(OSError, "Invalid rollback"):
            self.installer.run(rollback=True)
        self.assertEqual(self.installer.current(), first)

    def test_first_install_preserves_existing_desktop_entry(self):
        atomic_file(self.installer.desktop, b"unrelated")
        with self.assertRaisesRegex(OSError, "Refusing"):
            self.install_first()
        self.assertEqual(self.installer.desktop.read_bytes(), b"unrelated")
        self.assertFalse(self.installer.launcher.exists())
        self.assertFalse(self.installer.icon.exists())

    def test_rollback_requires_working_release(self):
        self.install_first()
        second = self.install_first()
        with patch("install.check", side_effect=OSError("broken release")):
            with self.assertRaisesRegex(OSError, "broken release"):
                self.installer.run(rollback=True)
        self.assertEqual(self.installer.current(), second)

    def test_lock(self):
        self.installer.root.mkdir()
        with (self.installer.root / ".install.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(OSError, "in progress"):
                self.installer.run()

    def test_system_upgrade_from_legacy(self):
        installer = Installer(self.home / "opt", self.home / "usr", True)
        legacy = installer.root / APP
        atomic_file(legacy, b"#!/bin/sh\nexit 0\n")
        legacy.chmod(0o755)
        installer.activate(legacy)
        with patch("install.check") as smoke:
            installer.run()
            smoke.assert_called_once()
        self.assertTrue(legacy.exists())
        output = subprocess.check_output([installer.launcher, "--version"], cwd="/", text=True)
        self.assertEqual(output.strip(), f"Rsync GUI {__version__}")
        with self.assertRaises(FileNotFoundError):
            installer.run(rollback=True)
        self.assertNotEqual(installer.current(), legacy)
        with patch("install.subprocess.run") as legacy_check:
            installer.run(rollback=True)
            legacy_check.assert_called_once()
        self.assertEqual(installer.current(), legacy)
