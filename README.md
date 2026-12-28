# Rsync GUI

**English** · [Português (Brasil)](README.pt-BR.md)

A Python and PyQt6 desktop app for running **rsync** on Linux. Copy the contents of a local folder to another folder or an SSH destination, preview changes, and review past jobs.

![Rsync GUI showing a dry run with example paths](docs/sincronizacao.png)

## Overview and monitoring

![Overview with example profiles and results](docs/overview.png)

**Overview** opens at startup. It refreshes every five seconds while visible. Running counts include profiles locked by previews. Outcome counts cover the latest 100 non-preview jobs, including unnamed jobs. Use **New sync** to open the editor. **Schedules → Run now** starts the saved systemd service once after confirmation, including for a paused timer. Unsaved changes to the timer form do not apply. Desktop notifications use `notify-send` (optional `libnotify-bin` on Ubuntu) when a session bus is available.

## Protection and versions (0.9.3–0.9.6)

![Browsing previous files with a 30-day retention period](docs/versions.png)

1. Save a profile and verify that both volumes are mounted. In **Versions**, choose the profile and click **Check destination** to test access and free space. Use a physical path and an existing writable destination.
2. Choose **Marker only**, or keep previous files for 7, 15, 30 or 90 days. **Apply protection** writes or verifies `.rsync-gui-id` at the destination and records the local source device and inode. A missing marker or changed source blocks the protected profile. Review and save existing schedules again because their profile fingerprint changes.
3. **Load versions** shows the date, regular file count and total file size for each nonempty archive. Sizes include subfolders and exclude symbolic links. Disk usage may differ. Select a date, filter the regular files and use **Restore a copy** to recover file contents to a new local file outside the sync folders. Existing files cannot be overwritten. You can restore even if the original source is unavailable.

Manual **Sync** and scheduled jobs both archive previous files. In **Custom settings**, the same source and destination (with or without trailing slashes) use the saved protection while keeping your current copy or mirror mode. If protection settings conflict, select a profile. **Versions** automatically loads the archive for a versioned profile when opened. A dry run, an unchanged file or a new file alone produces no previous copy.

**Storage.** Versioning is opt-in. Real transfers use `--backup-dir` under `.rsync-gui-versions` on the destination. This preserves earlier copies of replaced and deleted files. New files with no previous copy are absent. The marker and archive names are reserved and excluded from transfers. After successful versioned syncs, expired managed generations are pruned. Marker-only mode stops archiving and pruning. Profiles sharing a destination share the archive, so use the same retention setting. Keep a separate backup against disk failure.

**Requirements and limits.** SSH protection, browsing and restore require Python 3 on the remote Linux host. An isolated Python helper runs over SSH without installing a remote agent. Space checks use rsync statistics when available and GNU stat over SSH. The transfer size estimate can overstate temporary space needs and cannot reserve storage. A user-local lock coordinates jobs targeting the same resolved local path or SSH address on this computer. Different SSH aliases and other clients are outside this lock. Protection cannot detect an incorrect volume at initial enrollment. Older releases do not support protected profiles or reserved folders. Avoid downgrading with active timers.

## Getting started

1. Choose **Source** and **Destination**. Use **Browse** for local folders or enter an SSH destination such as `user@host:/backup`.
2. Choose **Copy and update** to keep extra files at the destination. Choose **Mirror** to remove them. Both modes can overwrite files.
3. Select **Dry run** to preview changes without copying or deleting files.
4. Select **Sync now** to copy, or **Review mirror** to inspect the proposed deletions before confirming.

**Advanced options** lets you compress data, keep partial files, set a bandwidth limit in KiB/s, and enter filters. The number on the button shows how many options are active.

In **History**, search by folder, date, or status. Select a job and click **Reuse folders** to load its paths in copy mode with default options. This does not start a transfer.

## Profiles and command line

Choose folders and options, then click **Save profile…**. Select a profile to load it without starting a sync. Editing its settings switches to custom settings. Use **Refresh** after changes from another process. **Remove** deletes only the saved settings.

The CLI runs without a display. From the repository root, use `python3 -m src` in place of `rsync-gui` with Python, PyYAML and rsync installed. In this example, check the destination mount and review the preview before running the copy.

```bash
rsync-gui save documents "$HOME/Documents" /mnt/backup/Documents
rsync-gui list
rsync-gui show documents
rsync-gui run documents --dry-run
rsync-gui run documents
rsync-gui status documents --json
rsync-gui logs documents --json
```

Use `save --replace` to overwrite settings or `remove documents` to forget the profile. Names start with an ASCII letter or digit and allow letters, digits, dots, underscores and hyphens up to 64 characters. Profiles include exact advanced options in `~/.config/rsync-gui/profiles.yaml`. Keep secrets out of these options.

Only one job per profile can run at a time across both interfaces. A dry run applies to one invocation. For profiles saved with `--mirror`, the CLI allows only `--dry-run`. Review and confirm deletions in the GUI.

`status` shows running state and latest recorded outcome. `logs` shows job summaries for the latest 100 matching jobs by default, including previews. Omit the name for all profiles. Use `--json` with list, show, run, status or logs. A completed run returns the rsync exit code. Cancellation returns 130.

