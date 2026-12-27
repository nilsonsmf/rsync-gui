"""Optional desktop integration. Never change a job result on delivery failure."""
import os
import subprocess


def notify(record):
    if record.status == "Simulated" or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    try:
        subprocess.run(["notify-send", "--app-name=Rsync GUI", "--", "Rsync GUI",
                        f"{record.profile or 'Sync'} · {record.status}"],
                       timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pass
