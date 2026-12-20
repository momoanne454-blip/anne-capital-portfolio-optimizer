"""Lecture du Bulletin Officiel de la Cote (BOC) de la BRVM, publié en PDF sur brvm.org.

Extrait, pour chaque action cotée : cours précédent, ouverture, clôture, variation,
volume et valeur échangés ; et le niveau des indices BRVM Composite, BRVM 30, Prestige.
Chaque ligne est contrôlée : la clôture doit correspondre au cours précédent et à la
variation publiés (à l'arrondi près), sinon elle est rejetée.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pypdf import PdfReader

SECTORS = {"CB", "CD", "ENE", "FIN", "IND", "SPU", "TEL"}
ROW = re.compile(r"^\s*(?:(CB|CD|ENE|FIN|IND|SPU|TEL)\s+)?([A-Z]{3,6})\s{2,}(.*\S)\s*$")
NUM = re.compile(r"^-?\d{1,3}(?: \d{3})*(?:,\d+)?$")


def num(tok: str) -> float:
    return float(tok.replace("\u00a0", " ").replace(" ", "").replace(",", "."))


@dataclass
class Row:
    symbol: str
    prev: float
    open: float | None
    close: float | None
    change_pct: float
    volume: float
    value: float
    suspended: bool


def parse_rows(text: str) -> tuple[list[Row], list[str]]:
    rows: list[Row] = []
    rejected: list[str] = []
    for line in text.splitlines():
        m = ROW.match(line)
        if not m:
            continue
        sym = m.group(2)
        toks = [t.strip() for t in re.split(r"\s{2,}", m.group(3)) if t.strip()]
        pct = [i for i, t in enumerate(toks) if t.endswith("%")]
        if not pct or pct[0] < 3:
            continue
        i = pct[0]
        prev_t, open_t, close_t = toks[i - 3], toks[i - 2], toks[i - 1]
        if not NUM.match(prev_t):
            continue
        try:
            change = num(toks[i].rstrip("%").strip())
        except ValueError:
            continue
        after = []
        for t in toks[i + 1:]:
            if t.endswith("%"):
                break
            if NUM.match(t):
                after.append(num(t))
        susp = open_t == "SP" or close_t == "SP"
        if susp:
            rows.append(Row(sym, num(prev_t), None, None, change, 0.0, 0.0, True))
            continue
        if not (NUM.match(open_t) and NUM.match(close_t)):
            continue
        prev, op, cl = num(prev_t), num(open_t), num(close_t)
        vol, val = (after[0], after[1]) if len(after) >= 3 else (0.0, 0.0)
        # Contrôle de cohérence : variation publiée ≈ clôture / précédent − 1
        if prev > 0 and abs((cl / prev - 1) * 100 - change) > 0.06:
            rejected.append(f"{sym}: clôture {cl} incohérente avec {prev} et {change} %")
            continue
        rows.append(Row(sym, prev, op, cl, change, vol, val, False))
    return rows, rejected


INDEX = {"BRVM-C": r"BRVM COMPOSITE\s+(\d[\d ]*,\d+)", "BRVM-30": r"BRVM 30\s+(\d[\d ]*,\d+)",
         "BRVM-PRES": r"BRVM PRESTIGE\s+(\d[\d ]*,\d+)"}


def parse_pdf(path: str) -> tuple[list[Row], dict[str, float], list[str]]:
    reader = PdfReader(path)
    first = reader.pages[0].extract_text() or ""
    idx = {k: num(m.group(1)) for k, rx in INDEX.items() if (m := re.search(rx, first))}
    rows: list[Row] = []
    rejected: list[str] = []
    for page in reader.pages[1:8]:
        t = page.extract_text(extraction_mode="layout") or ""
        if "Symbole" not in t and "Sect." not in t and not any(f" {s} " in t for s in SECTORS):
            continue
        r, rej = parse_rows(t.split("TOTAL - MARCHE DES ACTIONS")[0])
        rows += r
        rejected += rej
        if "TOTAL - MARCHE DES ACTIONS" in t:
            break
    seen: dict[str, Row] = {}
    for r in rows:
        seen.setdefault(r.symbol, r)
    return list(seen.values()), idx, rejected


if __name__ == "__main__":
    import sys
    rows, idx, rej = parse_pdf(sys.argv[1])
    print(len(rows), "titres ;", idx)
    for r in rows: print(r)
    print("rejets :", rej)


def plausible_value(r: Row) -> float | None:
    """Valeur échangée publiée, si elle est cohérente avec volume × cours.

    Dans le PDF, une valeur trop longue pour sa colonne est tronquée (ex. SNTS :
    « 1 645 341 » pour 415 652 titres à 4 000 FCFA). On la rejette alors plutôt
    que de la corriger : aucune donnée n'est inventée.
    """
    if not r.volume or r.close is None:
        return 0.0 if not r.volume else None
    lo, hi = min(r.prev, r.close) * 0.85, max(r.prev, r.close, r.open or 0) * 1.15
    return r.value if lo * r.volume <= r.value <= hi * r.volume else None
