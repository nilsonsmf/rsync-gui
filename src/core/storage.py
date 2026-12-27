import fcntl
import os
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from pathlib import Path

import yaml


CONFIG_PATH = Path.home() / ".config" / "rsync-gui" / "config.yaml"
HISTORY_LIMIT = 100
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
                        raise OSError("History busy in another instance") from None
                    time.sleep(0.01)
            yield

    def _write(self, contents: bytes, *, backup=False):
        prefix = self._path.name + (".corrupt-" if backup else ".tmp-")
        stream = tempfile.NamedTemporaryFile(dir=self._path.parent, prefix=prefix, delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(contents)
                stream.flush()
                os.fsync(stream.fileno())
            if not backup:
                os.replace(temp, self._path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        directory = os.open(self._path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        return temp if backup else self._path


class Storage(AtomicFile):
    def __init__(self, path=CONFIG_PATH):
        super().__init__(path)
        self.warning = ""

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
                jobs.append(record)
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
        return jobs[:HISTORY_LIMIT], destinations[:DESTINATION_LIMIT], raw if invalid else None

    def _load(self):
        try:
            jobs, destinations, damaged = self._read()
        except OSError as exc:
            self.warning = f"Could not read history: {exc}"
            return [], []
        if damaged is not None:
            self.warning = "Invalid configuration data ignored. Original will be backed up before saving."
        return jobs, destinations

    @property
    def directory(self):
        return self._path.parent

    def get_recent_destinations(self) -> list[str]:
        return self._load()[1]

    def get_job_history(self) -> list[JobRecord]:
        return self._load()[0]

    def add_job(self, record: JobRecord) -> None:
        self.warning = ""
        with self._locked():
            jobs, recent, damaged = self._read()
            if damaged is not None:
                backup = self._write(damaged, backup=True)
                self.warning = f"Original configuration saved to {backup}"
            if record.status == "Completed":
                recent = [record.destination] + [d for d in recent if d != record.destination]
            data = {
                "version": VERSION,
                "recent_destinations": recent[:DESTINATION_LIMIT],
                "job_history": [asdict(j) for j in [record, *jobs][:HISTORY_LIMIT]],
            }
            self._write(yaml.safe_dump(data, allow_unicode=True, sort_keys=False).encode())

    @staticmethod
    def make_record(**values) -> JobRecord:
        return JobRecord(timestamp=datetime.now().isoformat(timespec="seconds"), **values)
