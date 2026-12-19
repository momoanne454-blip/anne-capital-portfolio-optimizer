# Méthodologie des calculs (Phases 4 à 8)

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
| CVaR historique α | moyenne des k = (1 − α)·T plus fortes pertes (fraction pour la dernière) | Acerbi-Tasche ; identique à l'objectif de Rockafellar-Uryasev ; CVaR ≥ VaR |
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

# Optimisation de portefeuille (Phase 5)

Code : `src/acpo/optim/`. Tests de référence : `tests/reference/test_optim_reference.py`.

## Données d'entrée

- μ : rendements moyens historiques annualisés (Phase 4), ou a posteriori de Black-Litterman.
- Σ : covariance annualisée de l'estimateur choisi (Ledoit-Wolf par défaut), estimée sur les
  dates communes. Une matrice singulière ou mal conditionnée est **refusée**.
- Scénarios CVaR : rendements périodiques historiques communs à tous les titres.

## Méthodes

| Méthode | Problème | Résolution |
|---|---|---|
| Variance minimale | min w'Σw | QP convexe (Clarabel) |
| Markowitz — rendement cible | min w'Σw s.c. μ'w ≥ R* | QP convexe |
| Sharpe maximal | max (μ'w − Rf)/√(w'Σw) | Charnes-Cooper : min y'Σy s.c. (μ − Rf)'y = 1, Σy = κ ≥ 0, contraintes homogénéisées ; w = y/κ (exact) |
| Rendement maximal sous risque | max μ'w s.c. ‖Lᵀw‖ ≤ σ* (Σ = LLᵀ) | SOCP |
| CVaR minimale | min α + Σu/((1 − β)T), u ≥ −Rw − α, u ≥ 0 | LP de Rockafellar-Uryasev (HiGHS) |
| Black-Litterman | Π = δΣw_marché ; μ_BL = [(τΣ)⁻¹ + P'Ω⁻¹P]⁻¹[(τΣ)⁻¹Π + P'Ω⁻¹Q] ; Σ_BL = Σ + [(τΣ)⁻¹ + P'Ω⁻¹P]⁻¹ ; Ω = diag(PτΣP')·(1 − c)/c | formule fermée, puis Sharpe maximal |

## Contraintes

Somme = 100 % ; pondération maximale par titre ; pondération minimale **des titres détenus**
(semi-continue) ; nombre minimal/maximal de titres ; pondération maximale par secteur ; positions
courtes uniquement avec effet de levier explicite (exposition brute maximale) ; rendement cible ;
volatilité maximale. Contraintes BRVM de liquidité (paramètres de l'utilisateur, aucun par
défaut) : exclusion des titres peu échangés ; plafond w_i ≤ part × valeur moyenne échangée par
séance × délai ÷ capital.

Les contraintes de cardinalité et de pondération minimale imposent des variables binaires
(MIQP, solveur SCIP). Sans SCIP, une heuristique (relaxation, sélection, réoptimisation) est
appliquée et le résultat porte le statut « heuristique ». Le Sharpe maximal sous contraintes
entières est recherché sur une grille de 15 portefeuilles de la frontière : statut « heuristique ».

## Garanties

