"""Connecteur du site officiel de la BRVM (www.brvm.org).

Récupère, depuis les pages publiques « Cours des actions » :
  * la liste des actions cotées (symbole, nom officiel) ;
  * leur secteur, depuis les pages sectorielles officielles ;
  * le pays, lu dans le nom officiel publié (ex. « … COTE D'IVOIRE ») ;
  * les cours de la dernière séance (veille, ouverture, clôture, volume).

Limites : le site ne publie qu'un instantané de la dernière séance ; il ne
fournit ni historique, ni ISIN, ni plus haut / plus bas. L'historique doit
être importé par fichier. Le format HTML du site peut changer : toute
anomalie de structure lève une erreur explicite plutôt qu'un résultat partiel.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import date

import lxml.html

from acpo.core.enums import Country, Sector, ValidationStatus
from acpo.core.errors import DataImportError, DataValidationError
from acpo.core.models import PriceObservation, Security
from acpo.data.connectors.base import Fetcher, PoliteFetcher
from acpo.data.parsing import parse_french_long_date, parse_number

BASE_URL = "https://www.brvm.org"
QUOTES_PATH = "/fr/cours-actions/0"
# Identifiants des pages sectorielles du site (classification BRVM en vigueur).
SECTOR_PAGES: dict[Sector, str] = {
    Sector.CONSUMER_STAPLES: "/fr/cours-actions/194",
    Sector.CONSUMER_DISCRETIONARY: "/fr/cours-actions/195",
    Sector.ENERGY: "/fr/cours-actions/196",
    Sector.INDUSTRIALS: "/fr/cours-actions/197",
    Sector.FINANCIALS: "/fr/cours-actions/198",
    Sector.UTILITIES: "/fr/cours-actions/199",
    Sector.TELECOMS: "/fr/cours-actions/200",
}
EXPECTED_HEADER = ["Symbole", "Nom", "Volume", "Cours veille (FCFA)",
                   "Cours Ouverture (FCFA)", "Cours Clôture (FCFA)", "Variation (%)"]
SOURCE_ID = "brvm.org"
SOURCE_NAME = "BRVM — site officiel, pages « Cours des actions »"

_COUNTRY_SUFFIXES = [
    ("COTE D IVOIRE", Country.CI), ("BURKINA FASO", Country.BF), ("BENIN", Country.BJ),
    ("SENEGAL", Country.SN), ("MALI", Country.ML), ("NIGER", Country.NE),
    ("TOGO", Country.TG), ("GUINEE BISSAU", Country.GW),
]


@dataclass(frozen=True, slots=True)
class QuoteRow:
    symbol: str
    name: str
    volume: float | None
    previous_close: float | None
    open: float | None
    close: float | None
    change_pct: float | None


@dataclass(slots=True)
class BrvmSnapshot:
    session_date: date
    quotes: list[QuoteRow]
    indices: dict[str, float] = field(default_factory=dict)   # code ACPO -> valeur
    index_changes: dict[str, float] = field(default_factory=dict)   # code -> variation %
    market_stats: dict[str, float] = field(default_factory=dict)    # agrégats de séance (FCFA)
    sectors: dict[str, Sector] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def securities(self) -> list[Security]:
        """Référentiel déduit de l'instantané (statut « brut » : à valider)."""
        out = []
        for q in self.quotes:
            out.append(Security(symbol=q.symbol, name=q.name,
                                country=country_from_official_name(q.name),
                                sector=self.sectors.get(q.symbol),
                                status=ValidationStatus.RAW))
        return out

    def price_observations(self) -> list[PriceObservation]:
        """Cours de clôture de la séance. Les titres sans clôture sont ignorés (signalés)."""
        out = []
        for q in self.quotes:
            if q.close is None or q.close <= 0:
                self.warnings.append(f"{q.symbol} : pas de cours de clôture publié.")
                continue
            out.append(PriceObservation(
                symbol=q.symbol, obs_date=self.session_date, close=q.close, source_id=SOURCE_ID,
                status=ValidationStatus.RAW, open=q.open if q.open and q.open > 0 else None,
                volume=q.volume))
        return out


def _norm(text: str) -> str:
    t = text.replace("'", " ").replace("’", " ").replace("-", " ")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().upper()
    return " ".join(t.split())


def country_from_official_name(name: str) -> Country:
    """Pays lu dans le nom officiel publié par la BRVM (ex. « ORANGE COTE D'IVOIRE »)."""
    n = _norm(name)
    for suffix, country in _COUNTRY_SUFFIXES:
        if n.endswith(suffix) or f" {suffix} " in f" {n} ":
            return country
    raise DataValidationError(f"Pays introuvable dans le nom officiel « {name} ».")


