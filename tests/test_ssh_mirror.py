"""SSH mirror tests. The integration fixture only listens on loopback."""
import os
import shutil
import socket
import subprocess
import time
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.core.config import RsyncConfig
from src.core.engine import SyncEngine
from src.core.job import JobState
from src.core.preview import prepare
from src.core.process import ProcessRunner


class SSHMirrorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "source"
        self.src.mkdir()
        (self.src / "new").write_text("content")
        self.dst = self.root / "target"
        self.dst.mkdir()
        (self.dst / "old").touch()
        self.cfg = RsyncConfig(str(self.src), f"mirror-test:{self.dst}/", delete=True)

    def probe(self, cmd, consume):
        self.assertIn("-oBatchMode=yes", cmd)
        self.assertIn("-oStrictHostKeyChecking=yes", cmd)
        self.assertEqual(cmd[-2], "mirror-test")
        return ProcessRunner().run(["sh", "-c", cmd[-1]], consume)

    def test_require_existing_physical_directory(self):
        link = self.root / "link"
        link.symlink_to(self.dst)
        for path, reason in ((link, "symbolic link.*" + str(self.dst)),
                             (self.root / "missing", "Directory missing"),
                             (self.src / "new", "not a directory")):
            cfg = replace(self.cfg, destination="mirror-test:" + str(path), dry_run=True)
            with self.assertRaisesRegex(ValueError, reason):
                prepare(cfg, None, None, self.probe)

    def test_linked_parent_reports_physical_destination(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root)
        cfg = replace(self.cfg, destination=f"mirror-test:{alias}/target/", dry_run=True)
        with self.assertRaisesRegex(ValueError, "symbolic link") as error:
            prepare(cfg, None, None, self.probe)
        self.assertIn(f"Physical path: {str(self.dst)!r}", str(error.exception))

    def test_diagnostics_for_remote_tools(self):
        cfg = replace(self.cfg, dry_run=True)
        (self.root / "sh").symlink_to("/bin/sh")
        with patch.dict(os.environ, PATH=str(self.root)):
            def probe(cmd, consume):
                return ProcessRunner().run(["/bin/sh", "-c", cmd[-1]], consume)

            with self.assertRaisesRegex(ValueError, "rsync was not found"):
                prepare(cfg, None, None, probe)
            (self.root / "rsync").symlink_to("/bin/true")
            with self.assertRaisesRegex(ValueError, "stat was not found"):
                prepare(cfg, None, None, probe)
            (self.root / "stat").symlink_to("/bin/false")
            with self.assertRaisesRegex(ValueError, "GNU stat compatibility"):
                prepare(cfg, None, None, probe)

    def test_remote_read_only_destination(self):
        if os.geteuid() == 0:
            self.skipTest("Root bypasses directory mode bits")
        self.dst.chmod(0o555)
        try:
            with self.assertRaisesRegex(ValueError, "cannot write"):
                prepare(self.cfg, None, None, self.probe)
        finally:
            self.dst.chmod(0o755)

    def test_reject_unsafe_paths(self):
        for path in ("/", "//", "/..", "/dir/../../etc", "/a;id", "/a b", "/a$HOME", "/a'"):
            with self.assertRaises(ValueError):
                replace(self.cfg, destination="mirror-test:" + path).validated()
        (self.src / "new").unlink()
        with self.assertRaisesRegex(ValueError, "empty source"):
            self.cfg.validated()

    def test_failed_connection_or_invalid_stat(self):
        for code, lines in ((255, []), (0, ["bad"]), (0, ["1:2", "3:4"])):
            def run(cmd, consume):
                for line in lines:
                    consume(line)
                return code

            with self.assertRaises(ValueError):
                prepare(self.cfg, self.fail, None, run)

    def test_changed_directory_or_deletion(self):
        def probe(cmd, consume):
            consume(identity)
            return 0

        def execute(args, consume):
            self.assertIn("--dry-run", args)
            self.assertEqual(args[-1], "mirror-test:.")
            consume("*deleting  |" + item)
            return 0

        identity, item = "1:100", "old"
        approved = prepare(self.cfg, execute, None, probe)
        self.assertEqual(approved.deletions, ("old",))
        self.assertIn("--max-delete=1", prepare(self.cfg, execute, approved, probe))
        for identity, item in (("1:101", "old"), ("1:100", "different")):
            with self.assertRaisesRegex(ValueError, "Preview changed"):
                prepare(self.cfg, execute, approved, probe)

    def test_receiver_rechecks_identity(self):
        stub = self.root / "rsync"
        stub.write_text('#!/bin/sh\npwd -P\n')
        stub.chmod(0o700)
        with patch.dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}"):
            args = prepare(replace(self.cfg, dry_run=True), None, None, self.probe)
            command = next(a.split("=", 1)[1] for a in args if a.startswith("--rsync-path="))
            result = subprocess.check_output(["sh", "-c", command], text=True)
            self.assertEqual(result.strip(), str(self.dst))
            self.dst.rename(self.root / "previous")
            self.dst.mkdir()
            self.assertNotEqual(subprocess.run(["sh", "-c", command]).returncode, 0)

    def start_server(self):
        for key in ("server", "client"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f",
                            self.root / key], check=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        # OpenSSH checks every parent of AuthorizedKeysFile, including /tmp.
        private = TemporaryDirectory(dir=Path.home())
        self.addCleanup(private.cleanup)
        authorized = Path(private.name) / "authorized_keys"
        shutil.copyfile(self.root / "client.pub", authorized)
        authorized.chmod(0o600)
        config = self.root / "sshd_config"
        config.write_text(f"""ListenAddress 127.0.0.1
Port {port}
HostKey {self.root}/server
PidFile {self.root}/pid
AuthorizedKeysFile "{authorized}"
AuthenticationMethods publickey
PasswordAuthentication no
KbdInteractiveAuthentication no
DisableForwarding yes
""")
        daemon = subprocess.Popen(["/usr/sbin/sshd", "-D", "-e", "-f", str(config)])
        def stop():
            daemon.terminate()
            daemon.wait(timeout=5)
        self.addCleanup(stop)
        hostkey = (self.root / "server.pub").read_text()
        (self.root / "known").write_text(f"[127.0.0.1]:{port} {hostkey}")
        (self.root / "client_config").write_text(f"""Host mirror-test
    HostName 127.0.0.1
    Port {port}
    IdentitiesOnly yes
    IdentityFile {self.root}/client
    UserKnownHostsFile {self.root}/known
""")
        shim = self.root / "ssh"
        shim.write_text(f'#!/bin/sh\nexec /usr/bin/ssh -F {self.root}/client_config "$@"\n')
        shim.chmod(0o700)
        env = patch.dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}")
        env.start()
        self.addCleanup(env.stop)
        for _ in range(50):
            if daemon.poll() is not None:
                self.fail("Temporary loopback sshd stopped")
            if (self.root / "pid").exists():
                return
            time.sleep(0.05)
        self.fail("Temporary loopback sshd did not start")

    @unittest.skipUnless(Path("/usr/sbin/sshd").exists(), "sshd unavailable")
    def test_ssh_archive_restore(self):
        from src.core.protection import enroll, operation, restore, verify
        self.start_server()
        cfg = enroll(self.cfg, 15)
        verify(cfg)
        data = Path(operation(cfg, "begin"))
        (data / "old version").write_bytes(b"archive\x00data")
        key, = operation(cfg, "list")
        self.assertEqual(operation(cfg, "summary"), [[key, 1, 12]])
        self.assertEqual(operation(cfg, "files", key=key), ["old version"])
        restore(cfg, key, "old version", self.root / "restored")
        self.assertEqual((self.root / "restored").read_bytes(), b"archive\x00data")

    @unittest.skipUnless(Path("/usr/sbin/sshd").exists(), "sshd unavailable")
    def test_loopback_ssh(self):
        self.start_server()
        result = subprocess.check_output(["ssh", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
                                          "--", "mirror-test", "pwd"], timeout=10)
        self.assertTrue(result.strip())

    @unittest.skipUnless(Path("/usr/sbin/sshd").exists() and shutil.which("rsync"), "sshd/rsync unavailable")
    def test_authorized_ssh_timer(self):
        from src.core.mirror_policy import MirrorPolicy
        from src.core.protection import enroll, operation, restore
        self.start_server()
        self.cfg = enroll(self.cfg, 30)
        (self.dst / "old").write_text("old bytes")
        policy = MirrorPolicy.capture(self.cfg, ProcessRunner().run)
        engine = SyncEngine(self.cfg)
        engine.run(lambda: policy)
        self.assertEqual(engine.state, JobState.COMPLETED, engine.error)
        self.assertFalse((self.dst / "old").exists())
        self.assertTrue((self.dst / "new").exists())
        key, = operation(self.cfg, "list")
        restore(self.cfg, key, "old", self.root / "recovered")
        self.assertEqual((self.root / "recovered").read_text(), "old bytes")

    @unittest.skipUnless(Path("/usr/sbin/sshd").exists() and shutil.which("rsync"), "sshd/rsync unavailable")
    def test_real_ssh_mirror(self):
        from src.core.protection import enroll, operation, restore
        self.start_server()
        self.cfg = enroll(self.cfg, 30)
        (self.dst / "new").write_text("previous bytes")
        outside = self.root / "outside"
        outside.touch()
        dry = SyncEngine(replace(self.cfg, dry_run=True))
        dry.run()
        self.assertEqual(dry.state, JobState.SIMULATED, dry.error)
        preview = SyncEngine(self.cfg)
        preview.run()
        self.assertEqual(preview.state, JobState.AWAITING_CONFIRMATION, preview.error)
        self.assertEqual(preview.result.deletions, ("old",))
        self.assertTrue((self.dst / "old").exists())
        self.assertEqual(operation(self.cfg, "list"), [])
        transfer = SyncEngine(self.cfg, preview.result)
        transfer.run()
        self.assertEqual(transfer.state, JobState.COMPLETED, transfer.error)
        self.assertEqual((self.dst / "new").read_text(), "content")
        self.assertFalse((self.dst / "old").exists())
        self.assertTrue(outside.exists())
        key, = operation(self.cfg, "list")
        restore(self.cfg, key, "new", self.root / "recovered")
        self.assertEqual((self.root / "recovered").read_text(), "previous bytes")
