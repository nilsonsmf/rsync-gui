from PyQt6.QtCore import QThread, pyqtSignal

from .engine import SyncEngine


class RsyncWorker(QThread):
    phase_changed = pyqtSignal(object)

    def __init__(self, config, approved=None):
        super().__init__()
        self.engine = SyncEngine(config, approved, self.phase_changed.emit)

    def run(self):
        self.engine.run()

    def stop(self):
        self.engine.stop()
