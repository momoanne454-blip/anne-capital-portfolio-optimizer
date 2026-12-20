# Construction de l'exécutable et de l'installateur Windows d'ACPO.
# À lancer depuis la racine du dépôt : powershell -File packaging/build_windows.ps1
$ErrorActionPreference = "Stop"
python -m pip install --upgrade pip
pip install ".[build,mip]"
$version = python -c "import acpo; print(acpo.__version__)"
Write-Host "ACPO version $version"

# Métadonnées Windows de l'exécutable et guide PDF.
python packaging/make_version_info.py packaging/version_info.txt
New-Item -ItemType Directory -Force -Path dist | Out-Null
python -m acpo.reporting.guide dist/GUIDE_UTILISATEUR.pdf

pyinstaller --noconfirm --clean --windowed --name ACPO `
  --icon src/acpo/resources/branding/acpo.ico `
  --version-file packaging/version_info.txt `
  --collect-data acpo `
  --collect-all cvxpy --collect-all plotly --collect-all reportlab `
  --hidden-import sklearn --hidden-import defusedxml --hidden-import statsmodels.api `
  --collect-all clarabel --collect-all osqp --collect-all scs --collect-all pyscipopt `
  --copy-metadata numpy --copy-metadata pandas --copy-metadata scipy --copy-metadata cvxpy `
  --copy-metadata scikit-learn --copy-metadata statsmodels --copy-metadata plotly `
  --copy-metadata matplotlib --copy-metadata openpyxl --copy-metadata reportlab `
  --copy-metadata PySide6 --copy-metadata lxml --copy-metadata clarabel --copy-metadata osqp `
  --hidden-import acpo.ui.app --hidden-import acpo.reporting.guide `
  packaging/acpo_launcher.py

function Invoke-Acpo([string]$exe, [string]$flag, [string]$out) {
  $p = Start-Process -FilePath $exe -ArgumentList $flag, "--report", "`"$out`"" -Wait -PassThru
  if (Test-Path $out) { Get-Content $out -Encoding UTF8 } else { Write-Host "Aucun rapport : $out" }
  if ($p.ExitCode -ne 0) { throw "$exe $flag a échoué (code $($p.ExitCode))." }
}

# 1. Exécutable : diagnostic puis autotest complet (calculs, solveurs, rapports, sauvegarde).
Invoke-Acpo "dist/ACPO/ACPO.exe" "--check-env" (Join-Path $PWD "dist/diagnostic.txt")
Invoke-Acpo "dist/ACPO/ACPO.exe" "--self-test" (Join-Path $PWD "dist/autotest.txt")

# 2. Installateur Inno Setup.
$iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $iscc)) {
  choco install innosetup --no-progress -y | Out-Null
  $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
}
& $iscc "/DAppVersion=$version" packaging/acpo.iss
if ($LASTEXITCODE -ne 0) { throw "Compilation de l'installateur échouée." }
$setup = Join-Path $PWD "dist/ACPO-Setup-$version.exe"

# 3. Test de l'installateur : installation silencieuse, autotest de la version installée,
#    puis désinstallation silencieuse.
$target = Join-Path $env:TEMP "ACPO-test-install"
$p = Start-Process -FilePath $setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", "/DIR=`"$target`"" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Installation silencieuse échouée (code $($p.ExitCode))." }
foreach ($f in @("ACPO.exe", "GUIDE_UTILISATEUR.pdf", "unins000.exe")) {
  if (-not (Test-Path (Join-Path $target $f))) { throw "Fichier absent après installation : $f" }
}
Invoke-Acpo (Join-Path $target "ACPO.exe") "--self-test" (Join-Path $PWD "dist/autotest_installe.txt")
$p = Start-Process -FilePath (Join-Path $target "unins000.exe") -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Désinstallation échouée (code $($p.ExitCode))." }
Start-Sleep -Seconds 3
if (Test-Path (Join-Path $target "ACPO.exe")) { throw "ACPO.exe toujours présent après désinstallation." }

Write-Host "Installateur prêt : $setup"
