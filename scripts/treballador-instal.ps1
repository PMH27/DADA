# Instal·la (UN SOL COP) el que necessita el teu ordinador per transcriure les feines de la web (ADR 0013/0015).
# Ús, des de la carpeta del repositori:   powershell -ExecutionPolicy Bypass -File scripts\treballador-instal.ps1
# Regla d'or 6: revisa scripts\requirements-transcriu.txt (versions exactes) abans d'acceptar la instal·lació.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root ".venv-transcriu"

Write-Host "== 1/4 Python 3.14"
$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) { throw "No trobo Python. Instal·la Python 3.14 des de https://www.python.org/downloads/ (marca 'Add python.exe to PATH') i torna-ho a provar." }
& py -3.14 --version
if ($LASTEXITCODE -ne 0) { throw "Cal Python 3.14 (el bloqueig de dependències és per a aquesta versió)." }

Write-Host "== 2/4 Deno (YouTube el necessita per resoldre els seus reptes de JavaScript)"
if (-not (Get-Command deno -ErrorAction SilentlyContinue)) {
    Write-Host "Deno no hi és. Instal·la'l amb:  winget install --id DenoLand.Deno -e   (i obre una finestra nova de PowerShell)"
} else { deno --version | Select-Object -First 1 }

Write-Host "== 3/4 Entorn virtual a $venv"
if (-not (Test-Path $venv)) { & py -3.14 -m venv $venv }
$pip = Join-Path $venv "Scripts\pip.exe"

Write-Host "== 4/4 Paquets (unes quantes GB: PyTorch, faster-whisper, pyannote, yt-dlp)"
Get-Content -Encoding UTF8 (Join-Path $root "scripts\requirements-transcriu.txt") | Where-Object { $_ -match "==" } | ForEach-Object { "   $_" }
$ok = Read-Host "Vols instal·lar exactament aquestes versions? (s/n)"
if ($ok -ne "s") { Write-Host "No s'ha instal·lat res."; exit 1 }
& $pip install --upgrade pip
& $pip install -r (Join-Path $root "scripts\requirements-transcriu.lock.txt")
if ($LASTEXITCODE -ne 0) { throw "La instal·lació ha fallat: revisa el missatge de pip." }
Write-Host ""
Write-Host "Fet. Ara engega el treballador amb:  powershell -ExecutionPolicy Bypass -File scripts\treballador.ps1"
