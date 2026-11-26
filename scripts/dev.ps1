<#
.SYNOPSIS
  Arrenca DADA en local: backend (FastAPI :8100) + frontend (Vite :5180).

.EXAMPLE
  .\scripts\dev.ps1                 # mode demo (per defecte, sense xarxa)
  .\scripts\dev.ps1 -Mode live      # RSS reals
  .\scripts\dev.ps1 -Seed           # recarrega les dades de demostració abans d'arrencar
#>
param(
  [ValidateSet("demo", "live")][string]$Mode = "demo",
  [switch]$Seed,
  [int]$ApiPort = 8100,
  [int]$WebPort = 5180
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root "backend\.venv\Scripts\python.exe"

if (-not (Test-Path $Py)) {
  throw "Falta l'entorn virtual: crea'l amb 'py -3.14 -m venv backend\.venv' i instal·la backend\requirements-dev.txt."
}
if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) {
  throw "Falta node_modules: executa 'npm install --ignore-scripts' a frontend\."
}

$env:DADA_MODE = $Mode
$env:DADA_API_URL = "http://127.0.0.1:$ApiPort"

if ($Seed) {
  Write-Host "Carregant dades de demostració..." -ForegroundColor Cyan
  & $Py (Join-Path $Root "scripts\seed.py") | Out-Null
}

Write-Host "DADA [$Mode]  API: http://127.0.0.1:$ApiPort/docs   Web: http://localhost:$WebPort" -ForegroundColor Green

$api = Start-Process -FilePath $Py -PassThru -NoNewWindow `
  -WorkingDirectory (Join-Path $Root "backend") `
  -ArgumentList @("-m", "uvicorn", "dada.main:app", "--app-dir", "src", "--host", "127.0.0.1", "--port", $ApiPort, "--reload", "--reload-dir", "src")

try {
  Push-Location (Join-Path $Root "frontend")
  npm run dev -- --port $WebPort --strictPort
} finally {
  Pop-Location
  if ($api -and -not $api.HasExited) {
    # taskkill /T també tanca el procés fill de --reload
    & taskkill /PID $api.Id /T /F | Out-Null
  }
}
