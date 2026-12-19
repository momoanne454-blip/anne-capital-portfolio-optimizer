"""Garde-fou architectural : les couches de calcul restent indépendantes de l'UI et de la base."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "acpo"
PURE_LAYERS = ("core", "data", "quant", "optim", "risk", "portfolio", "backtest")
FORBIDDEN = ("PySide6", "sqlite3", "acpo.ui", "acpo.persistence", "acpo.services",
             "acpo.reporting")


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("layer", PURE_LAYERS)
def test_pure_layers_have_no_forbidden_imports(layer: str) -> None:
    offenders = []
    for f in (SRC / layer).rglob("*.py"):
        for name in _imports(f):
            if any(name == b or name.startswith(b + ".") for b in FORBIDDEN):
                offenders.append(f"{f.relative_to(SRC)} → {name}")
    assert not offenders, offenders


def test_core_depends_on_nothing_else_in_acpo() -> None:
    for f in (SRC / "core").rglob("*.py"):
        for name in _imports(f):
            if name.startswith("acpo.") and not name.startswith("acpo.core"):
                pytest.fail(f"{f.name} importe {name}")
