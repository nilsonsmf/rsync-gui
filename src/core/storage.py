import fcntl
import os
import sqlite3
import tempfile
import time
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from pathlib import Path

import yaml


CONFIG_PATH = Path.home() / ".config" / "rsync-gui" / "config.yaml"
HISTORY_LIMIT = 100
RETENTION = 10_000
DESTINATION_LIMIT = 10
VERSION = 1


@dataclass(frozen=True)
class JobRecord:
    timestamp: str
    source: str
    destination: str
    status: str
    options: str = ""
    bytes_sent: int | None = None
    bytes_received: int | None = None
    elapsed_seconds: int = 0
    exit_code: int | None = None
    profile: str = ""
    origin: str = "legacy"

    @classmethod
    def from_dict(cls, item):
        if not isinstance(item, dict):
            return None
        values = {f.name: item[f.name] for f in fields(cls) if f.name in item}
        try:
            job = cls(**values)
        except TypeError:
            return None
        if not all(isinstance(v, str) and v for v in
                   (job.timestamp, job.source, job.destination, job.status)):
            return None
        if job.origin not in ("gui", "cli", "scheduled", "legacy"):
            return None
        if not isinstance(job.options, str) or not isinstance(job.profile, str):
            return None
        if type(job.elapsed_seconds) is not int or not 0 <= job.elapsed_seconds < 2**63:
            return None
        for n in (job.bytes_sent, job.bytes_received):
            if n is not None and (type(n) is not int or not 0 <= n < 2**64):
                return None
        if job.exit_code is not None and (type(job.exit_code) is not int or
                                          not -255 <= job.exit_code <= 255):
            return None
        return job


