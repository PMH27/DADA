# Connecta el teu ordinador a DADA perquè transcrigui els enllaços que enganxes a la web (Validador → Vídeo).
# Deixa aquesta finestra oberta: cada 15 s pregunta si hi ha feina. Ctrl+C per aturar-lo.
# Ús:  powershell -ExecutionPolicy Bypass -File scripts\treballador.ps1  [-Dispositiu cpu|cuda] [-Cookies firefox] [-SenseParlants] [-Oblida]
param(
    [string]$Servidor = "https://dada-api-production-d32d48d7.up.railway.app",
    [ValidateSet("auto", "cpu", "cuda")][string]$Dispositiu = "auto",  # -Dispositiu cpu per no intentar la GPU
    # Si YouTube diu «Sign in to confirm you're not a bot»: navegador on tens la sessió de YouTube oberta (Firefox és el més fiable
    # a Windows) o un fitxer cookies.txt exportat
    [ValidateSet("firefox", "chrome", "edge", "brave", "opera", "vivaldi", "chromium")][string]$Cookies = "",
    [string]$FitxerCookies = "",
    [string]$PerfilCookies = "",  # carpeta del perfil del navegador; per a Firefox es busca sola
    [switch]$SenseParlants,  # no demanis el token de Hugging Face ni separis parlants
    [switch]$Oblida          # esborra els tokens que aquest ordinador recorda i torna-los a demanar
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv-transcriu\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Primer executa scripts\treballador-instal.ps1" }

$saved = @("DADA_WORKER_TOKEN", "HF_TOKEN")
if ($Oblida) {
    foreach ($n in $saved) { [Environment]::SetEnvironmentVariable($n, $null, "User"); Remove-Item "Env:$n" -ErrorAction SilentlyContinue }
    Write-Host "Tokens oblidats en aquest ordinador."
}

# Galetes de YouTube: es comproven ABANS de demanar els tokens
$cookieArgs = @()
if ($FitxerCookies) {
    if (-not (Test-Path $FitxerCookies)) { throw "No trobo el fitxer de galetes: $FitxerCookies" }
    $cookieArgs += @("--cookies", (Resolve-Path $FitxerCookies).Path)
    Write-Host "YouTube: faré servir les galetes del fitxer $FitxerCookies."
} elseif ($Cookies) {
    if ($Cookies -eq "firefox" -and -not $PerfilCookies) {
        # yt-dlp només mira el perfil per defecte: busquem el perfil que de debò té galetes (el més recent)
        $roots = @(Join-Path $env:APPDATA "Mozilla\Firefox\Profiles")
        $roots += Get-ChildItem (Join-Path $env:LOCALAPPDATA "Packages") -Directory -Filter "Mozilla.Firefox_*" -ErrorAction SilentlyContinue |
            ForEach-Object { Join-Path $_.FullName "LocalCache\Roaming\Mozilla\Firefox\Profiles" }
        $db = $roots | Where-Object { Test-Path $_ } |
            ForEach-Object { Get-ChildItem $_ -Filter "cookies.sqlite" -Recurse -Depth 1 -ErrorAction SilentlyContinue } |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $db) {
            Write-Host ""
            Write-Host "No trobo cap perfil de Firefox amb galetes en aquest ordinador." -ForegroundColor Yellow
            Write-Host "  - Si no tens Firefox: instal·la'l (mozilla.org/firefox), obre'l, entra a youtube.com i inicia sessió."
            Write-Host "    Després torna a engegar aquest script amb -Cookies firefox."
            Write-Host "  - Si fas servir un altre navegador, posa'l: -Cookies edge (o chrome, brave...)."
            Write-Host "  - O exporta un cookies.txt i usa -FitxerCookies C:\camí\cookies.txt"
            exit 1
        }
        $PerfilCookies = $db.Directory.FullName
    }
    $cookieArgs += @("--cookies-navegador", $Cookies)
    if ($PerfilCookies) {
        $cookieArgs += @("--perfil-cookies", $PerfilCookies)
        Write-Host "YouTube: perfil de galetes $PerfilCookies"
    }
    Write-Host "YouTube: faré servir les galetes de $Cookies (hi has de tenir la sessió de YouTube oberta)."
    if ($Cookies -in @("chrome", "edge", "brave", "opera", "vivaldi", "chromium")) {
        Write-Host "  Si falla en llegir-les, tanca del tot el navegador (també la icona de la safata) o fes servir Firefox." -ForegroundColor Yellow
    }
}

