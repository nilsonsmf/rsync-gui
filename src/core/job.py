from enum import Enum, auto


class JobState(Enum):
    STARTING = auto()
    PREVIEWING = auto()
    AWAITING_CONFIRMATION = auto()
    RUNNING = auto()
    CANCELLED = auto()
    FAILED = auto()
    BLOCKED = auto()
    PARTIAL = auto()
    SIMULATED = auto()
    COMPLETED = auto()


def outcome(code: int, dry_run: bool) -> JobState:
    if code in (23, 24, 25) and not dry_run:
        return JobState.PARTIAL
    if code:
        return JobState.FAILED
    return JobState.SIMULATED if dry_run else JobState.COMPLETED


def exit_message(code: int) -> str:
    reasons = {
        10: "Socket I/O error",
        11: "File I/O error",
        12: "Protocol error",
        20: "Interrupted by signal",
        23: "Transfer errors",
        24: "Source files vanished",
        25: "Deletion limit reached",
        30: "Transfer timed out",
        35: "Connection timed out",
        255: "Check SSH connection and authentication",
    }
    if code < 0:
        return f"Terminated by signal {-code}"
    return f"{reasons.get(code, 'rsync error')} (exit {code})"
