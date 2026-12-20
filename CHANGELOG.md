# ACPO 1.0.3

ANNE CAPITAL PORTFOLIO OPTIMIZER, logiciel de gestion quantitative de portefeuilles pour la
BRVM, propriété d'ANNE CAPITAL ADVISORY.

## Nouveautés de la 1.0.3

- Import des historiques d'indices (BRVM-C, BRVM-30, BRVM-PRES) depuis un fichier Excel/CSV,
  avec les mêmes contrôles que les cours.
- Données de test réelles : `donnees_test/BRVM_cours_reels_2026.xlsx`, extraites des
  Bulletins Officiels de la Cote publiés par la BRVM (source indiquée sur chaque ligne).
- Outil `tools/brvm_boc` pour reconstituer l'historique à partir de ces bulletins.

## Nouveautés de la 1.0.2 : correctif

- Analyse quantitative et matrice de corrélation : l'erreur « single positional indexer is
  out-of-bounds » survenait quand un titre n'avait qu'une seule séance de cours (cas typique
  juste après une synchronisation brvm.org, en fréquence hebdomadaire ou mensuelle). Le titre
  est maintenant exclu avec son motif, et si aucun titre n'est analysable, ACPO explique
  qu'il faut importer des historiques de cours.
- Tests ajoutés : historiques d'une à trois séances pour l'analyse, l'optimisation, les
  risques, la frontière, Monte Carlo et le backtesting.

## Nouveautés de la 1.0.1 : correctifs de sécurité

- Rapport Excel : un nom commençant par « = » n'est plus exécuté comme formule.
- Restauration : une sauvegarde contenant un déclencheur, une vue ou un index étrangers est refusée.
- Connecteur BRVM : HTTPS obligatoire, redirections vers un autre site refusées.
- Analyse XML durcie (defusedxml) ; actions GitHub figées par empreinte, droits minimaux.
- Détail dans docs/SECURITE.md.

## Installation

Téléchargez **ACPO-Setup-1.0.2.exe**, lancez-le, puis ouvrez ACPO depuis le menu Démarrer.
Le guide d'utilisation (PDF) est installé avec le logiciel. Vérifiez ensuite l'installation
avec Paramètres → Lancer l'autotest.

L'exécutable n'est pas signé numériquement : Windows SmartScreen peut afficher un
avertissement (« Informations complémentaires » → « Exécuter quand même »).

## Contenu (depuis la 1.0.0)

- **Référentiel et données** : synchronisation avec brvm.org (sociétés cotées, dernière
  séance, indices) ; import Excel/CSV contrôlé ; saisie manuelle ; historisation.
- **Analyse quantitative** : rendement, volatilité, bêta, alpha de Jensen, ratios de Sharpe
  et de Sortino, perte maximale, VaR, CVaR, asymétrie, aplatissement, corrélations.
- **Optimisation** : variance minimale, Sharpe maximal, rendement cible, risque maximal,
  CVaR minimale, Black-Litterman ; contraintes de poids, de secteur, de nombre de titres et
  de liquidité ; contraintes incompatibles expliquées.
- **Frontière efficiente interactive**.
- **Risques** : VaR et CVaR à 95 % et 99 %, contributions au risque, stress tests,
  sensibilité aux corrélations, Monte Carlo.
- **Backtesting** : six stratégies, fenêtres glissantes ou croissantes, frais, sans biais
  d'anticipation ni de survivance.
- **Mes portefeuilles** : journal des opérations, prix de revient moyen, TWR, TRI, effet des
  flux, dividendes, rééquilibrage, simulation de versements.
- **Rapports PDF et Excel** à la charte ANNE CAPITAL ADVISORY.
- **Paramètres** : taux sans risque, règles de marché, barème de frais, graine des
  simulations, sauvegarde automatique quotidienne, restauration, guide, autotest.

## Validation

349 tests automatisés, dont 96 tests de validation croisée avec SciPy, scikit-learn et des
calculs par énumération. Autotest intégré exécuté sur l'exécutable et sur la version
installée à chaque construction. Détails : `docs/VALIDATION.md`.

## Limites connues

- Pas d'historique BRVM réel fourni : importez vos historiques (Excel/CSV). brvm.org ne
  publie que la dernière séance.
- Exécutable non signé numériquement.
