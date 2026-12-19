"""Exécution des tâches longues hors du thread de l'interface."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

log = logging.getLogger(__name__)


class _Signals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class Task(QRunnable):
    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _Signals()

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:
            log.error("Tâche en échec : %s\n%s", exc, traceback.format_exc())
            self.signals.failed.emit(str(exc))
        else:
            self.signals.finished.emit(result)


# Tâches en cours : la référence Python est conservée jusqu'à la livraison du résultat.
# Sans elle, l'objet Task (et ses signaux) peut être détruit par le ramasse-miettes avant
# que le signal, mis en file d'attente pour le thread de l'interface, ne soit traité :
# le résultat serait alors perdu sans erreur.
_RUNNING: set[Task] = set()


def run_task(fn: Callable[[], Any], on_done: Callable[[Any], None],
             on_error: Callable[[str], None]) -> Task:
    task = Task(fn)
    task.setAutoDelete(False)
    _RUNNING.add(task)

    def done(result: object) -> None:
        _RUNNING.discard(task)
        on_done(result)

    def failed(msg: str) -> None:
        _RUNNING.discard(task)
        on_error(msg)

    task.signals.finished.connect(done)
    task.signals.failed.connect(failed)
    QThreadPool.globalInstance().start(task)
    return task
