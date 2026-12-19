# ANNE CAPITAL PORTFOLIO OPTIMIZER (ACPO)
## Analyse architecturale et plan d'exécution technique

Propriétaire : ANNE CAPITAL ADVISORY · Marché : BRVM (UEMOA) · Devise : FCFA (XOF) · Cible : Windows 10/11
Version du document : 0.1 (19/12/2026)

---

## 1. Analyse du problème : les contraintes propres à la BRVM

Avant toute ligne de code, il faut traiter cinq réalités de la BRVM. Si on les ignore, les modèles classiques (pensés pour des marchés liquides) donnent des résultats faux.

| Réalité du marché | Conséquence quantitative | Réponse dans ACPO |
|---|---|---|
| **Liquidité faible et hétérogène** : beaucoup de titres ne s'échangent pas tous les jours | Cours « figés », rendements nuls artificiels, volatilité **sous-estimée**, corrélations biaisées vers 0, autocorrélation des rendements | Indicateurs de liquidité (taux de jours sans transaction, ratio de rendements nuls, ratio d'Amihud, volume moyen) ; signalement des titres illiquides ; option de calcul en fréquence hebdomadaire ou mensuelle ; bêta de Dimson (avec retards) ; contrainte de pondération liée à la liquidité |
| **Limites de variation journalière** (seuil réglementaire) | Les chocs sont étalés sur plusieurs séances, ce qui fausse la VaR journalière | Seuil paramétrable ; détection des séances bloquées au seuil ; mise en garde affichée sur la VaR à 1 jour |
| **Historiques courts ou hétérogènes** (introductions récentes, suspensions) | Matrice de covariance mal estimée, voire non semi-définie positive en mode « paires » | Shrinkage (Ledoit-Wolf, OAS, corrélation constante) ; contrôle du conditionnement ; projection sur la matrice SDP la plus proche (Higham) ; nombre minimal d'observations communes paramétrable |
| **Opérations sur titres** (fractionnements, dividendes, regroupements) | Faux krachs ou fausses hausses dans les séries brutes | Table des opérations sur titres ; facteurs d'ajustement ; séries « brutes », « ajustées » et « rentabilité totale » (dividendes réinvestis) distinctes |
| **Accès aux données** : pas d'API publique officielle gratuite et documentée | Impossible de garantir une alimentation automatique | **Import fichier (Excel/CSV) comme mode principal**, saisie manuelle, connecteurs externes sous forme de modules optionnels activés seulement si l'accès est autorisé et testé |

**Principe directeur : aucune donnée de marché n'est inventée.** Le référentiel livré contient seulement des métadonnées descriptives (raison sociale, symbole, pays, secteur), au statut « à valider » tant qu'elles n'ont pas été vérifiées par rapport à la liste officielle. Les cours, volumes, dividendes et capitalisations viennent exclusivement d'imports traçables. Les données fictives n'existent que dans une **base de démonstration séparée**, marquée DÉMO dans l'interface et dans chaque rapport.

---

## 2. Architecture logicielle

### 2.1 Vue en couches

```
┌──────────────────────────────────────────────────────────────────┐
│ UI (PySide6)  vues · widgets · thème · graphiques Plotly (WebEngine) │
├──────────────────────────────────────────────────────────────────┤
│ Services applicatifs (orchestration, workers QThread, cache)      │
├────────────┬────────────┬────────────┬───────────┬───────────────┤
│ quant      │ optim      │ risk       │ backtest  │ portfolio     │
│ (stats,    │ (solveurs, │ (VaR, MC,  │ (moteur,  │ (transactions,│
│ covariance)│ frontière) │ stress)    │ stratégies)│ performance) │
├────────────┴────────────┴────────────┴───────────┴───────────────┤
│ data : import · validation · nettoyage · OST · fréquences         │
├──────────────────────────────────────────────────────────────────┤
│ persistence : SQLite (repositories, migrations, sauvegarde)       │
├──────────────────────────────────────────────────────────────────┤
│ reporting : PDF (ReportLab + Matplotlib) · Excel (OpenPyXL)       │
└──────────────────────────────────────────────────────────────────┘
          core : modèles de domaine, énumérations, erreurs, config
```

