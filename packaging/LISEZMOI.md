# Exécutable et installateur Windows

Tout est construit automatiquement par GitHub Actions (workflow « Exécutable Windows »), à
chaque mise à jour de `main` et pour chaque étiquette de version `v*`.

## Télécharger

- **Version publiée** : onglet *Releases* du dépôt → `ACPO-Setup-<version>.exe`, avec le
  guide d'utilisation en PDF.
- **Dernière construction** : onglet *Actions* → dernière exécution réussie de
  « Exécutable Windows » → *Artifacts* :
  - `ACPO-Installateur` : l'installateur et le guide PDF ;
  - `ACPO-Windows` : la version portable, à décompresser puis lancer `ACPO.exe`.

## Installer

Lancez `ACPO-Setup-<version>.exe`. L'installation se fait pour l'utilisateur courant et ne
demande pas de droits administrateur. Elle crée les raccourcis du menu Démarrer (ACPO, guide,
désinstallation) et, en option, une icône sur le Bureau. Les données sont stockées dans
`%APPDATA%\AnneCapital\ACPO` et sont conservées à la désinstallation.

L'exécutable n'est pas signé numériquement : Windows SmartScreen peut afficher un
avertissement au premier lancement (« Informations complémentaires » → « Exécuter quand
même »). Une signature nécessite un certificat de signature de code au nom d'ANNE CAPITAL
ADVISORY.

## Contrôles automatiques à chaque construction

1. Diagnostic des bibliothèques (`ACPO.exe --check-env`).
2. Autotest complet de l'exécutable (`ACPO.exe --self-test`) : solveurs, optimisations,
   frontière, Monte Carlo, backtesting, rapports PDF/Excel et sauvegarde.
3. Installation silencieuse, autotest de la version installée, puis désinstallation
   silencieuse et vérification du retrait.

La construction échoue si l'un de ces contrôles échoue.

## Construction locale (Windows)

`powershell -File packaging/build_windows.ps1`. Python 3.12 est nécessaire ; Inno Setup 6 est
installé automatiquement via Chocolatey s'il est absent.

## Publier une nouvelle version

Changez `__version__` dans `src/acpo/__init__.py`, mettez à jour `CHANGELOG.md`, puis poussez
une étiquette : `git tag v1.0.1 && git push origin v1.0.1`.