## Schedules

![Schedules tab with sample profiles and timer states](docs/schedules.png)

Install the app and open **Schedules**. Select a saved profile, choose a day and local time, and click **Save schedule**. Review the paths before enabling unattended copies. Existing files can be overwritten. Check mounted volumes and test SSH authentication without prompts first.

The panel refreshes every 10 seconds while visible. It shows the next timer event and the last scheduled sync, excluding previews. **Running** means the profile is currently locked by a job from any origin. Use **History → Scheduled** for details.

The following example demonstrates the lifecycle of one timer. The last command deletes the schedule and keeps the profile and files.

```bash
rsync-gui schedule set documents --days weekdays --at 02:00
rsync-gui schedule list --json
rsync-gui schedule pause documents
rsync-gui schedule resume documents
rsync-gui schedule remove documents
```

`set` creates or replaces one timer per profile and enables it. Choose `daily` (default), `weekdays` or a single day from `Mon` to `Sun`. Pausing or removing a timer leaves running jobs alone. If profile settings change, review and save the schedule again before it can run.

Timers use `systemctl --user` and the installed launcher. The GUI can be closed. Your systemd user manager must be running at the scheduled time. Missed runs while logged out are not replayed at login. The app does not enable lingering. Units live under `$XDG_CONFIG_HOME/systemd/user` (normally `~/.config/systemd/user`). To investigate a service failure, use `journalctl --user -u rsync-gui-documents.service`.

### Scheduled mirrors

Select a local or SSH mirror in **Schedules**, set the time and choose **Save schedule**. Verify both mounts before choosing **Allow scheduled deletions**. Mirror can delete every extra destination item included by the filters, regardless of count or percentage.

**Upgrading:** older mirror timers show **Reauthorize**. Select each one and save it again to authorize the change. Until then its runs are blocked. Saving enables the timer, so leave paused schedules untouched until you want them active. Copy timers are unaffected.

Both previews must succeed and match. The job checks the source and destination identities and stops if the source is empty. SSH mirrors require a physical path and working SSH access in the systemd user session. Hover over **Blocked** in **History** for the reason or inspect `logs --issues --json`. Keep independent backups.

For CLI setup use `rsync-gui schedule set documents --days Fri --at 02:00 --allow-mirror`. Resuming a mirror also requires `--allow-mirror`. The `run --scheduled` label alone never authorizes deletions.

## Installation and upgrades

Requires Linux, Python 3.10+ and rsync 3.1+. Install prerequisites with your distribution's package manager. The commands below target Ubuntu 24.04. Choose one installation scope.

**Current user** (default without sudo). Each release has a private environment with pinned dependencies from `requirements.txt`. Add `~/.local/bin` to your PATH or launch from the applications menu.

```bash
sudo apt install python3 python3-venv rsync libegl1 libxkbcommon0 libxcb-cursor0
git clone https://github.com/nilsonsmf/rsync-gui.git
cd rsync-gui
bash install.sh --user
```

**System-wide** (also for existing installations under `/opt`). Run from the repository root. The installer uses distribution packages and never runs pip as root. The previous command `sudo bash install.sh` still works.

```bash
sudo apt install python3 python3-pyqt6 python3-yaml rsync
sudo bash install.sh --system
```

### Update and rollback

From the repository root, run `git pull --ff-only origin main`, then repeat the install command for the same scope. Each installation creates a new directory in `~/.local/share/rsync-gui/releases` or `/opt/rsync-gui/releases`. The installer checks rsync and constructs the window offscreen with temporary settings before atomically switching the launcher. Restart the application to use the new release.

| Operation | Current user | System-wide |
| --- | --- | --- |
| Show version | `~/.local/bin/rsync-gui --version` | `/usr/local/bin/rsync-gui --version` |
| Check without transferring files | `~/.local/bin/rsync-gui --check` | `/usr/local/bin/rsync-gui --check` |
| Restore previous release | `bash install.sh --user --rollback` | `sudo bash install.sh --system --rollback` |

Rollback requires a retained previous installation. Legacy installations under `/opt` receive an import check. Rollback leaves settings and history in place. Old releases consume disk space until manually removed. If both scopes exist, use `type -a rsync-gui` to identify the launcher on your PATH.

### Run from source or build a wheel

Run `bash run.sh` from the repository root to create `.venv` and install dependencies. The launcher refreshes them when `requirements.txt` changes. Use `bash run.sh --check` for an offscreen check.

With pip available, run `python3 -m pip wheel --no-deps -w dist .`. The wheel provides the `rsync-gui` command. Desktop integration and rollback are provided by the installer.

## Safety and mirroring

The source must be an absolute local path. The app copies the folder's **contents**. Choose an absolute local destination or use `[user@]host:/directory` with SSH authentication already configured. Remote paths accept ASCII letters, digits, periods, slashes, hyphens, and underscores. Local folders must not overlap. Root destinations are blocked.

