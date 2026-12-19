from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from acpo.core.config import (
    RiskFreeRate,
    Settings,
    SettingsStore,
    TransactionCosts,
    settings_from_dict,
    settings_to_dict,
)
from acpo.core.enums import DataMode
from acpo.core.errors import ConfigurationError


def test_defaults_have_no_arbitrary_financial_values() -> None:
    s = Settings()
    assert s.risk_free.annual_rate is None
    assert not s.costs.is_set
    assert s.market.daily_price_limit is None
    assert s.issues() == []


def test_require_risk_free_refuses_when_missing_or_undocumented() -> None:
    with pytest.raises(ConfigurationError, match="non renseigné"):
        Settings().require_risk_free()
    undocumented = Settings(risk_free=RiskFreeRate(0.05))
    with pytest.raises(ConfigurationError, match="source"):
        undocumented.require_risk_free()
    ok = Settings(risk_free=RiskFreeRate(0.05, date(2026, 12, 1), "Saisie analyste"))
    assert ok.require_risk_free() == pytest.approx(0.05)


def test_transaction_cost_total_rate() -> None:
    c = TransactionCosts(brokerage_rate=0.01, exchange_fee_rate=0.002,
                         depository_fee_rate=0.001, tax_rate=0.18, source="Barème SGI")
    assert c.total_rate() == pytest.approx(0.013 * 1.18)
    assert c.issues() == []
    assert TransactionCosts(brokerage_rate=0.01).issues()  # source manquante


def test_roundtrip_serialisation() -> None:
    s = Settings(risk_free=RiskFreeRate(0.045, date(2026, 11, 30), "Test"),
                 data_mode=DataMode.DEMO)
    s = replace(s, data_quality=replace(s.data_quality, min_observations=100))
    assert settings_from_dict(json.loads(json.dumps(settings_to_dict(s)))) == s


def test_unknown_keys_ignored_and_future_version_refused() -> None:
    d = settings_to_dict(Settings())
    d["cle_inconnue"] = 1
    assert settings_from_dict(d) == Settings()
    d["_version"] = 999
    with pytest.raises(ConfigurationError):
        settings_from_dict(d)


def test_store_atomic_save_and_load(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert store.load() == Settings()
    s = Settings(risk_free=RiskFreeRate(0.05, date(2026, 12, 1), "Test"))
    store.save(s)
    assert store.load() == s
    assert not list(tmp_path.glob(".settings-*"))


def test_store_refuses_to_save_invalid(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    with pytest.raises(ConfigurationError):
        store.save(Settings(risk_free=RiskFreeRate(0.05)))
    assert not store.path.exists()


def test_corrupted_file_quarantined(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{pas du json", encoding="utf-8")
    assert SettingsStore(path).load() == Settings()
    assert list(tmp_path.glob("settings.corrompu-*.json"))
    assert not path.exists()