1. **Contraintes incompatibles** détectées avant résolution et expliquées en français (ex. « avec
   au plus 5 titres, la somme des pondérations maximales n'atteint que 75 % »). Après un échec,
   le rendement maximal et la volatilité minimale atteignables sont calculés pour expliquer un
   rendement cible ou une volatilité maximale hors de portée.
2. **Vérification a posteriori** de chaque contrainte sur la solution renvoyée.
3. **Recoupement** des problèmes continus de variance minimale avec SciPy (SLSQP).
4. **Statut** : « Optimal (vérifié) » uniquement si le solveur renvoie « optimal » **et** si
   toutes les vérifications passent. Sinon : précision insuffisante, contraintes non
   respectées, heuristique, non convergé ou irréalisable — l'allocation n'est alors jamais
   présentée comme optimale.

Références de validation : variance minimale et portefeuille tangent sans contrainte (formules
fermées Σ⁻¹1/1'Σ⁻¹1 et Σ⁻¹(μ − Rf)/1'Σ⁻¹(μ − Rf)), rendement cible (système KKT), cardinalité
(énumération exhaustive), CVaR (recherche sur grille fine), Black-Litterman (vue égale à
l'équilibre ⇒ a posteriori = équilibre).

## Allocation en actions

Nombre entier d'actions au dernier cours utilisable (arrondi inférieur puis affectation du
reliquat au titre le plus en retrait de sa cible), frais selon le barème saisi ; liquidités
restantes affichées.

## Limites

- Les moyennes historiques sont des estimateurs bruités ; l'optimiseur amplifie leurs erreurs
  (« maximisation des erreurs »). Les plafonds par titre et par secteur limitent cet effet.
- La CVaR historique ne contient que les crises observées dans l'historique.
- Black-Litterman dépend de τ, δ, des capitalisations et des vues : chaque paramètre doit être
  justifié dans l'application.


# Gestion des risques (Phase 6)

Le portefeuille analysé est un jeu de pondérations (somme = 100 %, contrôlée à 10⁻⁴ près),
saisi à la main ou repris de la dernière optimisation. Les rendements sont ceux de
l'Analyse quantitative (mêmes règles de trous, de statut et de fréquence).

## Hypothèse commune

Pondérations constantes : le portefeuille est supposé rééquilibré à chaque période. Les
rendements du portefeuille sont calculés sur les dates où tous les titres ont un rendement.

## VaR et CVaR (pertes positives, une période)

| Méthode | Formule |
|---|---|
| Historique | VaR = quantile empirique (interpolation linéaire) de −r ; CVaR = moyenne exacte des k = (1 − α)·T pires pertes (Acerbi-Tasche, fraction de la dernière incluse) |
| Normale | VaR = −(μ + σ·z), CVaR = −μ + σ·φ(z)/(1 − α), z = Φ⁻¹(1 − α) |
| Cornish-Fisher | z ajusté par l'asymétrie S et la kurtosis excédentaire K : z + (z² − 1)S/6 + (z³ − 3z)K/24 − (2z³ − 5z)S²/36 |

Sur h périodes, seules les méthodes paramétriques sont fournies (μ·h, σ·√h : rendements
supposés indépendants et identiquement distribués). Une VaR négative signifie que le seuil
défavorable reste un gain : l'interface affiche alors « Aucune perte ».

## Contributions et concentration

* Contribution marginale : (Σw)_i / σ ; contribution d'Euler : w_i·(Σw)_i / σ ; la somme
  des contributions vaut exactement σ (vérifié par les tests).
* Contribution à la CVaR historique : −w_i × rendement moyen du titre sur les k pires
  périodes du portefeuille ; la somme vaut la CVaR.
* HHI = Σw_i², nombre effectif de titres = 1/HHI ; idem par secteur.

## Liquidité (spécifique BRVM)

Jours de liquidation = montant détenu ÷ (taux de participation × valeur moyenne échangée par
séance). Un titre est « peu liquide » si ce délai dépasse le seuil choisi, ou si la part des
séances avec échanges est inférieure au minimum. Sans valeur échangée, le délai est
« n.d. » et un avertissement est affiché. Tous les paramètres sont saisis par l'analyste.

## Stress tests

| Scénario | Nature |
|---|---|
| Baisse uniforme | Hypothétique : même variation pour tous les titres |
| Choc sectoriel | Hypothétique : un secteur, aucune contagion |
| Krach de l'indice | Hypothétique : variation = bêta × choc de l'indice (bêta inconnu supposé égal à 1, signalé) |
| Pire période historique | Observé : pire rendement cumulé sur 1, 4 et 13 périodes consécutives |
| Sensibilité aux corrélations | ρ(λ) = (1 − λ)·ρ + λ pour λ = 0 ; 0,25 ; … ; 1, volatilités inchangées |

Les chocs hypothétiques sont des choix de l'analyste, pas des prévisions.

## Simulation Monte Carlo

Modèles : normal multivarié, Student multivarié (ν = 4 + 6/K borné à [3, 100], covariance
identique à l'historique), bootstrap des dates historiques, bootstrap par blocs. Graine fixée
dans Paramètres : même graine, mêmes résultats. Pondérations rééquilibrées à chaque période ;
rendements simulés bornés à −99,9 %. Résultats : éventail des quantiles (5, 25, 50, 75,
95 %), distribution à l'horizon, VaR et CVaR à 95 et 99 %, probabilité de perte.

## Limites

* Les estimations reposent sur un historique court et peu liquide : les cours figés
  sous-estiment la volatilité et les corrélations.
* Les bootstraps ne produisent aucun scénario plus grave que le pire observé ; la loi
  normale sous-estime les pertes extrêmes ; la moyenne historique est très incertaine.
* VaR et CVaR à 99 % sur moins de quelques centaines de périodes sont imprécises
  (avertissement affiché).


# Frontière efficiente (Phase 7)

* Borne gauche : portefeuille de variance minimale ; borne haute : rendement maximal
  atteignable sous les contraintes (problème linéaire).
* Grille de N rendements cibles R* (25 par défaut) ; pour chacun : min w'Σw s.c. μ'w ≥ R*
  et les contraintes de l'utilisateur (poids, ventes à découvert, secteurs). Le dernier
  point est placé à 10⁻⁶ de l'écart sous le maximum pour éviter un problème dégénéré.
* Chaque point passe par le moteur d'optimisation : vérification des contraintes et
  recoupement SciPy. Seuls les points « Optimal (vérifié) » forment la courbe ; les autres
  sont affichés à part et exclus.
* Rendement cible et volatilité maximale saisis par l'utilisateur sont ignorés pour tracer
  la courbe (ils désignent un point, pas la forme).
* Droite de marché des capitaux : Rf + (R_T − Rf)/σ_T × σ, tracée seulement si le
  portefeuille de Sharpe maximal est vérifié et sans contrainte entière.
* Portefeuilles placés avec les mêmes μ et Σ : le vôtre, l'équipondéré, la CVaR minimale.
  L'écart de volatilité à la frontière (à rendement égal, interpolation linéaire entre points
  efficients) mesure le risque évitable.
* Validation : comparaison à la frontière analytique de Merton (1972),
  σ²(R) = (A R² − 2B R + C)/(AC − B²), sur les points où aucune borne n'est active.

Limite : la frontière repose sur des rendements moyens historiques très incertains ; de
petites erreurs d'estimation déplacent fortement les portefeuilles de droite.


# Backtesting (Phase 8)

Stratégies : achat-conservation (équipondéré à la première date, jamais rééquilibré),
équipondéré rééquilibré, variance minimale, Sharpe maximal, Markowitz à rendement cible,
CVaR minimale. Les cours journaliers sont ramenés à la fréquence choisie (dernier cours de
la période).

| Exigence | Mise en œuvre |
|---|---|
| Séparation chronologique | Les `fenêtre` premières périodes servent d'entraînement ; le test commence ensuite |
| Fenêtres | Glissante (longueur fixe) ou croissante (toutes les données passées) |
| Biais d'anticipation | Décision à t avec les rendements de dates ≤ t ; appliquée au rendement t → t+1. Test automatique : modifier les cours après une date ne change aucune décision antérieure |
| Biais de survivance | Univers à chaque date = titres cotés selon le référentiel (introduction, radiation) et présents sur la période ; un titre qui sort de la cote est vendu au dernier cours connu |
| Titres non disponibles | Un titre sans cotation à t n'est ni acheté ni vendu : ligne figée, le reste est réalloué |
| Données manquantes | Cours reporté seulement entre la première et la dernière cotation (rendement nul, rattrapage à la cotation suivante) ; jamais avant l'introduction ni après la sortie |
| Coûts | Coût = taux global du barème × rotation Σ|w_cible − w_dérivé| × valeur ; achat initial compris |
| Allocations | Appliquées seulement si l'optimiseur les vérifie optimales ; sinon pondérations conservées et événement journalisé |
| Reproductibilité | Calcul déterministe (test automatique) |

Indicateurs : rendement total, rendement annualisé géométrique (1 + R)^(N/T) − 1, volatilité,
Sharpe, perte maximale, et face à l'indice (BRVM-C, BRVM-30 ou BRVM Prestige si leur
historique est en base) : écart de suivi, ratio d'information, bêta. La trésorerie n'est pas
rémunérée ; les dividendes ne sont inclus que si les cours importés sont ajustés.

