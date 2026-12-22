import time
from dataclasses import replace

import yaml

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QMainWindow, QFrame, QGridLayout, QStackedWidget, QButtonGroup,
    QWidget,
    QVBoxLayout,
    QPushButton,
    QHBoxLayout,
    QLabel,
    QMessageBox,
)

from .icons import icon
from .directory_selector import DirectorySelector
from .destination_selector import DestinationSelector
from .options_panel import OptionsPanel
from .progress_panel import ProgressPanel
from .history_panel import HistoryPanel, STATUS
from ..core.job import JobState, exit_message
from ..core.preview import Preview
from ..core.rsync_worker import RsyncWorker
from ..core.config import REMOTE, RsyncConfig
from ..core.storage import Storage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Rsync GUI 0.5.1")
        self.resize(920, 710)
        self.setWindowIcon(icon("sync", "#67e3c3"))

        self._storage = Storage()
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
        for index, (name, symbol) in enumerate((("Sincronização", "sync"), ("Histórico", "history"))):
            button = QPushButton(icon(symbol), " " + name)
            button.setObjectName("nav")
            button.setCheckable(True)
            self._nav.addButton(button, index)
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

        folders = QFrame()
        folders.setObjectName("panel")
        grid = QGridLayout(folders)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(15)
        grid.setVerticalSpacing(12)
        self._source = DirectorySelector(placeholder="Pasta local de origem")
        self._dest = DestinationSelector(self._storage)
        for i, (name, selector) in enumerate((("Origem", self._source), ("Destino", self._dest))):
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
        title = QLabel("Modo de sincronização")
        title.setObjectName("title")
        heading.addWidget(title)
        heading.addStretch()
        self._options = OptionsPanel()
        self._options.changed.connect(self._update_actions)
        self._advanced = QPushButton(icon("settings"), " Opções avançadas")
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
        self._simulate = QPushButton(icon("eye"), " Simular")
        self._simulate.clicked.connect(lambda: self._run_rsync(dry_run=True))
        self._simulate.setToolTip("Mostra as mudanças sem copiar ou excluir arquivos.")
        self._run_btn = QPushButton(icon("play", "#112821"), " Sincronizar")
        self._run_btn.clicked.connect(lambda: self._run_rsync())
        self._stop_btn = QPushButton("Interromper")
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
        self._source.setFocus()
        self._history.reuse.connect(self._reuse_paths)
        self._update_actions()

    def _reuse_paths(self, source, destination):
        if self._worker:
            return
        self._options.reset()
        self._options.set_copy_mode()
        self._progress.clear()
        self._progress.set_status("Aguardando início")
        self._source.path = source
        self._dest.path = destination
        self._nav.button(0).click()
        self._update_actions()

    def _update_actions(self):
        busy = self._worker is not None
        cfg = self._options.to_config()
        count = sum(map(bool, (cfg.partial, cfg.compress, cfg.bwlimit, cfg.extra_options)))
        self._advanced.setText(" Opções avançadas" + (f" ({count})" if count else ""))
        src, dst = self._source.path, self._dest.path
        blocked = ""
        if not src or not dst:
            blocked = "Informe a origem e o destino para começar."
        elif not src.startswith("/"):
            blocked = "A origem deve ser uma pasta local com caminho absoluto."
        elif not dst.startswith("/") and not REMOTE.fullmatch(dst):
            blocked = "Use uma pasta local absoluta ou usuário@servidor:/pasta."
        elif cfg.delete and not dst.startswith("/"):
            blocked = "Espelhamento disponível apenas para destinos locais."
        elif src.rstrip("/") == dst.rstrip("/") or not dst.rstrip("/"):
            blocked = "Escolha um destino diferente da origem e da raiz."
        self._tip.setText(blocked or "Simule primeiro para conferir as mudanças.")
        self._hint.setText("Você revisará as exclusões antes de confirmar o espelhamento."
                           if cfg.delete else "O conteúdo da origem será copiado para o destino.")
        self._hint.setStyleSheet("color: #ffb39d; font-size: 13px;" if cfg.delete else
                                 "color: #a3b4c9; font-size: 13px;")
        self._run_btn.setText(" Revisar espelhamento" if cfg.delete else " Sincronizar")
        self._run_btn.setObjectName("danger" if cfg.delete else "primary")
        self._run_btn.style().unpolish(self._run_btn)
        self._run_btn.style().polish(self._run_btn)
        self._run_btn.setEnabled(not busy and not blocked)
        self._simulate.setEnabled(not busy and not blocked)
        self._run_btn.setVisible(not busy)
        self._stop_btn.setVisible(busy)
        self._stop_btn.setEnabled(busy and not self._stopping)
        self._advanced.setEnabled(not busy)
        self._nav.button(1).setEnabled(not busy)
        if busy:
            self._tip.setText("Simulação sem alterações." if self._last_config.dry_run else
                              "Interromper não desfaz as alterações já realizadas.")

    def _run_rsync(self, dry_run=False) -> None:
        if self._worker or self._closing:
            return
        self._started = time.monotonic()
        self._last_config = replace(
            self._options.to_config(), source=self._source.path,
            destination=self._dest.path, dry_run=dry_run,
        )
        self._progress.clear()
        self._start()

    def _start(self, approved=None) -> None:
        self._stopping = False
        cfg = self._last_config
        self._progress.set_status("Preparando…")
        for widget in (self._source, self._dest, self._options, self._run_btn):
            widget.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._worker = RsyncWorker(cfg, approved)
        self._update_actions()
        self._worker.phase_changed.connect(self._phase_changed)
        self._progress.attach(self._worker.output)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _phase_changed(self, state: JobState) -> None:
        if self._stopping:
            return
        if state is JobState.PREVIEWING:
            self._progress.set_status("Verificando exclusões…")
            self._progress.event_log("Verificando exclusões…")
        else:
            label = "Simulando…" if self._last_config.dry_run else "Sincronizando…"
            self._progress.set_status(label)
            self._progress.event_log(label)
            if not self._last_config.dry_run:
                self._progress.begin_transfer()

    def _stop_rsync(self) -> None:
        if self._worker and not self._stopping:
            self._stopping = True
            self._stop_btn.setEnabled(False)
            self._progress.set_status("Interrompendo…")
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
        prompt = QMessageBox(QMessageBox.Icon.Warning, "Transferência em andamento",
                             "Interromper e fechar? As mudanças já feitas serão mantidas.",
                             buttons.Yes | buttons.Cancel, self)
        prompt.button(buttons.Yes).setText("Interromper e fechar")
        prompt.button(buttons.Cancel).setText("Continuar operação")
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
        box.setWindowTitle("Revisar espelhamento")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(
            f"Origem: {plan.config.source}\nDestino: {plan.config.destination}\n\n"
            f"Itens que serão excluídos no destino: {len(plan.deletions)}.\n"
            "Arquivos alterados poderão ser substituídos. Confira os volumes montados. "
            "Esta operação não pode ser desfeita."
        )
        if plan.deletions:
            box.setDetailedText("\n".join(repr(name) for name in plan.deletions))
        buttons = QMessageBox.StandardButton
        box.setStandardButtons(buttons.Yes | buttons.Cancel)
        box.button(buttons.Yes).setText("Confirmar espelhamento")
        box.button(buttons.Cancel).setText("Cancelar")
        box.setDefaultButton(buttons.Cancel)
        return box.exec() == buttons.Yes

    def _on_finished(self) -> None:
        worker = self._worker
        if self._close_prompt:
            self._close_prompt.reject()
        self._progress.detach()
        worker.deleteLater()
        self._stop_btn.setEnabled(False)
        result = worker.result
        if isinstance(result, Preview) and not self._stopping and self._confirm(result):
            self._start(result)
            return

        self._worker = None
        for widget in (self._source, self._dest, self._options, self._run_btn):
            widget.setEnabled(True)
        self._update_actions()
        if self._closing:
            QTimer.singleShot(0, self.close)
        if worker.state is JobState.CANCELLED or isinstance(result, Preview):
            status = "Cancelled"
        elif result is None:
            status = "Failed"
            self._progress.append_log(f"Erro: {worker.error}")
        elif worker.state is JobState.PARTIAL:
            status = "Partial"
        elif worker.state is JobState.FAILED:
            status = "Failed"
        elif worker.state is JobState.SIMULATED:
            status = "Simulated"
        else:
            status = "Completed"

        message = STATUS[status]
        if status == "Simulated":
            message = "Simulação concluída. Nenhum arquivo foi alterado."
        elif status == "Partial":
            message = "Transferência parcial"
        elif status == "Failed" and not worker.exit_code:
            message = "Falha. Confira o registro de atividade."
        if worker.exit_code:
            message += f": {exit_message(worker.exit_code)}"
        self._progress.set_status(message)
        self._progress.finish(status == "Completed")
        self._record_job(worker, status)

    def _record_job(self, worker: RsyncWorker, status: str) -> None:
        cfg = self._last_config
        flags = [name for name in ("dry_run", "delete", "compress", "partial")
                 if getattr(cfg, name)]
        destination = cfg.destination
        if not destination.startswith("/") and not REMOTE.fullmatch(destination):
            destination = "(invalid destination)"
        record = self._storage.make_record(
            source=cfg.source if cfg.source.startswith("/") else "(invalid source)",
            destination=destination, options=" ".join(flags),
            bytes_sent=getattr(worker.result, "bytes_sent", None),
            bytes_received=getattr(worker.result, "bytes_received", None),
            elapsed_seconds=int(time.monotonic() - self._started),
            status=status, exit_code=worker.exit_code,
        )
        self._history.add_job(record)
        if status == "Completed":
            self._dest.add_destination(destination)
        try:
            self._storage.add_job(record)
        except (OSError, yaml.YAMLError, ValueError, RecursionError) as exc:
            self._progress.append_log(f"Não foi possível salvar o histórico: {exc}")
        if self._storage.warning:
            self._progress.append_log(self._storage.warning)