**Mirror** requires a nonempty source and an existing local or SSH destination. Check the mounted volumes and inspect the deletion list in the confirmation dialog. The app runs a dry run, requests confirmation, then repeats the dry run. It blocks the transfer if either preview fails, a directory changes identity, or the deletion list changes. Rsync may delete at most the number of items in the matching previews.

A preview does not freeze the filesystem. Changes after the last check can affect which files are deleted. The limit does not prevent overwrites. Device and inode checks cannot detect a volume that was already unmounted before the first preview. Keep an independent backup.

Supported extra options include `--checksum`, `--update`, `--ignore-existing`, `--one-file-system`, `--exclude="My Files"`, and `--include=PATTERN`.

### SSH mirrors (0.9.1)

Enter a destination such as `user@192.0.2.4:/home/user/backups/docs/`. Choose **Mirror** and test **Dry run** first. **Review mirror** shows the remote address, deletion count and file names. Expand the details to inspect the complete list. For manual mirrors, **Confirm SSH mirror** authorizes the transfer. The CLI can preview remote mirrors but cannot apply them. Use Schedules for separately authorized automatic mirrors.

- Use a trusted Linux server with a POSIX shell, GNU `stat` and rsync. Configure noninteractive SSH access and verify the server host key before using the app. Unknown or changed keys block the operation.
- Use a writable, existing physical directory without symlinks in its path. The app checks the device and inode over SSH and starts the receiver inside that verified directory. Restricted accounts that cannot run these checks are unsupported.
- Verify the remote mount and ensure that source and destination are separate, especially with SSH aliases or shared storage. The app cannot detect an already missing mount or all cross-host overlaps. Avoid concurrent writes during review and transfer.

## Progress and activity log

During a transfer, the app displays overall progress, bytes processed, speed, elapsed time, and estimated time remaining. The total may change as rsync discovers files. Processed bytes can differ from network traffic.

The progress bar is indeterminate until the first measurement. Only successful copies reach 100%. Dry runs do not count as copies. The app hides stale estimates and avoids treating elapsed time in summary lines as an ETA.

The interface batches updates every 100 ms and retains up to 5,000 recent lines. **Copy log** copies the displayed text. **Clear** clears the view without changing job history.

## History and monitoring

History shows the **100 most recent matching attempts**, newest first. Each attempt produces one row, even when mirroring requires two previews. Duration includes validation and confirmation time. **Status** distinguishes completed copies, dry runs, partial transfers, failures, and cancellations. Error codes appear in parentheses. **Traffic** sums bytes sent and received. A dash means the summary was unavailable.

Only successful copies update the 10 recent destinations. History stores paths, time, selected flags, duration, traffic, and outcome. New records omit free-form arguments and process output.

![History showing example runs from different origins](docs/history.png)

**History** refreshes every five seconds while visible. Select **Scheduled** and **Issues only** to see failed, partial and cancelled attempts. These filters apply before the 100-row limit. Text search narrows the visible rows.

Use the first command below in an external scheduler. `--scheduled` labels the run and starts it immediately. It does not create a timer or detect missed runs. Use `--dry-run` to preview.

```bash
rsync-gui run documents --scheduled
rsync-gui logs --origin scheduled --issues --json
rsync-gui logs documents --limit 50 --offset 50
rsync-gui status documents --json
```

In `status`, `last_status` includes previews. Check `last_sync_status` for the last real attempt and `last_success` for the last successful copy across all origins. Times are local. Running state comes from the profile lock. History records a job when it finishes.

### Storage and upgrades

The first history access imports valid jobs and recent destinations from `~/.config/rsync-gui/config.yaml` into `history.sqlite3` in the same directory, in one transaction. The original YAML stays intact. Profiles stay in `profiles.yaml`. Close older versions before upgrading. After rollback, new YAML entries are not automatically merged into an existing database.

The database is created with mode `0600` and retains up to 10,000 attempts. Unknown versions are rejected. If migration skips invalid records, check the original YAML. If a write fails, the GUI keeps the row for the session and the transfer result is preserved.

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
| `src/core/progress_parser.py`, `src/core/storage.py` | Progress, buffered output, and SQLite history |
| `src/ui/`, `src/core/theme.py` | Window, selectors, options, history, icons, progress, and styling |
| `tests/` | Unit, integration, and GUI tests |

The default copy options are `-av --info=progress2 --no-human-readable --out-format="File: %n%L"`. To change fixed arguments, see `DEFAULT_RSYNC_OPTIONS` in `src/core/config.py`.

## Uninstall

Remove your schedules before uninstalling or rolling back to a release without timer support.

Choose only the scope you installed. These commands remove all releases in that scope and preserve settings in `~/.config/rsync-gui`.

Current user

```bash
rm -f ~/.local/bin/rsync-gui ~/.local/share/applications/rsync-gui.desktop ~/.local/share/icons/hicolor/scalable/apps/rsync-gui.svg
rm -rf ~/.local/share/rsync-gui
```

System-wide

```bash
sudo rm -f /usr/local/bin/rsync-gui /usr/local/share/applications/rsync-gui.desktop /usr/local/share/icons/hicolor/scalable/apps/rsync-gui.svg
sudo rm -rf /opt/rsync-gui
```

---

This project was developed with AI assistance.
