from __future__ import annotations

import logging
from pathlib import Path

import pytest

from acpo.__main__ import main
from acpo.core.environment import check_environment
from acpo.core.logging_setup import setup_logging
from acpo.core.paths import AppPaths, default_home


def test_acpo_home_override(acpo_home: Path) -> None:
    assert default_home() == acpo_home.resolve()
    paths = AppPaths.default().ensure()
    for p in (paths.data, paths.logs, paths.backups, paths.reports):
        assert p.is_dir()
    assert paths.database != paths.demo_database


def test_logging_is_idempotent_and_writes_utf8(tmp_path: Path) -> None:
    logger = setup_logging(tmp_path, console=False)
    logger = setup_logging(tmp_path, console=False)
    assert len(logger.handlers) == 1
    logging.getLogger("acpo.test").info("Évaluation du portefeuille — FCFA")
    for h in logger.handlers:
        h.flush()
    assert "FCFA" in (tmp_path / "acpo.log").read_text(encoding="utf-8")


def test_environment_report_ok() -> None:
    rep = check_environment()
    assert rep.ok, rep.format()
    assert "Environnement OK" in rep.format()


def test_cli(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    assert main(["--check-env"]) == 0
    assert "Solveurs CVXPY" in capsys.readouterr().out
    import acpo.ui.app

    monkeypatch.setattr(acpo.ui.app, "run", lambda: 0)   # sans argument : interface graphique
    assert main([]) == 0


def test_check_env_without_console(tmp_path, monkeypatch):
    """Exécutable Windows « fenêtré » : pas de stdout, le rapport va dans un fichier."""
    import sys

    from acpo.__main__ import main

    monkeypatch.setattr(sys, "stdout", None)
    out = tmp_path / "diag.txt"
    code = main(["--check-env", "--report", str(out)])
    assert out.read_text(encoding="utf-8").strip()
    assert code in (0, 1)
