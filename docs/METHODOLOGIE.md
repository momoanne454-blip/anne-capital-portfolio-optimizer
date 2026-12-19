# Méthodologie des calculs (Phase 4)

Toutes les formules sont implémentées dans `src/acpo/quant/` et vérifiées par
`tests/unit/test_quant.py` sur des valeurs calculées à la main ou par des
bibliothèques de référence (NumPy, SciPy, scikit-learn).

## Données utilisées

- Seuls les cours au statut **validé**, **corrigé** ou **estimé** entrent dans les calculs ;
  la part de cours estimés est signalée titre par titre.
- Aucun cours manquant n'est reporté : un rendement n'est calculé qu'entre deux cours
  consécutifs disponibles.
- Fréquence conseillée : **hebdomadaire** (dernier cours de la semaine). Elle atténue l'effet
  des cours figés des titres peu échangés sur la volatilité et les corrélations.
- Un titre est exclu (motif affiché) s'il a moins de `min_observations` rendements (52 par
  défaut) ou plus de 20 % de périodes sans rendement calculable.

## Formules

| Indicateur | Formule | Remarque |
|---|---|---|
| Rendement simple | R(t) = P(t)/P(t−1) − 1 | |
| Rendement logarithmique | r(t) = ln[P(t)/P(t−1)] | |
| Rendement annualisé | moyenne(R) × N | moyenne arithmétique, conforme au cahier des charges |
| Volatilité annualisée | écart-type(R) × √N | écart-type d'échantillon (n − 1) |
| N | 52 (hebdo), 12 (mensuel) ; en journalier : séances par an **mesurées** sur le calendrier observé | jamais 252 par hypothèse |
| Ratio de Sharpe | (moyenne × N − Rf) / (σ × √N) | non calculé sans taux sans risque daté et sourcé |
| Ratio de Sortino | (moyenne × N − Rf) / DD, DD = √moyenne[min(R − Rf/N, 0)²] × √N | semi-écart sur toutes les périodes |
| Bêta | Cov(Ri, Rm) / Var(Rm) | sur les dates communes avec l'indice |
| Alpha de Jensen | MCO : Ri − Rf/N = α + β(Rm − Rf/N) + ε ; alpha annuel = α × N | t de Student et p-value fournis |
| Maximum drawdown | min(V/max(V) − 1), V = Π(1 + R), valeur initiale 1 | |
| VaR historique α | −quantile empirique (1 − α) des rendements | perte positive, sur une période |
| CVaR historique α | −moyenne des rendements ≤ quantile (1 − α) | CVaR ≥ VaR |
| Skewness | G1 (Fisher-Pearson ajusté) | |
| Kurtosis | G2, excès (0 pour une loi normale) | |

## Matrice de variance-covariance

- Estimée sur les **dates communes à tous les titres** (toujours semi-définie positive).
- Estimateurs : échantillon, **Ledoit-Wolf** (défaut) et OAS. Ledoit-Wolf et OAS
  (scikit-learn) sont ramenés à l'échelle non biaisée (× n/(n − 1)).
- Diagnostics : conditionnement κ = λmax/λmin, plus petite valeur propre, ratio
  observations/titres. Matrice singulière (λmin ≤ 0) ou κ ≥ 10¹⁰ : refusée pour
  l'optimisation ; κ ≥ 10⁶ : avertissement.
- La corrélation « par paires » (dates différentes pour chaque couple) n'est affichée qu'à
  titre descriptif et n'est jamais transmise à l'optimiseur.

## Limites

- Les moyennes historiques sont des estimateurs très bruités du rendement futur.
- VaR/CVaR à 99 % sur moins de 100 observations : queue estimée sur très peu de points
  (signalé).
- Sans ajustement des cours pour dividendes, la performance est une performance de prix.
- Les seuils qualitatifs de l'interprétation automatique (ex. volatilité « élevée » > 30 %)
  sont des repères usuels, indiqués dans le texte, pas des normes.
