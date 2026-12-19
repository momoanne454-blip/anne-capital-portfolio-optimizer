from __future__ import annotations

import gc
import time

import pytest

pytestmark = pytest.mark.gui


def test_every_background_result_is_delivered(qtbot) -> None:  # type: ignore[no-untyped-def]
    """Régression : sans référence conservée, le ramasse-miettes pouvait détruire une tâche
    avant la livraison de son résultat au thread de l'interface."""
    from acpo.ui import workers

    got: list[int] = []
    errors: list[str] = []

    def job(i: int) -> int:
        time.sleep(0.01)
        gc.collect()
        return i

    for i in range(40):
        workers.run_task(lambda i=i: job(i), got.append, errors.append)
    gc.collect()
    qtbot.waitUntil(lambda: len(got) == 40, timeout=20_000)
    assert sorted(got) == list(range(40)) and not errors
    workers.run_task(lambda: 1 / 0, got.append, errors.append)
    qtbot.waitUntil(lambda: len(errors) == 1, timeout=10_000)
    assert "division" in errors[0]
    qtbot.waitUntil(lambda: not workers._RUNNING, timeout=5_000)
