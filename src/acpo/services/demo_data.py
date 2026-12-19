"""Jeu de données de DÉMONSTRATION (fictif), réservé à la base de démonstration.

Les séries sont simulées par un modèle à un facteur de marché (log-rendements
gaussiens) ; un titre est volontairement peu liquide (cours souvent inchangé).
Sociétés, symboles et cours sont **fictifs** : symboles préfixés « DM », noms
« Démo … », source de type « demo ». La fonction refuse d'écrire dans une base
de production.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from acpo.core.enums import Country, DataMode, Sector, ValidationStatus
from acpo.core.errors import ACPOError
from acpo.core.models import DataSource, PriceObservation, Security
from acpo.persistence.db import Database
from acpo.persistence.repositories import (
    IndexRepository,
    PriceRepository,
    SecurityRepository,
    SourceRepository,
)

DEMO_SOURCE = DataSource("demo", "Données de démonstration simulées (fictives)", "demo")

# symbole, nom, pays, secteur, cours initial, bêta, volatilité idiosyncratique, dérive
_UNIVERSE = [
    ("DMBNK", "Démo Banque Atlantique", Country.CI, Sector.FINANCIALS, 6500, 0.9, 0.010, 0.0004),
    ("DMTEL", "Démo Télécom Sahel", Country.SN, Sector.TELECOMS, 18000, 0.7, 0.008, 0.0003),
    ("DMAGR", "Démo Palmeraie", Country.CI, Sector.CONSUMER_STAPLES, 4200, 0.6, 0.015, 0.0002),
    ("DMENR", "Démo Énergie Distribution", Country.CI, Sector.ENERGY, 2100, 1.1, 0.012, 0.0001),
    ("DMIND", "Démo Ciments du Golfe", Country.TG, Sector.INDUSTRIALS, 950, 1.3, 0.018, 0.0000),
    ("DMDIS", "Démo Distribution Plus", Country.BF, Sector.CONSUMER_DISCRETIONARY, 1500, 1.0,
     0.014, 0.0003),
    ("DMSRV", "Démo Services Publics", Country.BJ, Sector.UTILITIES, 7800, 0.5, 0.009,
     0.0002),
    ("DMASS", "Démo Assurances", Country.ML, Sector.FINANCIALS, 3300, 0.8, 0.020, 0.0001),
]
ILLIQUID = "DMASS"


def generate_demo_data(db: Database, *, end: date, years: int = 3, seed: int = 20260101) -> int:
    """Remplit la base de démonstration ; renvoie le nombre de cours écrits."""
    if db.mode is not DataMode.DEMO:
        raise ACPOError("Les données de démonstration ne peuvent être écrites que dans la base "
                        "de démonstration.")
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=pd.Timestamp(end), periods=years * 250)
    n = len(idx)
    market = rng.normal(0.0003, 0.008, n)
    SourceRepository(db).upsert(DEMO_SOURCE)
    SecurityRepository(db).upsert_many(
        [Security(s, name, c, sec, status=ValidationStatus.VALIDATED)
         for s, name, c, sec, *_ in _UNIVERSE], DEMO_SOURCE.source_id)
    obs: list[PriceObservation] = []
    for sym, _n, _c, _s, p0, beta, idio, drift in _UNIVERSE:
        r = drift + beta * (market - 0.0003) + rng.normal(0, idio, n)
        if sym == ILLIQUID:
            r[rng.random(n) < 0.55] = 0.0   # cours inchangé plus d'une séance sur deux
        px = p0 * np.exp(np.cumsum(r))
        vol = rng.integers(50, 5000, n).astype(float)
        for d, p, v in zip(idx, px, vol, strict=True):
            obs.append(PriceObservation(sym, d.date(), round(float(p), 0), DEMO_SOURCE.source_id,
                                        ValidationStatus.VALIDATED, volume=v))
    written = PriceRepository(db).upsert_many(obs)
    index = 250.0 * np.exp(np.cumsum(market))
    IndexRepository(db).upsert_values("BRVM-C", [(d.date(), round(float(v), 2), "demo",
                                                  ValidationStatus.VALIDATED)
                                                 for d, v in zip(idx, index, strict=True)])
    return written
