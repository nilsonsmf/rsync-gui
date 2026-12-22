import re
from dataclasses import dataclass
from threading import Lock
from collections import deque


@dataclass(frozen=True)
class Progress:
    transferred: int
    percent: int
    rate: str
    remaining: str | None


class RsyncProgressParser:
    # LC_ALL=C and --no-human-readable keep the byte count integral.
    _pattern = re.compile(
        r"\s*(?P<size>[0-9]{1,20}|[0-9]{1,3}(?:,[0-9]{3}){1,6})B?\s+"
        r"(?P<percent>[0-9]{1,3})%\s+"
        r"(?P<rate>[0-9]+(?:\.[0-9]+)?\s*(?:[kKMGTPE]i?B|B|bytes)/s(?:ec)?)\s+"
        r"(?P<time>[0-9]+:[0-5][0-9]:[0-5][0-9]|\?+:\?+:\?+)"
        r"(?:\s+\(xfr#[0-9,]+,\s*(?:to|ir)-chk=[0-9,]+/[0-9,]+\))?\s*"
    )

    @classmethod
    def parse(cls, line: str) -> Progress | None:
        match = cls._pattern.fullmatch(line)
        if not match or int(match["percent"]) > 100:
            return None
        percent = int(match["percent"])
        eta = match["time"]
        # In an xfr summary the time is elapsed, not remaining.
        if "(xfr#" in line or "?" in eta or percent == 100:
            eta = None
        return Progress(int(match["size"].replace(",", "")), percent, match["rate"], eta)


class OutputBuffer:
    """Keep only the latest progress and a bounded batch of pending log lines."""

    def __init__(self, limit=5000):
        self._lock = Lock()
        self._lines = deque(maxlen=limit)
        self._progress = None

    def append(self, line: str):
        with self._lock:
            self._lines.append(line.encode(errors="backslashreplace").decode())

    def update(self, progress: Progress):
        with self._lock:
            self._progress = progress

    def drain(self):
        with self._lock:
            progress, lines = self._progress, self._lines
            self._progress = None
            self._lines = deque(maxlen=lines.maxlen)
        return progress, "\n".join(lines)
