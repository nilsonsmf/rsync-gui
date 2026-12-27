import sqlite3
import stat
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

from src.core.storage import HISTORY_LIMIT, JobRecord, Storage


def job(dest="/backup", status="Completed"):
    return JobRecord("2026-12-22 12:00:00", "/origem/ação", dest, status)


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "config.yaml"
        self.storage = Storage(self.path)

    def test_legacy_migration(self):
        legacy = asdict(job())
        del legacy["exit_code"]
        self.path.write_text(yaml.safe_dump({"job_history": [legacy]}))
        self.assertEqual(self.storage.get_job_history(), [job()])
        self.storage.add_job(job("/new"))
        self.assertEqual(yaml.safe_load(self.path.read_text()), {"job_history": [legacy]})
        self.assertEqual(Storage(self.path).get_job_history(), [job("/new"), job()])
        self.assertEqual(stat.S_IMODE(self.storage.database.stat().st_mode), 0o600)
        self.assertFalse(self.storage.warning)

    def test_legacy_simulation(self):
        rows = [dict(asdict(job()), options="-avh --progress --dry-run /a/ /b"),
                dict(asdict(job()), options="-avh --progress /a/ /b --dry-run file")]
        self.path.write_text(yaml.safe_dump({"job_history": rows}))
        self.assertEqual([j.status for j in self.storage.get_job_history()],
                         ["Simulated", "Completed"])

    def test_corrupt_file_is_preserved(self):
        for raw in (b"job_history: [", b"\xff", b"null", b"job_history: null", b"[]"):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.assertEqual(self.storage.get_job_history(), [])
                self.assertTrue(self.storage.warning)
                self.assertEqual(self.path.read_bytes(), raw)
                self.storage.add_job(job())
                self.assertEqual(self.path.read_bytes(), raw)
                self.assertEqual(self.storage.get_job_history(), [job()])
                self.storage.database.unlink()

    def test_keep_valid_entries(self):
        valid = asdict(job())
        invalid = [None, "bad", {}, dict(valid, elapsed_seconds=-1),
                   dict(valid, bytes_sent=True), dict(valid, destination=[])]
        self.path.write_text(yaml.safe_dump({
            "job_history": invalid + [dict(valid, extra="ignore")],
            "recent_destinations": [None, "/one", [], "/one", "/two"],
        }))
        self.assertEqual(self.storage.get_job_history(), [job()])
        self.assertEqual(self.storage.get_recent_destinations(), ["/one", "/two"])
        self.storage.add_job(job("/three"))
        self.assertEqual(self.storage.get_job_history(), [job("/three"), job()])

    def test_future_version(self):
        raw = b"version: 2\n"
        self.path.write_bytes(raw)
        self.assertEqual(self.storage.get_job_history(), [])
        with self.assertRaises(OSError):
            self.storage.add_job(job())
        self.assertEqual(self.path.read_bytes(), raw)

    def test_failed_import_retries_once(self):
        original = yaml.safe_dump({"job_history": [asdict(job())]}).encode()
        self.path.write_bytes(original)
        with patch.object(Storage, "_insert", side_effect=sqlite3.OperationalError("disk full")):
            with self.assertRaises(OSError):
                self.storage.add_job(job("/new"))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.storage.get_job_history(), [job()])
        self.assertEqual(Storage(self.path).get_job_history(), [job()])

    def test_atomic_rollback(self):
        self.storage.add_job(job())
        with sqlite3.connect(self.storage.database) as db:
            db.execute("""CREATE TRIGGER reject_recent BEFORE INSERT ON recent
                          BEGIN SELECT RAISE(ABORT, 'disk full'); END""")
        db.close()
        with self.assertRaises(OSError):
            self.storage.add_job(job("/new"))
        self.assertEqual(self.storage.get_job_history(), [job()])
        self.assertEqual(self.storage.get_recent_destinations(), ["/backup"])

    def test_unsupported_or_damaged_db(self):
        for raw in (b"corrupt", b"future"):
            if raw == b"future":
                with sqlite3.connect(self.storage.database) as db:
                    db.execute("PRAGMA user_version=2")
                db.close()
                raw = self.storage.database.read_bytes()
            else:
                self.storage.database.write_bytes(raw)
            self.assertEqual(self.storage.get_job_history(), [])
            self.assertTrue(self.storage.warning)
            with self.assertRaises(OSError):
                self.storage.add_job(job())
            self.assertEqual(self.storage.database.read_bytes(), raw)
            self.storage.database.unlink()

    def test_filter_before_limit_and_retention(self):
        first = replace(job(status="Failed"), origin="scheduled", profile="work",
                        bytes_sent=2**64-1)
        self.storage.add_job(first)
        for i in range(HISTORY_LIMIT):
            self.storage.add_job(job(f"/{i}"))
        self.assertEqual(self.storage.get_job_history(origin="scheduled", issues=True), [first])
        self.assertEqual(self.storage.get_job_history(profile="work"), [first])
        self.assertEqual(self.storage.get_job_history(offset=HISTORY_LIMIT), [first])
        with patch("src.core.storage.RETENTION", 2):
            self.storage.add_job(job("/last"))
        self.assertEqual(self.storage.get_job_history(), [job("/last"), job(f"/{HISTORY_LIMIT-1}")])

    def test_yaml_profiles_still_atomic(self):
        from src.core.storage import AtomicFile
        self.path.write_bytes(b"old")
        for operation in ("fsync", "replace"):
            with patch("os." + operation, side_effect=OSError("disk full")), self.assertRaises(OSError):
                AtomicFile(self.path)._write(b"new")
            self.assertEqual(self.path.read_bytes(), b"old")
            self.assertFalse(list(self.path.parent.glob("*.tmp-*")))

    def test_concurrent_updates(self):
        self.path.write_text(yaml.safe_dump({"job_history": [asdict(job())]}))

        def save(i):
            Storage(self.path).add_job(job(f"/{i}"))

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(save, range(8)))
        self.assertCountEqual(self.storage.get_job_history(), [job()] + [job(f"/{i}") for i in range(8)])

    def test_history_limits_and_recent_order(self):
        records = [asdict(job(f"/{i}")) for i in range(HISTORY_LIMIT)]
        self.path.write_text(yaml.safe_dump({"job_history": records,
                                             "recent_destinations": [f"/{i}" for i in range(10)]}))
        self.storage.add_job(job("/3"))
        self.storage.add_job(job("/new"))
        self.storage.add_job(job("/failed", "Failed"))
        rows = self.storage.get_job_history()
        self.assertEqual(len(rows), HISTORY_LIMIT)
        self.assertEqual(rows[0].status, "Failed")
        self.assertEqual(self.storage.get_recent_destinations(),
                         ["/new", "/3", "/0", "/1", "/2", "/4", "/5", "/6", "/7", "/8"])

    def test_unavailable_directory(self):
        self.path.touch()
        storage = Storage(self.path / "file")
        self.assertEqual(storage.get_job_history(), [])
        self.assertIn("Could not read", storage.warning)
        with self.assertRaises(OSError):
            storage.add_job(job())
