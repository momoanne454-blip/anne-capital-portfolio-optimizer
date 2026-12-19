# Dossier de validation — ACPO (Phase 11)

Ce document indique, pour chaque exigence de qualité du cahier des charges (§16 et §17),
comment elle est vérifiée et où se trouve le test. Toute la suite est rejouée
automatiquement à chaque envoi sur GitHub : Linux et Windows, Python 3.11 et 3.13.

## Résultats au moment de la validation

| Élément | Résultat |
|---|---|
| Tests automatisés | **349 réussis**, 0 échec : 193 unitaires, 40 d'intégration, 20 de référence et 96 de validation |
| Couverture du code | 89 % des lignes (les modules de calcul sont presque tous au-dessus de 90 %) |
| Typage statique (mypy strict) | Aucune erreur (110 fichiers) |
| Analyse statique (ruff) | Aucune erreur |
| Autotest intégré (`--self-test`) | 9/9 contrôles réussis sous Linux ; exécuté par l'exécutable Windows à chaque construction |

## Matrice de traçabilité

| Exigence | Méthode de vérification | Tests |
|---|---|---|
| Exactitude des rendements simples et logarithmiques | Comparaison avec les formules P(t)/P(t−1) − 1 et ln(P(t)/P(t−1)) calculées à part | `validation/test_independent.py::test_returns_match_manual_formulas`, `unit/test_quant.py` |
| Exactitude de la volatilité et de l'annualisation | Écart-type × √N comparé à NumPy ; N mesuré sur les données | `test_ledoit_wolf_matches_sklearn`, `unit/test_quant.py` |
| Exactitude de la matrice de covariance | Matrice d'échantillon comparée à `numpy.cov` ; Ledoit-Wolf comparé à scikit-learn (même coefficient de rétrécissement, échelle n−1 documentée) ; 8 jeux aléatoires | `test_ledoit_wolf_matches_sklearn` |
| Somme des pondérations et respect des contraintes | Vérifiés pour chaque solution : somme = 1, bornes, plafonds sectoriels, nombre de titres | `test_independent.py` (optimisation), `reference/test_optim_reference.py`, `validation/test_end_to_end.py` |
| Optimiseur comparé à des solutions de référence | Formules fermées (variance minimale, portefeuille tangent, conditions KKT), frontière de Merton, puis SciPy SLSQP sur 8 problèmes aléatoires par méthode, `scipy.linprog` pour la CVaR (Rockafellar–Uryasev), énumération exhaustive des sous-ensembles pour le nombre de titres (solveur entier SCIP) | `reference/*`, `test_min_variance_long_only_capped_vs_scipy`, `test_max_sharpe_long_only_vs_scipy`, `test_target_return_and_max_vol_vs_scipy`, `test_min_cvar_vs_linprog`, `test_mip_sector_and_cardinality_vs_enumeration` |
| Jamais d'allocation « optimale » sans convergence ni contraintes vérifiées | Les contraintes incompatibles sont expliquées ; Sharpe avec nombre de titres limité (grille) signalé « heuristique » | `test_incompatible_constraints_are_explained`, `test_max_sharpe_with_cardinality_is_never_called_optimal`, `unit/test_optim_extras.py` |
| Cohérence du ratio de Sharpe | (Rp − Rf)/σp recalculé ; Sharpe absent si le taux sans risque n'est pas documenté | `integration/test_reports.py`, `unit/test_quant.py` |
| Exactitude des mesures de risque | VaR historique = quantile ; CVaR = moyenne exacte de la queue ; VaR normale comparée à `scipy.stats.norm` ; CVaR normale comparée à 2 millions de tirages ; perte maximale comparée à un calcul par force brute ; contributions au risque dont la somme vaut σp et dérivée numérique | `test_var_cvar_definitions`, `test_max_drawdown_brute_force`, `test_risk_contributions_sum_to_volatility`, `unit/test_risk.py` |
| Reproductibilité du backtesting | Deux exécutions donnent des résultats identiques ; modifier les cours futurs ne change aucune décision passée (pas de biais d'anticipation) ; titres non cotés exclus (pas de biais de survivance) | `unit/test_backtest.py`, `test_end_to_end.py`, autotest |
| Validation des fichiers importés et protection contre les fichiers Excel malformés | Fichiers vides, binaires, tronqués, aléatoires, avec macros, bombe de décompression, encodage inattendu, mauvais en-têtes ; 20 fichiers CSV aléatoires importés jusqu'à la base : aucune exception non prévue, aucune valeur invalide stockée | `validation/test_robustness.py`, `unit/test_importers.py`, `unit/test_validation.py` |
| Sauvegarde et restauration de la base | Sauvegarde vérifiée, restauration à l'identique, état précédent conservé, sauvegarde corrompue ou de démonstration refusée | `unit/test_backup.py`, `test_end_to_end.py` |
| Séparation stricte des couches | Les modules de calcul ne peuvent importer ni Qt, ni SQLite, ni l'interface | `unit/test_architecture.py` |
| Données de démonstration séparées des données réelles | Mode inscrit dans la base, mélange refusé ; filigrane sur les rapports | `unit/test_db.py`, `integration/test_reports.py` |
| Chaîne complète en conditions réelles | Mode production : import CSV validé, analyse, optimisation, risque, frontière, backtesting, portefeuille, rapports PDF/Excel, puis sauvegarde et restauration | `validation/test_end_to_end.py` |
| Interface | Les 13 écrans s'affichent ; un rapport est généré depuis l'écran ; l'autotest est lancé depuis Paramètres | `integration/test_gui.py`, `integration/test_workers.py` |

## Défauts trouvés et corrigés pendant la validation

1. **Résultats de tâches de fond perdus.** Le ramasse-miettes pouvait détruire une tâche
   avant que son résultat n'arrive à l'interface, et l'écran restait alors bloqué sur
   « en cours ». Les tâches sont maintenant conservées jusqu'à la livraison du résultat.
   Test de non-régression : 40 tâches avec ramasse-miettes forcé.
2. **Perte maximale sur une série sans dates.** Le calcul échouait au lieu de renvoyer le
   niveau de perte. Corrigé ; le résultat est comparé à un calcul par force brute.

## Autotest intégré

`ACPO.exe --self-test --report autotest.txt` (ou le bouton « Lancer l'autotest » dans
Paramètres) exécute toute la chaîne dans un dossier temporaire, sur les données de
démonstration : solveurs, formule fermée, optimisations sous contraintes, frontière,
Monte Carlo reproductible, rapports PDF et Excel, backtesting reproductible et sauvegarde.
Les données de l'utilisateur ne sont ni lues ni modifiées. La construction Windows échoue
si l'un des contrôles échoue.

## Limites de la validation

- **Pas d'historique BRVM réel dans la suite.** Faute d'historiques de cours réels en ligne
  (brvm.org ne publie que la dernière séance), les calculs sont validés sur des données
  synthétiques contrôlées et sur des pages brvm.org enregistrées. Il faudra refaire une
  validation sur un historique réel fourni par ANNE CAPITAL ADVISORY.
- **Problèmes en nombres entiers.** Le nombre minimal ou maximal de titres et le poids
  minimal par titre dépendent du solveur SCIP. Sans SCIP, le résultat est signalé
  « heuristique ».
- **Écrans.** Les tests d'interface vérifient le fonctionnement des écrans, pas leur rendu
  visuel. Le rendu est contrôlé par des captures d'écran à chaque phase.
