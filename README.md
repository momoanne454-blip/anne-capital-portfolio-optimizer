# ANNE CAPITAL PORTFOLIO OPTIMIZER (ACPO)

Logiciel professionnel de gestion quantitative et d'optimisation de portefeuilles
pour la **BRVM** (UEMOA). Propriété de **ANNE CAPITAL ADVISORY**.

- Architecture et plan d'exécution : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- Langue : français · Devise : FCFA (XOF) · Cible : Windows 10/11

## Aperçu (version de développement)

| Tableau de bord | Univers BRVM |
|---|---|
| ![Tableau de bord](docs/captures/01_tableau_de_bord.png) | ![Univers BRVM](docs/captures/02_univers_brvm.png) |

| Analyse quantitative (DÉMO) | Matrice de corrélation (DÉMO) |
|---|---|
| ![Analyse](docs/captures/06_analyse_quantitative_DEMO.png) | ![Corrélation](docs/captures/08_matrice_correlation_DEMO.png) |

| Optimisation (DÉMO) | Comparaison des méthodes (DÉMO) |
|---|---|
| ![Optimisation](docs/captures/10_optimisation_resultat_DEMO.png) | ![Comparaison](docs/captures/12_comparaison_methodes_DEMO.png) |

| Gestion des risques (DÉMO) | Contributions au risque (DÉMO) |
|---|---|
| ![Risques](docs/captures/13_gestion_risques_DEMO.png) | ![Contributions](docs/captures/14_contributions_risque_DEMO.png) |

| Liquidité et stress tests (DÉMO) | Simulation Monte Carlo (DÉMO) |
|---|---|
| ![Stress](docs/captures/15_liquidite_stress_DEMO.png) | ![Monte Carlo](docs/captures/16_monte_carlo_DEMO.png) |

| Frontière efficiente (DÉMO) | Composition le long de la frontière (DÉMO) |
|---|---|
| ![Frontière](docs/captures/17_frontiere_efficiente_DEMO.png) | ![Transition](docs/captures/18_frontiere_composition_DEMO.png) |

| Backtesting (DÉMO) | Tableau de bord — portefeuille (DÉMO) |
|---|---|
| ![Backtesting](docs/captures/19_backtesting_DEMO.png) | ![Tableau de bord — portefeuille](docs/captures/20_tableau_de_bord_portefeuille_DEMO.png) |
| ![Mes portefeuilles](docs/captures/21_mes_portefeuilles_DEMO.png) | ![Simulation](docs/captures/22_simulation_versements_DEMO.png) |
| ![Rapports financiers](docs/captures/23_rapports_financiers_DEMO.png) | ![Rapport PDF](docs/captures/24_rapport_pdf_page2_DEMO.png) |

Les captures marquées DÉMO utilisent le jeu de données fictif du mode démonstration
(Paramètres → Mode de fonctionnement), faute d'historiques réels en ligne.

## Avancement

| Phase | État |
|---|---|
| 1. Architecture · 2. Base et référentiel · 3. Import et nettoyage | Terminées |
| 4. Calculs statistiques et financiers (+ vues Analyse et Corrélation) | Terminée |
| 5. Moteur d'optimisation (+ vue Optimisation) | Terminée |
| 6. Gestion des risques (+ vues Risques et Monte Carlo) | Terminée |
| 7. Frontière efficiente (+ vue interactive) | Terminée |
| 8. Backtesting (+ vue) | Terminée |
| 9. Interface complète (+ Mes portefeuilles) | Terminée (13 vues sur 13) |
| 10. Rapports PDF et Excel (+ vue Rapports financiers) | Terminée |
| 11. Tests, corrections et validation (+ autotest intégré) | Terminée — voir [`docs/VALIDATION.md`](docs/VALIDATION.md) |
| 12. Exécutable et installateur Windows (version 1.0.2) | Terminée — voir [`packaging/LISEZMOI.md`](packaging/LISEZMOI.md) |
| Audit de sécurité | 5 failles corrigées — voir [`docs/SECURITE.md`](docs/SECURITE.md) |

Guide d'utilisation : [`GUIDE_UTILISATEUR.md`](src/acpo/resources/docs/GUIDE_UTILISATEUR.md) (également en PDF dans l'application : Paramètres → Aide).

Méthodologie des calculs : [`docs/METHODOLOGIE.md`](docs/METHODOLOGIE.md).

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
