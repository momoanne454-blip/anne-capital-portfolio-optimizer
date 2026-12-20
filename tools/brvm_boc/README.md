# Historique réel des cours BRVM à partir des bulletins officiels

La BRVM publie chaque séance un **Bulletin Officiel de la Cote** (BOC) en PDF :
<https://www.brvm.org/fr/bulletins-officiels-de-la-cote>. Ces outils en extraient un
historique importable dans ACPO (« Données de marché » › Importer).

| Fichier | Rôle |
|---|---|
| `boc_parse.py` | Lit un BOC : clôture, ouverture, volume, valeur de chaque action ; niveaux BRVM-C, BRVM-30, BRVM-PRES. Contrôle chaque ligne (clôture = cours précédent × (1 + variation publiée)). |
| `fetch.py` | Télécharge les BOC d'une période, un toutes les 10 s (`Crawl-delay` de brvm.org), et écrit un JSONL. |
| `to_csv.py` | Convertit le JSONL en fichier d'import ACPO (CSV et Excel), avec l'URL du bulletin source sur chaque ligne. |

```bash
python tools/brvm_boc/fetch.py boc.jsonl 2026-01-02 2026-12-18     # environ 25 s par séance
python tools/brvm_boc/to_csv.py boc.jsonl historique.csv historique.xlsx
```

Règles (aucune donnée inventée) :
- « NC » (non coté) et « SP » (suspendu) : pas de ligne ce jour-là ;
- valeur échangée tronquée dans le PDF (incohérente avec volume × cours) : laissée vide ;
- ligne dont la clôture ne correspond pas à la variation publiée : rejetée.

Dépendance : `pypdf`.
