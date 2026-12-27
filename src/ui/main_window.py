import time
from dataclasses import replace

import yaml

from PyQt6.QtCore import Qt, QTimer, QSignalBlocker
from PyQt6.QtWidgets import (
    QMainWindow, QFrame, QGridLayout, QStackedWidget, QButtonGroup,
    QWidget,
    QVBoxLayout,
    QPushButton,
    QHBoxLayout,
    QLabel,
    QMessageBox,
)

from .. import __version__
from .icons import icon
from .versions import Versions
from .overview import Overview
from .background import background
from ..core.notifications import notify
from .schedule_panel import SchedulePanel
from .profile_bar import ProfileBar
from ..core.profiles import ProfileStore
from .directory_selector import DirectorySelector
from .destination_selector import DestinationSelector
from .options_panel import OptionsPanel
from .progress_panel import ProgressPanel
from .history_panel import HistoryPanel, STATUS
from ..core.job import JobState, exit_message
from ..core.preview import Preview
from ..core.rsync_worker import RsyncWorker
from ..core.config import REMOTE, RsyncConfig, safe_remote_path
from ..core.storage import Storage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Rsync GUI {__version__}")
        self.resize(920, 710)
        self.setWindowIcon(icon("sync", "#67e3c3"))

        self._storage = Storage()
        self._profile_lock = None
        self._active_name = ""
        self._worker: RsyncWorker | None = None
        self._last_config: RsyncConfig | None = None
        self._stopping = False
        self._closing = False
        self._close_prompt = None
        self._setup_ui()
        if self._storage.warning:
            self._progress.append_log(self._storage.warning)

    def _setup_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 14, 24, 16)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(10)
        mark = QLabel()
        mark.setObjectName("mark")
        mark.setPixmap(icon("sync", "#10392f").pixmap(25, 25))
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setFixedSize(38, 38)
        top.addWidget(mark)
        title = QLabel("Rsync GUI")
        title.setObjectName("brand")
        top.addWidget(title)
        top.addStretch()
        self._pages = QStackedWidget()
        self._nav = QButtonGroup(self)
        for index, (name, symbol) in enumerate((("Sync", "sync"), ("History", "history"), ("Schedules", "calendar"), ("Overview", "grid"), ("Versions", "folder"))):
            button = QPushButton(icon(symbol), " " + name)
            button.setObjectName("nav")
            button.setCheckable(True)
            self._nav.addButton(button, index)
            if index == 3:
                top.insertWidget(3, button)
            else:
                top.addWidget(button)
        self._nav.button(0).setChecked(True)
        self._nav.idClicked.connect(self._pages.setCurrentIndex)
        layout.addLayout(top)
        line = QFrame()
        line.setObjectName("separator")
        line.setFixedHeight(1)
        layout.addWidget(line)
        layout.addWidget(self._pages)
        page = QWidget()
        self._pages.addWidget(page)
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)

        self._profiles = ProfileBar(ProfileStore(self._storage.directory), self._snapshot)
        self._profiles.loaded.connect(self._load_profile)
        body.addWidget(self._profiles)
        folders = QFrame()
        folders.setObjectName("panel")
        grid = QGridLayout(folders)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(15)
        grid.setVerticalSpacing(12)
        self._source = DirectorySelector(placeholder="Local source folder")
        self._dest = DestinationSelector(self._storage)
        for i, (name, selector) in enumerate((("Source", self._source), ("Destination", self._dest))):
            label = QLabel(name)
            label.setObjectName("field")
            grid.addWidget(label, i, 0)
            grid.addWidget(selector, i, 1)
            selector.path_changed.connect(self._update_actions)
        grid.setColumnStretch(1, 1)
        self._hint = QLabel()
        self._hint.setWordWrap(True)
        grid.addWidget(self._hint, 2, 1)
        body.addWidget(folders)

        heading = QHBoxLayout()
        title = QLabel("Sync mode")
        title.setObjectName("title")
        heading.addWidget(title)
        heading.addStretch()
        self._options = OptionsPanel()
        self._options.changed.connect(self._update_actions)
        self._advanced = QPushButton(icon("settings"), " Advanced options")
        self._advanced.setObjectName("flat")
        self._advanced.clicked.connect(self._options.edit)
        heading.addWidget(self._advanced)
        body.addLayout(heading)
        body.addWidget(self._options)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self._tip = QLabel()
        self._tip.setObjectName("caption")
        self._tip.setWordWrap(True)
        actions.addWidget(self._tip, 1)
        self._simulate = QPushButton(icon("eye"), " Dry run")
        self._simulate.clicked.connect(lambda: self._run_rsync(dry_run=True))
        self._simulate.setToolTip("Preview changes without copying or deleting files.")
        self._run_btn = QPushButton(icon("play", "#112821"), " Sync now")
        self._run_btn.clicked.connect(lambda: self._run_rsync())
        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setObjectName("danger")
        self._stop_btn.clicked.connect(self._stop_rsync)
        actions.addWidget(self._simulate)
        actions.addWidget(self._run_btn)
        actions.addWidget(self._stop_btn)
        body.addLayout(actions)
        self._progress = ProgressPanel()
        body.addWidget(self._progress, 1)
        self._history = HistoryPanel(self._storage)
        self._pages.addWidget(self._history)
        self._schedules = SchedulePanel(self._profiles.store, self._storage)
        self._pages.addWidget(self._schedules)
        self._overview = Overview(self._schedules.backend)
        self._overview.navigate.connect(lambda i: self._nav.button(i).click())
        self._pages.addWidget(self._overview)
        self._versions = Versions(self._profiles.store)
        self._versions.changed.connect(self._reload_protection)
        self._pages.addWidget(self._versions)
        self._nav.button(3).click()
        self._nav.button(1).clicked.connect(self._history.refresh)
        self._source.setFocus()
        self._history.reuse.connect(self._reuse_paths)
        self._update_actions()

    def _reload_protection(self, name):
        if self._profiles.name == name:
            self._profiles.load(self._profiles._combo.currentIndex())

    def _snapshot(self):
        cfg = replace(self._options.to_config(), source=self._source.path, destination=self._dest.path)
        saved = self._profiles._saved
        if (saved and saved.source == cfg.source
                and saved.destination == cfg.destination):
            return replace(cfg, marker=saved.marker, source_identity=saved.source_identity,
                           retention=saved.retention)
        return cfg

    def _load_profile(self, config):
        if self._worker:
            return
        self._source.path = config.source
        self._dest.path = config.destination
        self._options.load_profile(config)
        self._progress.clear()
        self._progress.set_status("Ready")
        self._update_actions()

    def _reuse_paths(self, source, destination):
        if self._worker:
            return
        self._profiles.refresh()
        self._options.reset()
        self._options.set_copy_mode()
        self._progress.clear()
        self._progress.set_status("Ready")
        self._source.path = source
        self._dest.path = destination
        self._nav.button(0).click()
        self._update_actions()

    def _update_actions(self):
        busy = self._worker is not None
        cfg = self._options.to_config()
        count = sum(map(bool, (cfg.partial, cfg.compress, cfg.bwlimit, cfg.extra_options)))
        self._advanced.setText(" Advanced options" + (f" ({count})" if count else ""))
        src, dst = self._source.path, self._dest.path
        remote = REMOTE.fullmatch(dst)
        blocked = ""
        if not src or not dst:
            blocked = "Choose a source and destination to get started."
        elif not src.startswith("/"):
            blocked = "Enter the full path to a local source folder."
        elif not dst.startswith("/") and not remote:
            blocked = "Enter an absolute path or user@host:/path."
        elif remote and not safe_remote_path(remote[1]):
            blocked = "Choose a non-root remote directory without special characters."
        elif src.rstrip("/") == dst.rstrip("/") or not dst.rstrip("/"):
            blocked = "Choose a destination other than the source or root folder."
        self._tip.setText(blocked or "Use Dry run to preview changes first.")
        self._hint.setText("Review the files to be deleted before confirming the mirror."
                           if cfg.delete else "The contents of the source folder will be copied to the destination.")
        if cfg.delete and remote and not blocked:
            self._hint.setText("SSH mirror checks the remote folder and previews deletions before confirmation.")
        self._hint.setStyleSheet("color: #ffb39d; font-size: 13px;" if cfg.delete else
                                 "color: #a3b4c9; font-size: 13px;")
        self._run_btn.setText(" Review mirror" if cfg.delete else " Sync now")
        self._run_btn.setObjectName("danger" if cfg.delete else "primary")
        self._run_btn.style().unpolish(self._run_btn)
        self._run_btn.style().polish(self._run_btn)
        self._run_btn.setEnabled(not busy and not blocked)
        self._simulate.setEnabled(not busy and not blocked)
        self._run_btn.setVisible(not busy)
        self._stop_btn.setVisible(busy)
        self._stop_btn.setEnabled(busy and not self._stopping)
        self._profiles.setEnabled(not busy)
        self._profiles.sync_selection()
        self._advanced.setEnabled(not busy)
        self._nav.button(1).setEnabled(not busy)
        self._nav.button(2).setEnabled(not busy)
        self._nav.button(3).setEnabled(not busy)
        self._nav.button(4).setEnabled(not busy)
        if busy:
            self._tip.setText("Dry run in progress. No files will change." if self._last_config.dry_run else
                              "Stopping will not undo changes already made.")

    def _manual_config(self):
        store = self._profiles.store
        cfg = self._snapshot()
        self._version_profile = self._active_name
        if self._active_name:
            self._profile_lock = store.acquire(self._active_name)
            if cfg != store.get(self._active_name):
                raise ValueError("Profile changed on disk. Reload it before running.")
            return cfg

        # Custom settings (including History → Reuse folders) must use fresh
        # protection metadata, without inheriting a stored mirror/delete mode.
        cfg = replace(cfg, marker="", source_identity="", retention=0)
        matches = [(name, saved) for name, saved in store.all().items()
                   if saved.marker and saved.source.rstrip("/") == cfg.source.rstrip("/")
                   and saved.destination.rstrip("/") == cfg.destination.rstrip("/")]
        if not matches:
            return cfg
        if len({(p.marker, p.source_identity, p.retention) for _, p in matches}) > 1:
            raise ValueError("Conflicting protection settings. Select a saved profile before syncing.")
        name, saved = matches[0]
        self._profile_lock = store.acquire(name)
        if saved != store.get(name):
            raise ValueError("Protection changed. Reload the profile before running.")
        self._version_profile = name
        return replace(cfg, marker=saved.marker, source_identity=saved.source_identity,
                       retention=saved.retention)

    def _run_rsync(self, dry_run=False) -> None:
        if self._worker or self._closing:
            return
        self._active_name = self._profiles.name
        try:
            self._last_config = replace(self._manual_config(), dry_run=dry_run)
        except (OSError, ValueError) as exc:
            self._release_profile()
            self._progress.append_log(str(exc))
            self._progress.set_status("Cannot start profile. Check the activity log.")
            return
        self._started = time.monotonic()
        self._progress.clear()
        if self._last_config.retention and not dry_run:
            self._progress.append_log(
                f"Versioning · {self._version_profile} · {self._last_config.retention} days")
        self._start()

    def _release_profile(self):
        if self._profile_lock:
            self._profile_lock.close()
            self._profile_lock = None

    def _start(self, approved=None) -> None:
        self._stopping = False
        cfg = self._last_config
        self._progress.set_status("Preparing…")
        for widget in (self._source, self._dest, self._options, self._run_btn):
            widget.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._worker = RsyncWorker(cfg, approved)
        self._update_actions()
        self._worker.phase_changed.connect(self._phase_changed)
        self._progress.attach(self._worker.engine.output)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _phase_changed(self, state: JobState) -> None:
        if self._stopping:
            return
        if state is JobState.PREVIEWING:
            label = "Checking deletions and space…" if self._last_config.delete else "Checking transfer size…"
            self._progress.set_status(label)
            self._progress.event_log(label)
        else:
            label = "Previewing changes…" if self._last_config.dry_run else "Syncing…"
            self._progress.set_status(label)
            self._progress.event_log(label)
            if not self._last_config.dry_run:
                self._progress.begin_transfer()

    def _stop_rsync(self) -> None:
        if self._worker and not self._stopping:
            self._stopping = True
            self._stop_btn.setEnabled(False)
            self._progress.set_status("Stopping…")
            self._worker.stop()

    def closeEvent(self, event) -> None:
        if self._worker is None:
            super().closeEvent(event)
            return
        event.ignore()
        if self._stopping:
            self._closing = True
            return
        if self._close_prompt or not self._worker.isRunning():
            return
        buttons = QMessageBox.StandardButton
        prompt = QMessageBox(QMessageBox.Icon.Warning, "Transfer in progress",
                             "Stop and close? Changes already made will remain.",
                             buttons.Yes | buttons.Cancel, self)
        prompt.button(buttons.Yes).setText("Stop and close")
        prompt.button(buttons.Cancel).setText("Keep running")
        prompt.setDefaultButton(buttons.Cancel)
        self._close_prompt = prompt
        prompt.finished.connect(self._close_answer)
        prompt.open()

    def _close_answer(self, answer: int) -> None:
        self._close_prompt.deleteLater()
        self._close_prompt = None
        if answer == QMessageBox.StandardButton.Yes and self._worker:
            self._closing = True
            self._stop_rsync()

    def _confirm(self, plan: Preview) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        remote = REMOTE.fullmatch(plan.config.destination)
        box.setWindowTitle("Review SSH mirror" if remote else "Review mirror")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(
            f"Source: {plan.config.source}\nDestination: {plan.config.destination}\n\n"
            f"Items to delete at the destination: {len(plan.deletions)}.\n"
            "Changed files may be overwritten. Check the mounted volumes. "
            "This operation cannot be undone."
        )
        if plan.deletions:
            names = [repr(name) for name in plan.deletions]
            if remote:
                summary = "\n".join(name[:130] for name in names[:5])
                if len(names) > 5 or any(len(name) > 130 for name in names):
                    summary += "\nSee details for the complete deletion list."
                box.setInformativeText(summary)
            box.setDetailedText("\n".join(names))
        buttons = QMessageBox.StandardButton
        box.setStandardButtons(buttons.Yes | buttons.Cancel)
        box.button(buttons.Yes).setText("Confirm SSH mirror" if remote else "Confirm mirror")
        box.button(buttons.Cancel).setText("Cancel")
        box.setDefaultButton(buttons.Cancel)
        return box.exec() == buttons.Yes

    def _on_finished(self) -> None:
        worker = self._worker
        if self._close_prompt:
            self._close_prompt.reject()
        self._progress.detach()
        worker.deleteLater()
        self._stop_btn.setEnabled(False)
        engine = worker.engine
        result = engine.result
        if isinstance(result, Preview) and not self._stopping and self._confirm(result):
            self._start(result)
            return

        self._worker = None
        for widget in (self._source, self._dest, self._options, self._run_btn):
            widget.setEnabled(True)
        self._update_actions()
        if self._closing:
            QTimer.singleShot(0, self.close)
        status = engine.status
        if engine.error:
            self._progress.append_log(f"Error: {engine.error}")

        message = STATUS[status]
        if status == "Simulated":
            message = "Dry run complete. No files were changed."
        elif status == "Partial":
            message = "Partial transfer"
        elif status == "Failed" and not engine.exit_code:
            message = "Failed. Check the activity log."
        if engine.exit_code:
            message += f": {exit_message(engine.exit_code)}"
        if engine.archive_status:
            message += {"created": " · Previous files saved in Versions",
                        "empty": " · No previous files to archive",
                        "unknown": " · Could not verify version"}[engine.archive_status]
            self._versions.after_sync(self._version_profile)
        self._progress.set_status(message)
        self._progress.finish(status == "Completed")
        try:
            self._record_job(engine)
        finally:
            self._release_profile()

    def _record_job(self, engine):
        record = engine.record(time.monotonic() - self._started, self._active_name)
        if record.status == "Completed":
            with QSignalBlocker(self._dest):
                self._dest.add_destination(record.destination)
        saved = False
        try:
            self._storage.add_job(record)
            saved = True
        except (OSError, yaml.YAMLError, ValueError, RecursionError) as exc:
            self._progress.append_log(f"Could not save history: {exc}")
        if self._storage.warning:
            self._progress.append_log(self._storage.warning)
        self._history.add_job(record, saved=saved)
        background(lambda: notify(record), lambda *_: None)