class AtomicFile:
    def __init__(self, path):
        self._path = Path(path)

    @contextmanager
    def _locked(self):
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = self._path.with_name(self._path.name + ".lock")
        with lock.open("a") as stream:
            deadline = time.monotonic() + 0.5
            while True:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise OSError("Profiles busy in another instance") from None
                    time.sleep(0.01)
            yield

    def _write(self, contents: bytes):
        prefix = self._path.name + ".tmp-"
        stream = tempfile.NamedTemporaryFile(dir=self._path.parent, prefix=prefix, delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(contents)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self._path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        directory = os.open(self._path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


class Storage(AtomicFile):
    def __init__(self, path=CONFIG_PATH):
        super().__init__(path)
        self.warning = ""
        self._migration_warning = ""
        self.read_failed = False

    def _read(self):
        try:
            raw = self._path.read_bytes()
        except FileNotFoundError:
            return [], [], None
        try:
            data = yaml.safe_load(raw.decode("utf-8"))
        except (yaml.YAMLError, ValueError, RecursionError, OverflowError):
            data = None
        if not isinstance(data, dict):
            return [], [], raw
        version = data.get("version", VERSION)
        if type(version) is not int or version != VERSION:
            raise OSError("Unsupported configuration version. Original file preserved.")

        rows = data.get("job_history", [])
        recent = data.get("recent_destinations", [])
        invalid = bool(data.keys() - {"version", "job_history", "recent_destinations"})
        jobs, destinations = [], []
        if isinstance(rows, list):
            for row in rows:
                record = JobRecord.from_dict(row)
                if record is None:
                    invalid = True
                    continue
                if ("version" not in data and record.status == "Completed"
                        and record.options.startswith("-avh --progress --dry-run ")):
                    record = replace(record, status="Simulated")
                jobs.append(replace(record, origin="legacy"))
                if row.keys() - {f.name for f in fields(JobRecord)}:
                    invalid = True
        else:
            invalid = True
        if isinstance(recent, list):
            for dest in recent:
                if not isinstance(dest, str) or not dest.strip():
                    invalid = True
                elif dest not in destinations:
                    destinations.append(dest)
        else:
            invalid = True
        return jobs[:RETENTION], destinations[:DESTINATION_LIMIT], raw if invalid else None

    @property
    def directory(self):
        return self._path.parent

    @property
    def database(self):
        return self._path.with_name("history.sqlite3")

    @contextmanager
    def _connection(self, write=False):
        self.warning = self._migration_warning
        self.read_failed = False
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.database.exists():
            self.database.touch(mode=0o600, exist_ok=True)
        try:
            with closing(sqlite3.connect(self.database, timeout=0.5)) as db, db:
                db.row_factory = sqlite3.Row
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if write or version == 0:
                    db.execute("BEGIN IMMEDIATE")
                    version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    self._import_yaml(db)
                elif version != 1:
                    raise OSError("Unsupported history database version. Original preserved.")
                yield db
        except (sqlite3.Error, UnicodeError, KeyError, TypeError) as exc:
            raise OSError(f"History database: {exc}") from exc

    def _import_yaml(self, db):
        if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
            raise OSError("Unrecognized history database. Original preserved.")
        jobs, recent, damaged = self._read()
        if damaged is not None:
            self.warning = self._migration_warning = "Invalid legacy data skipped. Original config.yaml preserved."
        # SQLite integers are signed. Store unsigned 64-bit counters as decimal text.
        db.execute("""CREATE TABLE jobs (
            id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, source TEXT NOT NULL,
            destination TEXT NOT NULL, status TEXT NOT NULL, options TEXT NOT NULL,
            bytes_sent TEXT, bytes_received TEXT, elapsed_seconds INTEGER NOT NULL,
            exit_code INTEGER, profile TEXT NOT NULL, origin TEXT NOT NULL,
            preview INTEGER NOT NULL)""")
        db.execute("CREATE INDEX profile_jobs ON jobs(profile, id DESC)")
        db.execute("CREATE TABLE recent (id INTEGER PRIMARY KEY, destination TEXT UNIQUE NOT NULL)")
        for job in reversed(jobs):
            self._insert(db, job)
        db.executemany("INSERT INTO recent(destination) VALUES (?)", [(d,) for d in reversed(recent)])
        db.execute("PRAGMA user_version=1")

    @staticmethod
    def _insert(db, job):
        preview = job.status == "Simulated" or "dry_run" in job.options.split()
        values = asdict(job)
        for key in ("bytes_sent", "bytes_received"):
            if values[key] is not None:
                values[key] = str(values[key])
        values["preview"] = preview
        db.execute("""INSERT INTO jobs
            (timestamp, source, destination, status, options, bytes_sent, bytes_received,
             elapsed_seconds, exit_code, profile, origin, preview)
            VALUES (:timestamp, :source, :destination, :status, :options, :bytes_sent,
                    :bytes_received, :elapsed_seconds, :exit_code, :profile, :origin, :preview)""",
                   values)

    @staticmethod
    def _decode(row):
        values = dict(row)
        for key in ("bytes_sent", "bytes_received"):
            if values[key] is not None:
                values[key] = int(values[key])
        job = JobRecord.from_dict(values)
        if job is None:
            raise ValueError("Invalid history record")
        return job

    def get_recent_destinations(self) -> list[str]:
        try:
            with self._connection() as db:
                return [r[0] for r in db.execute("SELECT destination FROM recent ORDER BY id DESC")]
        except OSError as exc:
            self.read_failed = True
            self.warning = f"Could not read history: {exc}"
            return []

    def get_job_history(self, *, profile=None, origin=None, issues=False,
                        limit=HISTORY_LIMIT, offset=0) -> list[JobRecord]:
        clauses, params = [], []
        for key, value in (("profile", profile), ("origin", origin)):
            if value is not None:
                clauses.append(key + " = ?")
                params.append(value)
        if issues:
            clauses.append("status IN ('Failed','Partial','Cancelled','Blocked')")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        try:
            with self._connection() as db:
                rows = db.execute("SELECT * FROM jobs" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
                                  (*params, limit, offset))
                return [self._decode(row) for row in rows]
        except (OSError, TypeError, ValueError, KeyError) as exc:
            self.read_failed = True
            self.warning = f"Could not read history: {exc}"
            return []

    def last_scheduled(self):
        with self._connection() as db:
            rows = db.execute("""SELECT * FROM jobs WHERE id IN (
                SELECT MAX(id) FROM jobs WHERE origin='scheduled' AND preview=0
                GROUP BY profile)""")
            return {row["profile"]: self._decode(row) for row in rows}

    def recent_outcomes(self):
        with self._connection() as db:
            return dict(db.execute("""SELECT status, count(*) FROM (
                SELECT status FROM jobs WHERE preview=0 ORDER BY id DESC LIMIT 100
            ) GROUP BY status"""))

    def latest(self, names):
        """Keep the last real attempt and success visible even after previews."""
        with self._connection() as db:
            if not db.in_transaction:
                db.execute("BEGIN")
            def find(name, condition):
                query = "SELECT * FROM jobs WHERE profile = ?" + condition + " ORDER BY id DESC LIMIT 1"
                row = db.execute(query, (name,)).fetchone()
                return self._decode(row) if row else None

            return {name: (find(name, ""), find(name, " AND preview=0"),
                           find(name, " AND preview=0 AND status='Completed'"))
                    for name in names}

    def add_job(self, record: JobRecord) -> None:
        with self._connection(write=True) as db:
            self._insert(db, record)
            db.execute("DELETE FROM jobs WHERE id <= (SELECT id FROM jobs ORDER BY id DESC LIMIT 1 OFFSET ?)",
                       (RETENTION,))
            if record.status == "Completed":
                db.execute("INSERT OR REPLACE INTO recent(destination) VALUES (?)", (record.destination,))
                db.execute("DELETE FROM recent WHERE id NOT IN (SELECT id FROM recent ORDER BY id DESC LIMIT ?)",
                           (DESTINATION_LIMIT,))

    @staticmethod
    def make_record(**values) -> JobRecord:
        return JobRecord(timestamp=datetime.now().isoformat(timespec="seconds"), **values)
