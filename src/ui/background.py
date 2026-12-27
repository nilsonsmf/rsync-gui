from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


class Result(QObject):
    finished = pyqtSignal(object, str)


class Task(QRunnable):
    def __init__(self, function, done):
        super().__init__()
        self.function = function
        self.result = Result()
        self.result.finished.connect(done)

    def run(self):
        try:
            value = self.function()
        except Exception as exc:
            self.result.finished.emit(None, str(exc))
        else:
            self.result.finished.emit(value, "")


def background(function, done):
    QThreadPool.globalInstance().start(Task(function, done))