Limites : un historique BRVM court laisse peu de périodes de test ; les cours figés des
titres peu liquides lissent la volatilité ; les coûts d'impact (écart achat-vente, profondeur
du carnet) ne sont pas modélisés.

## Phase 9 — Mes portefeuilles et tableau de bord

**Journal.** Chaque portefeuille est un journal d'opérations (dépôt, retrait, achat, vente,
dividende, frais) stocké dans `portfolio_txn` (schéma v3). Toute nouvelle opération, et toute
suppression, est rejouée sur le journal complet : une vente à découvert ou une trésorerie
négative est refusée. Les positions ne sont jamais stockées : elles sont recalculées.

**PRU.** Coût moyen pondéré, frais d'achat inclus. Une vente réalise
(prix × quantité − frais) − PRU × quantité ; le PRU des titres restants est inchangé.

**Valorisation.** Dernier cours de la base à la date du jour. Une ligne sans cours est
valorisée au coût et signalée ; un cours de plus de 10 jours est signalé.

**Dividendes.** Droit = quantité détenue la veille de la date de détachement × dividende par
action (net si publié, sinon brut, indiqué). Ils ne sont enregistrés au journal que sur
action de l'utilisateur.

**Trois performances distinctes.**
- *Performance de marché (TWR)* : produit des rendements quotidiens
  r(t) = (V(t) − F(t)) / V(t−1) − 1, les flux externes F étant comptés en fin de journée. Indépendante des dépôts et retraits. Annualisée
  seulement au-delà de 30 jours : (1 + TWR)^(365/jours) − 1.
