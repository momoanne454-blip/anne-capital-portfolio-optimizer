# ANNE CAPITAL PORTFOLIO OPTIMIZER (ACPO)

Logiciel professionnel de gestion quantitative et d'optimisation de portefeuilles
pour la **BRVM** (UEMOA). Propriété de **ANNE CAPITAL ADVISORY**.

- Architecture et plan d'exécution : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- Langue : français · Devise : FCFA (XOF) · Cible : Windows 10/11

## Aperçu (version de développement)

| Tableau de bord | Univers BRVM |
|---|---|
| ![Tableau de bord](docs/captures/01_tableau_de_bord.png) | ![Univers BRVM](docs/captures/02_univers_brvm.png) |

Exécutable Windows : voir [`packaging/LISEZMOI.md`](packaging/LISEZMOI.md).

## Installation (développement)

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev,mip]"      # Windows : .venv\Scripts\pip
python -m acpo --check-env                  # diagnostic des dépendances et solveurs
```

## Tests et qualité

```bash
pytest                     # tests unitaires, d'intégration et de référence
ruff check src tests       # style
mypy                       # typage strict
```

## Principes non négociables

1. Aucune donnée de marché inventée : chaque observation a une date, une source et un statut.
2. Aucun paramètre financier arbitraire (taux sans risque, frais) : à saisir avec sa source.
3. Une allocation n'est déclarée « optimale » que si le solveur a convergé **et** si toutes les
   contraintes sont vérifiées a posteriori.
4. Les données de démonstration vivent dans une base séparée, marquée DÉMO partout.
