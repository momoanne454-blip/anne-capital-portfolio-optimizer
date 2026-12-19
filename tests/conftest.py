from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def acpo_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Répertoire de données isolé pour chaque test."""
    home = tmp_path / "acpo_home"
    monkeypatch.setenv("ACPO_HOME", str(home))
    return home
