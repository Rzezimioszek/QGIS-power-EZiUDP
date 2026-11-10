# -*- coding: utf-8 -*-
"""Uruchamianie funkcji w tle (QgsTask) z wywołaniem zwrotnym w wątku GUI."""
from qgis.core import QgsApplication, QgsTask, QgsMessageLog, Qgis

_RUNNING = set()  # referencje - inaczej Python usunie zadanie w trakcie pracy


class TaskCancelled(Exception):
    pass


class FunctionTask(QgsTask):
    def __init__(self, description, fn, on_done):
        super().__init__(description)
        self._fn = fn
        self._on_done = on_done
        self.result_value = None
        self.error = None

    def run(self):
        """Wątek w tle - bez dostępu do GUI i projektu."""
        try:
            self.result_value = self._fn(self)
            return True
        except Exception as e:
            self.error = e
            return False

    def finished(self, ok):
        """Wątek GUI."""
        _RUNNING.discard(self)
        error = None if ok else (self.error or TaskCancelled("Przerwano zadanie."))
        try:
            self._on_done(error, self.result_value)
        except Exception as e:
            QgsMessageLog.logMessage(f"Błąd obsługi wyniku zadania: {e}", "Power_EZiUDP", Qgis.MessageLevel.Critical)
            raise


def run_task(description, fn, on_done):
    """fn(task) -> wynik (w tle); on_done(error, wynik) w wątku GUI."""
    task = FunctionTask(description, fn, on_done)
    _RUNNING.add(task)
    QgsApplication.taskManager().addTask(task)
    return task


def cancel_all():
    for task in list(_RUNNING):
        try:
            task.cancel()
        except RuntimeError:
            pass