function Clear-PendingKeys {
    # En enganxar amb el botó dret, el salt de línia final del porta-retalls pot arribar com un SEGON Enter: sense això,
    # la pregunta següent (el token de Hugging Face) es responia sola, buida, abans que poguessis enganxar-hi res.
    Start-Sleep -Milliseconds 300
    try { $Host.UI.RawUI.FlushInputBuffer() } catch { }
}

function Read-Secret([string]$prompt) {
    Clear-PendingKeys
    $s = Read-Host $prompt -AsSecureString
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringAuto($b).Trim() }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
}

function Ask-YesNo([string]$prompt) {
    Clear-PendingKeys
    return ((Read-Host "$prompt (s/n)").Trim().ToLower() -in @("s", "si", "sí", "y", "yes"))
}

$asked = $false
Write-Host "Per enganxar els tokens, fes servir el BOTÓ DRET del ratolí (Ctrl+V no funciona en aquesta finestra)."
while (-not $env:DADA_WORKER_TOKEN -or $env:DADA_WORKER_TOKEN.Trim().Length -lt 24) {
    $t = Read-Secret "WORKER_TOKEN (Railway > dada-api > Variables)"
    if ($t.Length -ge 24) { $env:DADA_WORKER_TOKEN = $t; $asked = $true }
    else { Write-Host "  Només s'han rebut $($t.Length) caràcters (en calen uns 43). Torna-ho a provar amb el botó dret del ratolí." -ForegroundColor Yellow }
}
if ($SenseParlants) {
    $env:HF_TOKEN = ""
} elseif (-not $env:HF_TOKEN) {
    while ($true) {
        $h = Read-Secret "Token de Hugging Face, comença per hf_ (per separar parlants)"
        if ($h.StartsWith("hf_") -and $h.Length -ge 20) { $env:HF_TOKEN = $h; $asked = $true; break }
        if ($h) {
            Write-Host "  Aquest token no sembla complet ($($h.Length) caràcters). Enganxa'l amb el botó dret del ratolí." -ForegroundColor Yellow
        } elseif (Ask-YesNo "  No has posat cap token. Vols continuar SENSE separar parlants?") {
            break
        }
    }
}
if ($asked -and (Ask-YesNo "Vols que aquest ordinador recordi els tokens i no te'ls torni a demanar? (es desen al teu usuari de Windows; -Oblida per esborrar-los)")) {
    foreach ($n in $saved) {
        $v = [Environment]::GetEnvironmentVariable($n, "Process")
        if ($v) { [Environment]::SetEnvironmentVariable($n, $v, "User") }
    }
    Write-Host "  Desats. La propera vegada no et caldrà enganxar-los."
}
$extra = @($cookieArgs)
if (-not $env:HF_TOKEN) { $extra += "--sense-parlants"; Write-Host "Sense token de Hugging Face: transcriuré sense separar parlants." }
else { Write-Host "Separació de parlants activada (pyannote)." }

# IA local (ADR 0017): si Ollama és engegat, el treballador també fa el matís de context i l'enfocament de titulars
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    if (-not $env:DADA_OLLAMA_MODEL) { $env:DADA_OLLAMA_MODEL = "qwen3:4b-instruct" }
    Write-Host "IA local: Ollama amb el model $env:DADA_OLLAMA_MODEL (si no el tens: ollama pull $env:DADA_OLLAMA_MODEL)"
} else {
    Write-Host "IA local desactivada: instal·la Ollama (ollama.com) si vols el matís de context. Vegeu docs\ia-local.md"
}
Write-Host "Connectant amb $Servidor ... (la primera feina baixa els models: pot trigar uns minuts)"
& $python (Join-Path $root "scripts\transcriu.py") --treballador --servidor $Servidor --dispositiu $Dispositiu @extra
