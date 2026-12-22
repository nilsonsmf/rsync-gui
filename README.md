# Rsync GUI

**English** · [Português (Brasil)](README.pt-BR.md)

A Python and PyQt6 desktop app for running **rsync** on Linux. Copy the contents of a local folder to another folder or an SSH destination, preview changes, and review past jobs.

![Rsync GUI showing a dry run with example paths](docs/sincronizacao.png)

## Getting started

1. Choose **Source** and **Destination**. Use **Browse** for local folders or enter an SSH destination such as `user@host:/backup`.
2. Choose **Copy and update** to keep extra files at the destination. Choose **Mirror** to remove them. Both modes can overwrite files.
3. Select **Dry run** to preview changes without copying or deleting files.
4. Select **Sync now** to copy, or **Review mirror** to inspect the proposed deletions before confirming.

**Advanced options** lets you compress data, keep partial files, set a bandwidth limit in KiB/s, and enter filters. The number on the button shows how many options are active.

In **History**, search by folder, date, or status. Select a job and click **Reuse folders** to load its paths in copy mode with default options. This does not start a transfer.

## Requirements

- Linux, Python 3.10 or later, and rsync 3.1 or later
- Python virtual environment support and pip
- PyQt6 and PyYAML, installed by the scripts below

## Installation

```bash
git clone https://github.com/nilsonsmf/rsync-gui.git rsync-gui
cd rsync-gui
chmod +x install.sh
sudo ./install.sh
```

The installer installs system dependencies, copies the application to `/opt/rsync-gui/`, creates a virtual environment, and adds a launcher in `/usr/local/bin/rsync-gui`, a desktop entry, and an SVG icon.

**When updating**, be aware that the installer removes the previous installation before creating the new virtual environment.

Launch from the applications menu or run `rsync-gui`.

### Run from source

From the repository root, with rsync already installed, run the following commands.

```bash
chmod +x run.sh
./run.sh
```

The script creates `.venv` if needed, installs the Python dependencies, and starts the app.

## Safety and mirroring

The source must be an absolute local path. The app copies the folder's **contents**. Choose an absolute local destination or use `[user@]host:/directory` with SSH authentication already configured. Remote paths accept ASCII letters, digits, periods, slashes, hyphens, and underscores. Local folders must not overlap. Root destinations are blocked.

**Mirror** requires a nonempty source and an existing local destination. Check the mounted volumes and inspect the deletion list in the confirmation dialog. The app runs a dry run, requests confirmation, then repeats the dry run. It blocks the transfer if either preview fails, a directory changes identity, the deletion list changes, or the list exceeds 1,000 entries. The approved count sets the deletion limit.

A preview does not freeze the filesystem. Changes after the last check can affect which files are deleted. The limit does not prevent overwrites. Device and inode checks cannot detect a volume that was already unmounted before the first preview. Keep an independent backup.

Supported extra options include `--checksum`, `--update`, `--ignore-existing`, `--one-file-system`, `--exclude="My Files"`, and `--include=PATTERN`.

## Progress and activity log

During a transfer, the app displays overall progress, bytes processed, speed, elapsed time, and estimated time remaining. The total may change as rsync discovers files. Processed bytes can differ from network traffic.

The progress bar is indeterminate until the first measurement. Only successful copies reach 100%. Dry runs do not count as copies. The app hides stale estimates and avoids treating elapsed time in summary lines as an ETA.

The interface batches updates every 100 ms and retains up to 5,000 recent lines. **Copy log** copies the displayed text. **Clear** clears the view without changing job history.

## History and YAML recovery

The app keeps the **100 most recent attempts**, newest first. Each attempt produces one row, even when mirroring requires two previews. Duration includes validation and confirmation time. **Status** distinguishes completed copies, dry runs, partial transfers, failures, and cancellations. Error codes appear in parentheses. **Traffic** sums bytes sent and received. A dash means the summary was unavailable.

Only successful copies update the 10 recent destinations. History stores paths, time, selected flags, duration, traffic, and outcome. New records omit free-form arguments and process output.

The app atomically replaces `~/.config/rsync-gui/config.yaml` with permissions `0600`. A lock coordinates concurrent instances. The next write migrates legacy files. Old jobs with the prefix `-avh --progress --dry-run` are reclassified as dry runs. Other records retain their original status.

If a file contains invalid data, the app loads valid entries and saves the original bytes in `config.yaml.corrupt-*` before writing. Syntax errors can prevent recovery of the entire history. Unknown versions are never overwritten. If a write fails, check the activity log. The row remains visible for the session and the transfer result is preserved.

## Stopping a job

**Stop** interrupts the current preview or transfer. On Linux the app sends SIGINT to the local process group, waits one second, sends SIGTERM, then waits another second before using SIGKILL. The interface remains responsive. When closing the window, confirm the interruption or select **Keep running**.

**Cancelled** does not undo copies or deletions. The local process group includes the SSH client if it remains in that group. Remote process termination is not confirmed. Blocked disk or network calls can delay shutdown.

Exit codes 23, 24, and 25 indicate partial transfers during real copies. Check the log and fix the cause before retrying.

## Development

Run the tests from the repository root.

```bash
python3 -m unittest discover -s tests -v
```

Integration tests use temporary directories. Tests requiring rsync or PyQt6 are skipped when the corresponding dependency is missing.

| Location | Purpose |
| --- | --- |
| `src/__main__.py`, `src/app.py` | Application entry point and Qt startup |
| `src/core/config.py`, `src/core/preview.py` | Path validation, command arguments, and deletion previews |
| `src/core/process.py`, `src/core/rsync_worker.py`, `src/core/job.py` | Process supervision, asynchronous execution, and outcomes |
| `src/core/progress_parser.py`, `src/core/storage.py` | Progress, buffered output, and YAML persistence |
| `src/ui/`, `src/core/theme.py` | Window, selectors, options, history, icons, progress, and styling |
| `tests/` | Unit, integration, and GUI tests |

The default copy options are `-av --info=progress2 --no-human-readable --out-format="File: %n%L"`. To change fixed arguments, see `DEFAULT_RSYNC_OPTIONS` in `src/core/config.py`.

## Uninstall

The following command removes the system installation and keeps your user configuration.

```bash
sudo rm -rf /opt/rsync-gui /usr/local/bin/rsync-gui /usr/local/share/applications/rsync-gui.desktop /usr/local/share/icons/hicolor/scalable/apps/rsync-gui.svg
```

---

This project was developed with AI assistance.
