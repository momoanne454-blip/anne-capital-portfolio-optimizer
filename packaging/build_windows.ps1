# Construction de l'exécutable Windows d'ACPO (à lancer depuis la racine du dépôt).
$ErrorActionPreference = "Stop"
python -m pip install --upgrade pip
pip install ".[build,mip]"
pyinstaller --noconfirm --clean --windowed --name ACPO `
  --collect-data acpo `
  --collect-all cvxpy --collect-all plotly --collect-all reportlab `
  --hidden-import sklearn --hidden-import statsmodels.api `
  --collect-all clarabel --collect-all osqp --collect-all scs --collect-all pyscipopt `
  --copy-metadata numpy --copy-metadata pandas --copy-metadata scipy --copy-metadata cvxpy `
  --copy-metadata scikit-learn --copy-metadata statsmodels --copy-metadata plotly `
  --copy-metadata matplotlib --copy-metadata openpyxl --copy-metadata reportlab `
  --copy-metadata PySide6 --copy-metadata lxml --copy-metadata clarabel --copy-metadata osqp `
  --hidden-import acpo.ui.app `
  packaging/acpo_launcher.py
# Test de fumée : l'exécutable doit diagnostiquer son environnement et sortir avec le code 0.
$report = Join-Path $PWD "dist/diagnostic.txt"
$p = Start-Process -FilePath "dist/ACPO/ACPO.exe" -ArgumentList "--check-env", "--report", "`"$report`"" -Wait -PassThru
if (Test-Path $report) { Get-Content $report -Encoding UTF8 } else { Write-Host "Aucun rapport produit." }
if ($p.ExitCode -ne 0) { throw "Le diagnostic de l'exécutable a échoué (code $($p.ExitCode))." }
# Autotest complet dans l'exécutable : solveurs, optimisation, frontière, Monte Carlo,
# backtesting, rapports PDF/Excel et sauvegarde (données de démonstration, dossier temporaire).
$selftest = Join-Path $PWD "dist/autotest.txt"
$p = Start-Process -FilePath "dist/ACPO/ACPO.exe" -ArgumentList "--self-test", "--report", "`"$selftest`"" -Wait -PassThru
if (Test-Path $selftest) { Get-Content $selftest -Encoding UTF8 } else { Write-Host "Aucun rapport d'autotest." }
if ($p.ExitCode -ne 0) { throw "L'autotest de l'exécutable a échoué (code $($p.ExitCode))." }
Write-Host "Exécutable prêt : dist/ACPO/ACPO.exe"