- *Rendement des capitaux (TRI)* : taux annuel r tel que Σ F_i (1 + r)^(−t_i/365) = 0, flux
  externes signés et valeur finale (Brent). Dépend du calendrier des versements.
- *Effet des flux* = TRI − TWR annualisés : gain ou perte dû au moment des versements.
- *Performance totale* = (valeur − apports nets) / apports nets.

**Risque au tableau de bord.** Volatilité et VaR historique 95 % (une séance) calculées sur
les rendements quotidiens de l'indice TWR, donc hors effets des flux. Le nombre de périodes
par an est mesuré (rendements observés / années écoulées), pas supposé. Minimum 20
rendements. Le ratio de Sharpe n'est affiché que si le taux sans risque est documenté.

**Rééquilibrage.** Ordres en actions entières : ventes d'abord, puis achats sans découvert,
frais selon le barème des Paramètres. Les titres sans cours ne sont pas touchés et la cible
est renormalisée sur les titres cotés. Les ordres sont une proposition, jamais enregistrés
automatiquement.

**Simulation de versements.** Investissement initial puis versements tous les k mois, sur
les cours historiques, comparant trois politiques : aucun rééquilibrage, rééquilibrage à
chaque versement, rééquilibrage par seuil d'écart. Frais déduits ; dividendes inclus
seulement si les cours sont ajustés. Ce n'est pas une prévision.

## Phase 10 — Rapports PDF et Excel

**Principe.** Le rapport n'invente ni ne saisit aucun chiffre : `services/report_service.py`
réexécute les moteurs de risque et de frontière efficiente sur l'allocation choisie (dernière
optimisation, positions d'un portefeuille — trésorerie exclue et poids renormalisés — ou
allocation cible) et assemble un contenu neutre (`ReportBundle`). `reporting/pdf.py`
(ReportLab) et `reporting/excel.py` (OpenPyXL) ne font que le présenter.

**Contenu.** Présentation, synthèse des indicateurs, recommandations quantitatives,
allocation (poids, montants, bêtas, contributions au risque), analyse sectorielle, VaR/CVaR à
95 % et 99 % (historique, normale, Cornish-Fisher, une période et horizon), contributions au
risque, performance simulée et replis, stress tests, sensibilité aux corrélations, matrice
de corrélation, frontière efficiente (points vérifiés uniquement), méthodologie, données
utilisées, hypothèses et limites des modèles.

**Recommandations quantitatives.** Règles explicites, chacune affichée avec son seuil :
écart à la frontière > 0,5 point de volatilité ; nombre effectif de titres (1/HHI) < 5 ;
ligne > 25 % ; secteur > 40 % ; part du risque > 1,5 × poids (et > 15 %) ; CVaR historique
> 1,2 × CVaR normale (queues épaisses) ; pire scénario de stress ; historique plus court que
250 séances, 104 semaines ou 36 mois ; taux sans risque non documenté. Ce sont des constats,
pas des conseils en investissement personnalisés.

**Excel.** Valeurs numériques réelles (pas de texte) avec formats français, totaux par
formules, échelle de couleurs sur les corrélations, série des rendements utilisés.

**Marquage.** En mode démonstration, le PDF porte un filigrane « DÉMONSTRATION — données
fictives » sur chaque page, la mention figure en tête de chaque feuille Excel et le nom des
fichiers se termine par `_DEMO`. Les graphiques des rapports utilisent une charte claire
isolée du thème sombre de l'interface.