def parse_quotes_page(html: bytes | str) -> tuple[date, list[QuoteRow]]:
    doc = lxml.html.fromstring(html)
    table = None
    for tb in doc.iter("table"):
        header = [" ".join(th.text_content().split()) for th in tb.iter("th")]
        if header and header[0] == "Symbole":
            if header != EXPECTED_HEADER:
                raise DataImportError(
                    f"Structure du tableau BRVM modifiée : en-tête {header}. "
                    "Le connecteur doit être mis à jour.")
            table = tb
            break
    if table is None:
        raise DataImportError("Tableau des cours introuvable sur la page BRVM.")
    stamp = doc.xpath("//*[contains(text(), 'mise à jour')]")
    if not stamp:
        raise DataImportError("Date de mise à jour introuvable sur la page BRVM.")
    session = parse_french_long_date(stamp[0].text_content())

    rows: list[QuoteRow] = []
    seen: set[str] = set()
    for tr in table.iter("tr"):
        cells = [" ".join(td.text_content().split()) for td in tr.iter("td")]
        if not cells:
            continue
        if len(cells) != len(EXPECTED_HEADER):
            raise DataImportError(f"Ligne BRVM inattendue ({len(cells)} colonnes) : {cells}")
        sym = cells[0].upper()
        if sym in seen:
            raise DataImportError(f"Symbole en double sur la page BRVM : {sym}")
        seen.add(sym)
        rows.append(QuoteRow(sym, cells[1], parse_number(cells[2]), parse_number(cells[3]),
                             parse_number(cells[4]), parse_number(cells[5]),
                             parse_number(cells[6])))
    if not rows:
        raise DataImportError("Aucune action trouvée sur la page BRVM.")
    return session, rows


_INDEX_CODES = {"BRVM-C": "BRVM-C", "BRVM-30": "BRVM-30", "BRVM-PRES": "BRVM-PRES"}


def parse_index_values(html: bytes | str) -> dict[str, float]:
    """Valeurs des indices publiées dans l'encadré « Activités du marché »."""
    doc = lxml.html.fromstring(html)
    out: dict[str, float] = {}
    for tr in doc.iter("tr"):
        cells = [" ".join(td.text_content().split()) for td in tr.iter("td")]
        if len(cells) >= 2 and cells[0] in _INDEX_CODES:
            value = parse_number(cells[1])
            if value is not None and value > 0:
                out[_INDEX_CODES[cells[0]]] = value
    return out


_MARKET_STATS = {
    "valeur des transactions": "VALEUR_TRANSACTIONS",
    "capitalisation actions": "CAPITALISATION_ACTIONS",
    "capitalisation des obligations": "CAPITALISATION_OBLIGATIONS",
}


def parse_market_activity(html: bytes | str) -> tuple[dict[str, float], dict[str, float]]:
    """Encadré « Activités du marché » : agrégats de séance et variations des indices (%)."""
    doc = lxml.html.fromstring(html)
    stats: dict[str, float] = {}
    changes: dict[str, float] = {}
    for tr in doc.iter("tr"):
        cells = [" ".join(td.text_content().split()) for td in tr.iter("td")]
        if len(cells) < 2:
            continue
        key = cells[0].strip().lower()
        if key in _MARKET_STATS:
            v = parse_number(cells[1])
            if v is not None:
                stats[_MARKET_STATS[key]] = v
        elif cells[0] in _INDEX_CODES and len(cells) >= 3:
            ch = parse_number(cells[2])
            if ch is not None:
                changes[_INDEX_CODES[cells[0]]] = ch
    return stats, changes


def parse_sector_page(html: bytes | str) -> list[str]:
    _, rows = parse_quotes_page(html)
    return [r.symbol for r in rows]


def fetch_snapshot(fetch: Fetcher | None = None) -> BrvmSnapshot:
    """Télécharge la page générale et les 7 pages sectorielles, puis les recoupe."""
    get = fetch or PoliteFetcher()
    main_page = get(BASE_URL + QUOTES_PATH)
    session, quotes = parse_quotes_page(main_page)
    stats, changes = parse_market_activity(main_page)
    snap = BrvmSnapshot(session, quotes, parse_index_values(main_page), changes, stats)
    for sector, path in SECTOR_PAGES.items():
        for sym in parse_sector_page(get(BASE_URL + path)):
            if sym in snap.sectors and snap.sectors[sym] is not sector:
                snap.warnings.append(f"{sym} apparaît dans deux secteurs.")
            snap.sectors[sym] = sector
    listed = {q.symbol for q in quotes}
    missing = sorted(listed - snap.sectors.keys())
    extra = sorted(snap.sectors.keys() - listed)
    if missing:
        snap.warnings.append(f"Titres sans secteur sur le site : {', '.join(missing)}.")
    if extra:
        snap.warnings.append(
            f"Titres sectoriels absents de la liste générale : {', '.join(extra)}.")
    return snap