Règles strictes :
- Les modules de calcul (`quant`, `optim`, `risk`, `backtest`) **n'importent jamais** Qt ni la base de données. Ils reçoivent des `pandas`/`numpy` et renvoient des objets résultat typés. On peut donc les tester, les réutiliser et plus tard les exposer derrière une API serveur.
- L'interface n'appelle jamais SQLite directement : elle passe par la couche services.
- Tout résultat de calcul porte ses **métadonnées de provenance** : période, fréquence, nombre d'observations, titres exclus et pourquoi, paramètres, version du logiciel.

### 2.2 Arborescence

```
acpo/
├── pyproject.toml              # dépendances, outils (pytest, ruff, mypy)
├── src/acpo/
│   ├── __main__.py             # point d'entrée
│   ├── core/
│   │   ├── models.py           # dataclasses : Security, PriceObs, Dividend, CorporateAction, Portfolio, Transaction…
│   │   ├── enums.py            # Frequency, ReturnType, ValidationStatus, SolverStatus, Sector…
│   │   ├── errors.py           # hiérarchie d'exceptions métier
│   │   ├── config.py           # paramètres utilisateur (taux sans risque, coûts, seuils…)
│   │   └── logging_setup.py    # journal rotatif
│   ├── persistence/
│   │   ├── db.py               # connexion SQLite (WAL, clés étrangères)
│   │   ├── schema.sql
│   │   ├── migrations.py       # versionnement par PRAGMA user_version
│   │   ├── repositories/       # securities, prices, dividends, portfolios, transactions, runs…
│   │   └── backup.py           # sauvegarde / restauration (API backup SQLite + contrôle d'intégrité)
│   ├── data/
│   │   ├── importers/          # excel.py, csv.py, template.py (modèles d'import), manual.py
│   │   ├── connectors/         # base.py (interface) + connecteurs optionnels
│   │   ├── validation.py       # schéma, types, dates, doublons, cours ≤ 0, cohérence volume/valeur
│   │   ├── cleaning.py         # valeurs aberrantes (MAD robuste, filtre des sauts aller-retour), valeurs manquantes
│   │   ├── corporate_actions.py# facteurs d'ajustement, série de rentabilité totale
│   │   ├── calendar.py         # calendrier de cotation observé
│   │   ├── frequency.py        # passage J → S → M (dernier cours de période, règles de couverture)
│   │   └── liquidity.py        # jours sans transaction, Amihud, volume moyen quotidien (ADV)
│   ├── quant/
│   │   ├── returns.py          # rendements simples / log, annualisation dépendante de la fréquence
│   │   ├── stats.py            # moments, skewness, kurtosis (en excès), tests de normalité
│   │   ├── metrics.py          # Sharpe, Sortino, Jensen, bêta (MCO / Dimson), drawdown
│   │   ├── covariance.py       # échantillon, Ledoit-Wolf, OAS, corrélation constante, EWMA ; conditionnement ; SDP le plus proche
│   │   └── interpret.py        # interprétation textuelle automatique des indicateurs
│   ├── optim/
│   │   ├── spec.py             # OptimizationSpec : univers, estimateurs, contraintes, objectif
│   │   ├── constraints.py      # bornes, secteurs, cardinalité, liquidité, levier, coûts
│   │   ├── feasibility.py      # pré-diagnostic des contraintes incompatibles + explication
│   │   ├── methods/            # min_variance, target_return, max_return_vol, max_sharpe, cvar, black_litterman, equal_weight
│   │   ├── solvers.py          # CVXPY (Clarabel / OSQP / ECOS / SCIP), SciPy SLSQP pour la vérification croisée
│   │   ├── verification.py     # contrôle a posteriori de chaque solution
│   │   └── frontier.py         # frontière efficiente
│   ├── risk/
│   │   ├── var.py              # VaR / CVaR historiques, paramétriques, Cornish-Fisher
│   │   ├── contributions.py    # contributions marginales et totales au risque
│   │   ├── concentration.py    # HHI par titre et par secteur, exposition illiquide
│   │   ├── monte_carlo.py      # normale multivariée, Student-t, bootstrap par blocs
│   │   └── stress.py           # chocs de cours, baisse générale du marché, déformation des corrélations, scénarios
│   ├── portfolio/
│   │   ├── book.py             # positions, journal des opérations
│   │   ├── performance.py      # TWR (performance de marché), MWR/TRI (effet des flux), performance totale
│   │   ├── dividends.py
│   │   └── rebalancing.py      # calendrier, seuils de dérive, minimisation du turnover
│   ├── backtest/
│   │   ├── engine.py           # moteur chronologique « point-in-time »
│   │   ├── windows.py          # fenêtre glissante / croissante, découpage apprentissage-test
│   │   ├── strategies.py       # Buy&Hold, rééquilibrage périodique, Markowitz, MinVar, MaxSharpe, CVaR
│   │   └── costs.py            # courtage SGI, frais BRVM/DC-BR, taxes (paramétrables), plafond de liquidité
│   ├── reporting/
│   │   ├── charts.py           # graphiques statiques Matplotlib pour les rapports
│   │   ├── pdf_report.py       # ReportLab, charte ANNE CAPITAL ADVISORY
│   │   └── excel_report.py     # OpenPyXL
│   ├── services/               # façade appelée par l'UI (exécutions asynchrones, cache des résultats)
│   └── ui/
│       ├── app.py, main_window.py, theme.py (bleu nuit / blanc / gris, accents vert et bleu)
│       ├── widgets/            # tableaux, cartes KPI, PlotlyView (QWebEngineView, plotly.js embarqué hors ligne)
│       └── views/              # 13 vues = 13 entrées du menu latéral
├── demo/                       # générateur de données synthétiques, base DÉMO séparée
├── tests/
│   ├── unit/  ├── integration/  └── reference/   # cas synthétiques à solution analytique connue
└── packaging/                  # spécification PyInstaller, icône, script de build Windows
```

