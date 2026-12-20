# Guide d'utilisation

ANNE CAPITAL PORTFOLIO OPTIMIZER (ACPO) est le logiciel de gestion quantitative de
portefeuilles d'ANNE CAPITAL ADVISORY, pour les actions cotées à la BRVM (montants en FCFA).

## 1. Installation

1. Lancez **ACPO-Setup-1.0.0.exe**.
2. L'exécutable n'est pas encore signé numériquement. Si Windows SmartScreen affiche un
   avertissement, cliquez sur « Informations complémentaires » puis « Exécuter quand même ».
3. Choisissez le dossier d'installation. Cochez « Créer une icône sur le Bureau » si vous
   le souhaitez.
4. Ouvrez ACPO depuis le menu Démarrer : **ANNE CAPITAL ADVISORY → ACPO**.

Vos données sont enregistrées dans `%APPDATA%\AnneCapital\ACPO` : base de données,
sauvegardes, rapports et journaux. La désinstallation **ne supprime pas** ces données.
Supprimez ce dossier vous-même si vous voulez tout effacer.

Configuration requise : Windows 10 ou 11, 64 bits, environ 1,5 Go d'espace disque.

## 2. Premier lancement : vérifier l'installation

Ouvrez **Paramètres → Validation de l'installation → Lancer l'autotest**. En une dizaine
de secondes, ACPO vérifie toute la chaîne de calcul : solveurs, optimisations, frontière,
Monte Carlo, backtesting, rapports PDF/Excel et sauvegarde. Le résultat attendu est
« 9/9 contrôles réussis ». L'autotest utilise des données fictives, dans un dossier
temporaire : vos données ne sont ni lues ni modifiées.

## 3. Deux modes de fonctionnement

- **Production** (par défaut) : vos données réelles, importées ou synchronisées.
- **Démonstration** : 8 sociétés **fictives** (« Démo … ») avec des cours inventés, pour
  découvrir le logiciel. Un bandeau orange « DÉMONSTRATION — données fictives » reste
  affiché. Les rapports portent un filigrane et leur nom se termine par `_DEMO`.

Pour changer de mode : **Paramètres → Mode de fonctionnement**. Les deux modes utilisent des
bases séparées : les données fictives ne se mélangent jamais aux données réelles.

## 4. Paramètres à renseigner avant tout calcul

ACPO n'invente aucune valeur financière. Avant d'analyser, renseignez dans **Paramètres** :

- **Taux sans risque** : valeur, date et source, par exemple le rendement d'une obligation
  d'État de l'UEMOA. Sans lui, le ratio de Sharpe et le portefeuille de Sharpe maximal ne
  sont pas calculés.
- **Limite de variation journalière** et sa source (règlement de la BRVM). Elle sert à
  repérer les cours suspects à l'import.
- **Barème de frais** : courtage, frais de bourse, taxes et leur source. Il est utilisé
  par le backtesting, le rééquilibrage et la simulation de versements.

## 5. Alimenter les données

**Univers BRVM → Synchroniser** récupère sur brvm.org la liste des sociétés cotées et la
dernière séance : cours, variations, indices. Le site ne publie que la dernière séance, il ne
fournit pas d'historique.

**Données de marché → Importer** charge un historique de cours depuis un fichier Excel
(.xlsx) ou CSV. Deux formats sont acceptés :

- **long** : une ligne par titre et par date, avec les colonnes `symbole`, `date`,
  `cloture` et, si disponibles, `ouverture`, `plus_haut`, `plus_bas`, `volume`, `valeur` ;
- **large** : une colonne `date`, puis une colonne par symbole.

Chaque ligne est contrôlée : date valide, cours positif, titre connu, variation plausible.
Les lignes rejetées sont listées avec leur motif, et les lignes douteuses sont signalées.
Les dates manquantes ne sont jamais comblées artificiellement. Un fichier déjà importé est
reconnu. Les classeurs avec macros ou corrompus sont refusés.

## 6. Analyser

- **Analyse quantitative** : pour chaque titre, rendement et volatilité annualisés, bêta,
  alpha de Jensen, ratios de Sharpe et de Sortino, perte maximale, VaR, CVaR, asymétrie,
  aplatissement. Chaque indicateur est accompagné d'une interprétation automatique.
- **Matrice de corrélation** : corrélations entre titres, avec le nombre de dates communes
  à chaque paire.

La fréquence hebdomadaire est conseillée à la BRVM : de nombreux titres ne cotent pas tous
les jours, ce qui fausse les mesures journalières.

## 7. Optimiser

**Optimisation du portefeuille** : choisissez une méthode, puis vos contraintes.

