"""Convertit les bulletins extraits (JSONL) en fichier d'import ACPO (CSV et Excel).

Une ligne par titre et par séance où il a été coté (« NC » et « SP » sont omis :
aucun cours n'existe ce jour-là), plus une ligne par indice (BRVM-C, BRVM-30, BRVM-PRES).
"""
import csv, json, sys
from openpyxl import Workbook

src, out_csv, out_xlsx = sys.argv[1], sys.argv[2], sys.argv[3]
recs = sorted((json.loads(l) for l in open(src) if l.strip()), key=lambda r: r["date"])
header = ["symbole", "date", "cloture", "ouverture", "plus_haut", "plus_bas", "volume", "valeur", "source"]
rows = []
for rec in recs:
    if not rec.get("file"):
        continue
    for r in rec["rows"]:
        if r["susp"] or r["close"] is None:
            continue
        val = "" if r["val"] is None else int(r["val"])
        rows.append([r["s"], rec["date"], r["close"], r["open"], "", "", int(r["vol"]), val, rec["file"]])
    for code, v in sorted(rec.get("index", {}).items()):
        rows.append([code, rec["date"], v, "", "", "", "", "", rec["file"]])
with open(out_csv, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(header); w.writerows(rows)
wb = Workbook(); ws = wb.active; ws.title = "cours"; ws.append(header)
for r in rows: ws.append(r)
n = wb.create_sheet("source")
for line in (["Cours officiels de la BRVM — extraits des Bulletins Officiels de la Cote (BOC)"],
             ["Source : https://www.brvm.org/fr/bulletins-officiels-de-la-cote (colonne « source » : bulletin de chaque séance)"],
             ["cloture / ouverture / volume / valeur : colonnes Clôt., Ouv., Volume, Valeur du BOC (FCFA)"],
             ["valeur vide : valeur tronquée dans le PDF, non reprise (aucune donnée reconstituée)"],
             ["NC (non coté) et SP (suspendu) : aucune ligne ce jour-là"],
             ["BRVM-C, BRVM-30, BRVM-PRES : niveaux des indices publiés en page 1 du BOC"]):
    n.append(line)
wb.save(out_xlsx)
dates = [r["date"] for r in recs if r.get("file")]
print(len(rows), "lignes ;", len(dates), "séances ;", dates[0], "→", dates[-1],
      "; jours sans bulletin :", sum(1 for r in recs if not r.get("file")))
