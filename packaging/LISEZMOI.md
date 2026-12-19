# Exécutable Windows

L'exécutable est construit automatiquement par GitHub Actions (workflow « Exécutable Windows »)
à chaque mise à jour de la branche `main`.

**Télécharger** : onglet *Actions* du dépôt → dernière exécution réussie de « Exécutable
Windows » → section *Artifacts* → `ACPO-Windows` (archive .zip).

**Installer** : décompresser l'archive dans un dossier, puis lancer `ACPO.exe`.
Les données sont stockées dans `%APPDATA%\AnneCapital\ACPO`.

Construction locale sous Windows : `powershell -File packaging/build_windows.ps1`.

Note : l'exécutable n'est pas encore signé numériquement ; Windows SmartScreen peut afficher un
avertissement au premier lancement (« Informations complémentaires » → « Exécuter quand même »).
