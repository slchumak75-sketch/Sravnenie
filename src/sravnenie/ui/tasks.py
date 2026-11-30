"""Owned QRunnable jobs. Results are delivered to GUI slots through signals."""
from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from ..matching import Cancelled


class TaskSignals(QObject):
    result = Signal(object)
    error = Signal(str)
    finished = Signal()


class Task(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = TaskSignals()

    @Slot()
    def run(self):
        try:
            self.signals.result.emit(self.function())
        except Cancelled:
            pass
        except Exception as error:
            import logging
            logging.getLogger(__name__).exception("Background task failed")
            self.signals.error.emit(str(error))
        finally:
            self.signals.finished.emit()
