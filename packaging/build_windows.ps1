# Construction de l'exécutable Windows d'ACPO (à lancer depuis la racine du dépôt).
$ErrorActionPreference = "Stop"
python -m pip install --upgrade pip
pip install ".[build]"
pyinstaller --noconfirm --clean --windowed --name ACPO `
  --collect-data acpo `
  --hidden-import acpo.ui.app `
  packaging/acpo_launcher.py
# Test de fumée : l'exécutable doit diagnostiquer son environnement et sortir avec le code 0.
$p = Start-Process -FilePath "dist/ACPO/ACPO.exe" -ArgumentList "--check-env" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Le diagnostic de l'exécutable a échoué (code $($p.ExitCode))." }
Write-Host "Exécutable prêt : dist/ACPO/ACPO.exe"
