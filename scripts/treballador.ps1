# Connecta el teu ordinador a DADA perquè transcrigui els enllaços que enganxes a la web (Validador → Vídeo).
# Deixa aquesta finestra oberta: cada 15 s pregunta si hi ha feina. Ctrl+C per aturar-lo.
# Ús:  powershell -ExecutionPolicy Bypass -File scripts\treballador.ps1  [-Servidor https://...]
param([string]$Servidor = "https://dada-api-production-d32d48d7.up.railway.app")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv-transcriu\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Primer executa scripts\treballador-instal.ps1" }

function Read-Secret([string]$prompt) {
    $s = Read-Host $prompt -AsSecureString
    return [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}
# Els tokens només viuen en aquesta finestra (no es desen enlloc).
if (-not $env:DADA_WORKER_TOKEN) { $env:DADA_WORKER_TOKEN = Read-Secret "WORKER_TOKEN (Railway > dada-api > Variables)" }
if (-not $env:HF_TOKEN) { $env:HF_TOKEN = Read-Secret "Token de lectura de Hugging Face (per separar parlants; Enter per no separar-los)" }
$extra = @()
if (-not $env:HF_TOKEN) { $extra += "--sense-parlants"; Write-Host "Sense token de Hugging Face: transcriuré sense separar parlants." }

Write-Host "Connectant amb $Servidor ... (la primera feina baixa els models: pot trigar uns minuts)"
& $python (Join-Path $root "scripts\transcriu.py") --treballador --servidor $Servidor @extra