- Méthodes : variance minimale, Sharpe maximal, rendement cible, rendement maximal sous
  risque maximal, CVaR minimale, Black-Litterman.
- Contraintes : poids minimal et maximal par titre, plafond par secteur, nombre de titres,
  liquidité, ventes à découvert.

Une allocation n'est déclarée « optimale » que si le solveur a convergé et si toutes les
contraintes sont vérifiées. Si les contraintes sont incompatibles, ACPO explique pourquoi.
Black-Litterman reste bloqué tant que ses paramètres ne sont pas documentés.

**Frontière efficiente** : cliquez sur un point de la courbe pour afficher sa composition,
puis utilisez-le dans les écrans de risque, de portefeuilles ou de rapports.

## 8. Mesurer le risque

- **Gestion des risques** : VaR et CVaR à 95 % et 99 %, contribution de chaque titre au
  risque, concentration, liquidité, stress tests, sensibilité aux corrélations.
- **Simulation Monte Carlo** : éventail des valeurs futures, probabilité de perte. Les
  résultats sont reproductibles grâce à la graine réglée dans Paramètres.

Les hypothèses et les limites de chaque modèle sont affichées sous les résultats.

## 9. Suivre vos portefeuilles

**Mes portefeuilles** :

- **Saisie** : créez un portefeuille, puis enregistrez dépôts, achats, ventes, dividendes
  et frais. Les ventes à découvert et les découverts de trésorerie sont refusés.
- **Suivi** : valorisation au dernier cours, prix de revient moyen, plus-values latentes
  et réalisées.
- **Trois performances distinctes** :
  - performance de marché (TWR), qui ne dépend pas des dépôts et retraits ;
  - rendement des capitaux investis (TRI) ;
  - effet des flux, c'est-à-dire l'écart entre les deux.
- **Allocation cible et rééquilibrage** : ACPO propose les ordres à passer, sans rien
  enregistrer à votre place.
- **Simulation de versements** : compare trois stratégies de rééquilibrage sur l'historique.

Le **Tableau de bord** résume le portefeuille choisi et la dernière séance BRVM.

## 10. Backtesting

**Backtesting** compare six stratégies sur l'historique, face à un indice BRVM :

- réglages : fenêtre glissante ou croissante, fréquence de rééquilibrage, frais ;
- chaque décision n'utilise que les données connues à sa date ;
- un titre n'est pris en compte qu'une fois coté ;
- deux lancements donnent exactement les mêmes résultats.

## 11. Rapports

**Rapports financiers** : choisissez l'allocation à analyser, puis générez le rapport PDF
et/ou le classeur Excel à la charte ANNE CAPITAL ADVISORY. Le rapport contient :

- la méthodologie, les données utilisées et les hypothèses ;
- l'allocation, le rendement, la volatilité, le ratio de Sharpe, la VaR et la CVaR ;
- l'analyse sectorielle, les corrélations, la frontière efficiente et les stress tests ;
- des recommandations quantitatives et les limites des modèles.

Les fichiers sont enregistrés dans le dossier choisi, par défaut `%APPDATA%\AnneCapital\ACPO\reports`.

## 12. Sauvegarde et restauration

Les sauvegardes de la base sont vérifiées puis rangées dans
`%APPDATA%\AnneCapital\ACPO\backups`. Avant toute restauration, l'état actuel est
sauvegardé. Une sauvegarde corrompue, ou provenant de l'autre mode, est refusée. Pensez à
copier régulièrement ce dossier sur un autre support.

## 13. Bonnes pratiques et limites

- Les rendements espérés sont des moyennes historiques : ils ne prédisent pas l'avenir.
- À la BRVM, les titres peu échangés ont des cours figés, ce qui sous-estime leur risque.
  Consultez la liquidité avant d'investir.
- Un historique court rend les estimations fragiles. Comptez au moins 2 ans de données
  hebdomadaires.
- Les recommandations du rapport sont des constats quantitatifs, pas des conseils en
  investissement personnalisés.

## 14. En cas de problème

- **L'application ne démarre pas** : relancez-la, puis consultez le journal dans
  `%APPDATA%\AnneCapital\ACPO\logs`.
- **Un calcul est refusé** : lisez le message affiché. Il indique la donnée ou le paramètre
  manquant (taux sans risque, historique trop court, contraintes incompatibles…).
- **Vérification complète** : lancez l'autotest (section 2). En ligne de commande :
  `ACPO.exe --self-test --report autotest.txt`.
- **Diagnostic des bibliothèques** : `ACPO.exe --check-env --report diagnostic.txt`.