### 2.3 Modèle de données (SQLite)

Tables principales :
- `security` : id, symbole, nom, ISIN, pays, secteur, compartiment, date d'introduction, **date de radiation** (indispensable contre le biais de survivance), statut.
- `price_obs` : security_id, date, ouverture/plus haut/plus bas/clôture, cours de référence, volume, valeur échangée, **source_id, statut de validation (brut / validé / corrigé / estimé / rejeté), batch_id d'import**.
- `dividend`, `corporate_action` (type, date d'effet, ratio), `market_cap_obs`, `index_obs` (Composite, BRVM 30, Prestige…).
- `data_source`, `import_batch` (fichier, empreinte SHA-256, date, utilisateur, rapport de validation).
- `portfolio`, `transaction` (achat, vente, dividende, apport, retrait, frais), `optimization_run` et `backtest_run` (paramètres et résultats sérialisés pour la reproductibilité).
- `setting` (taux sans risque **avec valeur, date et source documentée**, barèmes de frais…).

Chaque observation a donc une date, une source et un statut. L'interface affiche des badges : *manquante*, *ancienne* (au-delà d'un seuil paramétrable), *estimée*.

---

## 3. Choix techniques et justification mathématique

### 3.1 Rendements et annualisation
- Simple : R(t) = P(t)/P(t−1) − 1 ; logarithmique : r(t) = ln(P(t)/P(t−1)).
- Annualisation : μ_a = μ̄ × k et σ_a = σ × √k, où **k est déterminé par la fréquence réelle** (nombre de séances observées par an pour le journalier, 52 pour l'hebdomadaire, 12 pour le mensuel), et non fixé à 252 par défaut. Le calcul est refusé, ou accompagné d'un avertissement, si la couverture des observations est insuffisante.
- On rappelle que l'annualisation par √k suppose des rendements i.i.d. : ce n'est pas le cas pour un titre illiquide (autocorrélation). ACPO affiche l'autocorrélation d'ordre 1 et propose l'ajustement de Lo (2002) pour le ratio de Sharpe.

### 3.2 Covariance
Estimateurs : échantillon, Ledoit-Wolf (sklearn), OAS, cible à corrélation constante, EWMA. Contrôles systématiques : valeurs propres, nombre de conditionnement, ratio N/T. Si la matrice n'est pas définie positive, l'optimisation est **bloquée** avec un message, sauf si l'utilisateur choisit explicitement une correction (shrinkage ou projection SDP).

### 3.3 Moteur d'optimisation
| Méthode | Formulation | Classe de problème |
|---|---|---|
| Variance minimale | min w'Σw | QP |
| Rendement cible | min w'Σw s.c. μ'w ≥ R* | QP |
| Risque maximal | max μ'w s.c. w'Σw ≤ σ*² | SOCP |
| Sharpe maximal | Changement de variable y = κw (Cornuejols–Tütüncü) : min y'Σy s.c. (μ−Rf)'y = 1, ramené à un QP convexe exact | QP (si au moins un titre a μ > Rf, sinon diagnostic) |
| CVaR minimale | Rockafellar–Uryasev sur scénarios historiques | LP |
| Black-Litterman | Π = δΣw_mkt ; postérieur μ_BL = [(τΣ)⁻¹ + P'Ω⁻¹P]⁻¹[(τΣ)⁻¹Π + P'Ω⁻¹Q] | fermé, puis optimiseur |
| Cardinalité (nb min/max de titres) | Variables binaires | MIQP (SCIP) ; sinon heuristique **étiquetée comme non garantie optimale** |

- **CVXPY** est le moteur principal (Clarabel, OSQP, ECOS). **SciPy SLSQP** sert de solveur de vérification croisée.
- **Couche de vérification obligatoire** après chaque résolution : statut du solveur, Σw = 1 (tolérance 1e-6), bornes, plafonds sectoriels, cardinalité, liquidité, rendement ou volatilité cible. Une solution qui échoue à un seul contrôle n'est **jamais** affichée comme « optimale » : elle porte le statut *non convergée* ou *contraintes violées*, avec le détail.
- **Diagnostic d'infaisabilité** (avant résolution) : n·w_max < 1, Σw_min > 1, somme des plafonds sectoriels < 1, rendement cible > rendement maximal atteignable, volatilité cible < volatilité de variance minimale, cardinalité incompatible avec les bornes, etc. Après résolution, si le solveur conclut à l'infaisabilité, on relâche les contraintes une famille après l'autre pour identifier le **sous-ensemble en conflit** et l'expliquer en français.
- Black-Litterman reste désactivé tant que les capitalisations, δ (dérivé de l'indice ou saisi avec justification), τ et les vues (P, Q, Ω, ou méthode d'Idzorek) ne sont pas renseignés et documentés.
- Les coûts de transaction sont intégrés à l'objectif (terme linéaire en |w − w₀|, convexe). La contrainte de liquidité s'écrit w_i·Capital ≤ α·ADV_i·jours de liquidation.

### 3.4 Risque
VaR et CVaR à 95 % et 99 % (historiques, paramétriques et Cornish-Fisher) ; contributions au risque : MRC = (Σw)/σ_p, RC_i = w_i·MRC_i avec ΣRC_i = σ_p (identité vérifiée en test). Monte Carlo : normale, Student-t multivariée et bootstrap par blocs (qui préserve l'autocorrélation), avec graine fixée pour la reproductibilité. Les **hypothèses et limites** de chaque simulation sont affichées à l'écran et dans les rapports.

### 3.5 Performance et backtesting
- TWR = performance de marché (neutralise les flux) ; MWR/TRI = performance vécue avec les flux ; leur écart = effet des flux. Les trois sont affichés séparément.
- Backtest **point-in-time** : à chaque date de rééquilibrage t, seules les données ≤ t sont visibles (fenêtre glissante ou croissante) ; l'exécution se fait à t+1 ; l'univers contient les titres cotés *à cette date*, radiés compris ; les coûts et le plafond de liquidité sont appliqués. Le résultat est reproductible (graine, paramètres et empreinte des données enregistrés dans `backtest_run`).

### 3.6 Interface et visualisation
PySide6, avec Plotly rendu dans `QWebEngineView` et **plotly.js embarqué** (fonctionne hors ligne). Le pont `QWebChannel` permet le clic sur un point de la frontière, qui affiche la composition. Les calculs longs tournent dans des `QThread` pour que l'interface ne se fige jamais. Matplotlib sert aux graphiques statiques des rapports PDF.

### 3.7 Exécutable Windows
PyInstaller (mode *onedir*, qui démarre plus vite et cohabite mieux avec QtWebEngine). PyInstaller ne sait pas compiler pour Windows depuis Linux : **le build se fera sur un runner Windows** (GitHub Actions `windows-latest`), avec un test de fumée de lancement. Un installateur Inno Setup est optionnel.

---

## 4. Plan d'exécution (12 phases)

| Phase | Livrables | Critères de validation (tests automatisés) |
|---|---|---|
| **1. Architecture et environnement** | `pyproject.toml`, squelette des paquets, config, journalisation, outillage (pytest, ruff, mypy), CI | Le paquet s'installe ; lint et types propres ; tests de fumée |
| **2. Base de données et référentiel** | Schéma, migrations, repositories, sauvegarde/restauration ; référentiel des sociétés (métadonnées seulement, statut « à valider ») | CRUD, intégrité référentielle, sauvegarde puis restauration identique |
| **3. Import et nettoyage** | Modèles Excel/CSV, validation, détection des valeurs aberrantes, OST, fréquences, liquidité, saisie manuelle | Fichiers malformés rejetés proprement (dont protection contre les « zip bombs » et les formules) ; ajustements vérifiés à la main |
| **4. Statistiques et finance** | `quant/*` complet + interprétations | Comparaison avec des valeurs calculées indépendamment (rendements, σ, covariance, Sharpe, Sortino, MDD, bêta, VaR) |
| **5. Optimisation** | Toutes les méthodes, faisabilité, vérification, comparaison des modèles | Cas de référence analytiques (variance minimale sans contrainte : w = Σ⁻¹1 / 1'Σ⁻¹1 ; portefeuille tangent : Σ⁻¹(μ−Rf) normalisé) ; accord CVXPY/SLSQP ; contraintes respectées ; détection de l'infaisabilité |
| **6. Risques** | VaR/CVaR, contributions, concentration, Monte Carlo, stress | ΣRC = σ_p ; convergence de la VaR Monte Carlo vers la VaR analytique sur données gaussiennes |
| **7. Frontière et visualisations** | Frontière, points remarquables, interactivité | Monotonie et convexité de la frontière ; le point de variance minimale coïncide avec la phase 5 |
| **8. Backtesting** | Moteur, fenêtres, stratégies, coûts, comparaison au benchmark | Test anti-anticipation (une donnée future modifiée ne change pas les décisions passées) ; reproductibilité au bit près |
| **9. Interface complète** | 13 vues, tableau de bord, thème, workers | Tests pytest-qt en mode hors écran ; aucun bouton sans action |
| **10. Rapports** | PDF et Excel aux couleurs ANNE CAPITAL ADVISORY | Génération de bout en bout, contenu vérifié, mention DÉMO si nécessaire |
| **11. Validation** | Campagne de tests d'intégration, revue mathématique, documentation méthodologique | Couverture ≥ 85 % sur les couches de calcul |
| **12. Exécutable Windows** | Spécification PyInstaller, workflow CI Windows, installateur | Build vert et lancement automatisé réussi sur Windows |

À chaque phase : présentation des fichiers, implémentation réelle, exécution des tests, corrections, vérification de la non-régression.

---

## 5. Risques projet et limites assumées

1. **Données** : la qualité des résultats dépend entièrement des fichiers importés. ACPO mesure et affiche la qualité des données, mais ne peut pas la créer.
2. **Connecteurs** : les sites qui publient des cours BRVM ont leurs propres conditions d'utilisation ; un connecteur ne sera activé qu'avec une source autorisée. Dans l'environnement de développement actuel, ces sites ne sont pas joignables : les connecteurs y seront testés sur des réponses enregistrées.
3. **Modèles** : Markowitz est très sensible aux erreurs d'estimation de μ. ACPO proposera le shrinkage, des contraintes de bornes et Black-Litterman, et l'indiquera clairement dans chaque rapport.
4. **Historique des indices** : la BRVM 30 a remplacé la BRVM 10 récemment, son historique est donc court. La couverture réelle de chaque indice sera mesurée et documentée.
5. **Cardinalité** : le problème MIQP peut être long à résoudre sur un grand univers. Un délai maximal est appliqué ; au-delà, le meilleur résultat trouvé est affiché avec l'écart d'optimalité.
