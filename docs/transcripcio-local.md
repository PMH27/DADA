# Transcripció local amb parlants (opció A, ADR 0013)

Converteix un vídeo o un àudio (fitxer o URL de YouTube, X, TikTok…) en una transcripció **amb parlants** que el validador de DADA
llegeix directament. Tot passa al teu ordinador: l'àudio no surt de la màquina.

```
fitxer o URL ──yt-dlp──▶ àudio ──faster-whisper (AINA, català)──▶ text amb segons
                                └─pyannote community-1──────────▶ qui parla quan
                                                    ▼
                           debat.dada.vtt  (<v SPEAKER_00>…)  →  DADA · Validador · Vídeo
```

> **Estat:** l'script i el format estan provats amb tests (repartiment de paraules entre parlants, sortida VTT/JSON llegida pel
> validador). Els paquets pesants **no s'han instal·lat** a DADA (regla d'or 6): la primera execució real la fas tu, al teu ordinador,
> després de revisar-los amb `guardian` i confirmar-ho.

## 0. Camí ràpid (Windows)
1. Instal·la **Python 3.14** ([python.org](https://www.python.org/downloads/), marca «Add python.exe to PATH») i **Deno**
   (`winget install --id DenoLand.Deno -e`: YouTube exigeix un motor de JavaScript a yt-dlp des de la versió 2025.11).
2. A la carpeta del repositori: `powershell -ExecutionPolicy Bypass -File scripts\treballador-instal.ps1` (un sol cop; et mostra
   les versions exactes i et demana confirmació abans d'instal·lar res).
3. Cada vegada que vulguis que l'ordinador faci feina: `powershell -ExecutionPolicy Bypass -File scripts\treballador.ps1`.
   Et demana el `WORKER_TOKEN` (Railway → `dada-api` → Variables) i el token de Hugging Face (opcional: sense, no separa parlants).
4. A la web, Validador → Vídeo → «Transcriu l'enllaç amb el meu ordinador». Quan l'ordinador estigui connectat, ho veuràs al quadre.

## 1. Instal·lació (una sola vegada, en un venv a part)

No ho instal·lis al venv del backend: són ~3 GB (PyTorch) i el servidor no els necessita.

```powershell
cd C:\camí\a\DADA
py -3.14 -m venv .venv-transcriu
.\.venv-transcriu\Scripts\Activate.ps1
pip install -r scripts\requirements-transcriu.lock.txt
```

`requirements-transcriu.txt` té les 5 dependències directes amb versió exacta; el `.lock.txt`, totes les transitives (resoltes per a
Windows + Python 3.14 el 2026-11-28).

### GPU NVIDIA (opcional, molt més ràpid)

El PyTorch de PyPI per a Windows és **només CPU**, i faster-whisper necessita les DLL de CUDA 12 (`cublas64_12.dll`,
`cudnn64_9.dll`): sense elles surt «Library cublas64_12.dll is not found» i el treballador continua amb la CPU. La solució és
**una sola instal·lació**: el PyTorch amb CUDA 12.8 (`scripts/requirements-gpu.txt`, versions i empremtes sha256 fixades), que
porta aquestes DLL a `torch\lib`; `transcriu.py` les fa visibles a faster-whisper i pyannote també passa a la GPU.

1. Comprova que tens una GPU NVIDIA i un controlador recent: `nvidia-smi` (ha de mostrar la GPU i «CUDA Version: 12.x» o més).
   Si no, actualitza el controlador des de nvidia.com.
2. Instal·la-ho (≈ 2,8 GB):
   ```powershell
   .\.venv-transcriu\Scripts\python -m pip install --no-deps -r scripts\requirements-gpu.txt
   ```
3. Comprova-ho (ha de dir `True` i el nom de la GPU):
   ```powershell
   .\.venv-transcriu\Scripts\python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
   ```
4. Engega el treballador amb `-Dispositiu cuda` (o sense res: `auto` fa servir la GPU si la troba). A la consola veuràs
   `Llibreries de CUDA: …\torch\lib`, «(cuda, int8_float16)» i «Separant parlants amb pyannote (GPU…)».

Temps orientatius per a 20 min d'àudio: CPU, 20–40 min (transcripció) + 10–20 min (parlants); GPU de 4 GB, 3–6 min en total.
Amb 4 GB de VRAM el model `large-v3` en `int8_float16` hi cap (~3 GB): l'script allibera la GPU abans de separar parlants.
Si `int8_float16` dona problemes en una GPU antiga, prova `--precisio int8`. Per tornar a CPU:
`.\.venv-transcriu\Scripts\python -m pip install --no-deps --force-reinstall torch==2.11.0 torchaudio==2.11.1`.

## 2. Token de Hugging Face (només per separar parlants)

1. Crea un compte a Hugging Face i un **token de lectura** (Settings → Access Tokens).
2. Accepta les condicions de [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1).
3. Amb `treballador.ps1`, enganxa'l **amb el botó dret** quan te'l demani. Espera que surti la pregunta abans d'enganxar;
   si la deixes buida, et pregunta si vols continuar sense parlants. Al final et pregunta si vols que l'ordinador **recordi** els
   tokens (es desen a les variables del teu usuari de Windows, no al repositori; `-Oblida` els esborra). `-SenseParlants` no el demana.
   Si un token no funciona (o no has acceptat les condicions), la transcripció arriba igualment, sense parlants, i la consola diu per què.
4. Si fas servir `transcriu.py` directament, defineix-lo només a la sessió (no el desis a cap fitxer del repositori):

```powershell
$env:HF_TOKEN = "hf_..."
```

Sense token pots usar `--sense-parlants` (transcripció sense separar veus). L'script desactiva la telemetria de pyannote
(`PYANNOTE_METRICS_ENABLED=0`) i de Hugging Face (`HF_HUB_DISABLE_TELEMETRY=1`).

## 3. Ús

```powershell
python scripts\transcriu.py debat.mp4                                   # català, amb parlants → debat.dada.vtt
python scripts\transcriu.py "https://www.youtube.com/watch?v=…" --idioma es --parlants 4
python scripts\transcriu.py entrevista.m4a --sense-parlants --format tots  # .vtt i .json
```

| Opció | Per a què |
|---|---|
| `--idioma ca\|es\|auto` | `ca` (per defecte) usa el model AINA `projecte-aina/faster-whisper-large-v3-ca-3catparla`; la resta, `large-v3` |
| `--model` | qualsevol altre model de faster-whisper (p. ex. `large-v3-turbo`, més ràpid) |
| `--parlants N`, `--min-parlants`, `--max-parlants` | si saps quantes persones parlen, la separació encerta més |
| `--format vtt\|json\|tots` | el validador accepta tots dos |
| `--dispositiu auto\|cuda\|cpu`, `--precisio` | per forçar CPU/GPU o el `compute_type` |
| `--sortida carpeta` | on es desa el resultat |

Temps orientatiu: en CPU, la transcripció pot trigar de l'ordre de la durada del vídeo, o més; amb GPU, una fracció. Depèn molt
de l'ordinador.

## 4. Pujar-ho a DADA

1. **Validador → Vídeo**: enganxa l'enllaç del vídeo (perquè els segons obrin YouTube) i **Puja un fitxer…** amb el `.dada.vtt`.
2. Apareix el quadre **Parlants**: assigna cada `SPEAKER_00`, `SPEAKER_01`… a una persona de l'Hemeroteca (o deixa'l «Sense assignar»).
   Si l'etiqueta ja és un nom (`<v Marta Vidal>`), DADA el suggereix.
3. **Analitza**: cada afirmació surt amb el seu segon, el parlant i la persona assignada, i es creua amb les seves declaracions anteriors.

DADA no desa la transcripció: només les afirmacions verificables, amb l'etiqueta del parlant.

## 5. Mode treballador: la web t'encarrega els enllaços (ADR 0015)
Amb aquest mode no cal obrir l'script cada vegada: enganxes l'enllaç a la web (Validador → Vídeo → «Transcriu l'enllaç amb el meu
ordinador») i el teu ordinador el fa sol mentre l'script estigui engegat.

1. Copia el valor de `WORKER_TOKEN` de Railway (servei `dada-api` → Variables). No és el token d'administració.
2. Engega el treballador (deixa la finestra oberta):

```powershell
$env:DADA_WORKER_TOKEN = "<el valor de WORKER_TOKEN>"
$env:HF_TOKEN = "hf_..."
python scripts\transcriu.py --treballador --servidor https://dada-api-production-d32d48d7.up.railway.app
```

L'ordinador pregunta cada 15 s si hi ha feina, la fa i retorna el resultat; si l'apagues, les feines esperen a la cua. Els fitxers
d'àudio que pugis a la web no passen per aquí: els transcriu el servidor amb Speechmatics.

### YouTube: «Sign in to confirm you're not a bot»

YouTube, de vegades, bloqueja les baixades d'una connexió fins que s'hi «inicia sessió». La solució és que yt-dlp faci servir les
**galetes** d'un navegador on tinguis la sessió de YouTube oberta (només es llegeixen al teu ordinador; no s'envien a DADA):

1. Obre **Firefox**, entra a youtube.com i inicia sessió (val més un compte de Google secundari: YouTube pot marcar els comptes
   que es fan servir amb eines de baixada).
2. Engega el treballador amb:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\treballador.ps1 -Cookies firefox
   ```
   (es combina amb la resta: `-Dispositiu cuda -Cookies firefox`). Amb `transcriu.py` directament: `--cookies-navegador firefox`.
   L'script busca sol el perfil de Firefox que té galetes (també el de la versió de la Microsoft Store) i, si no en troba cap,
   t'ho diu abans de demanar-te els tokens: vol dir que Firefox no hi és instal·lat o no s'hi ha obert mai. Si tens diversos
   perfils, pots triar-ne un amb `-PerfilCookies C:\camí\al\perfil` (Firefox → `about:profiles` → «Carpeta arrel»).
3. **Chrome i Edge** a Windows xifren les galetes i sovint yt-dlp no les pot llegir («Could not copy Chrome cookie database» o
   «Failed to decrypt with DPAPI»): tanca'ls del tot o fes servir Firefox. Alternativa: exporta un `cookies.txt` (format Netscape)
   amb una extensió i passa'l amb `-FitxerCookies C:\camí\cookies.txt`. Aquest fitxer és tan sensible com una contrasenya: no el
   posis mai dins del repositori.

Si no vols fer servir galetes: descarrega el vídeo o l'àudio pel teu compte i puja el fitxer (Validador → Vídeo → «Transcriu un fitxer»).

## 6. Límits i avisos

- **Diarització:** pyannote s'equivoca sobretot quan les veus es trepitgen o en intervencions molt curtes. Revisa l'assignació.
- **Descàrrega d'URL:** les condicions d'ús de YouTube i d'altres plataformes poden prohibir descarregar contingut. Fes-ho només per a
  verificació personal i, si pots, usa fitxers propis o subtítols oficials.
- **Llengua barrejada** (debat en català amb intervencions en castellà): el model AINA és només per al català; amb `--idioma auto`
  es detecta una sola llengua per a tot el fitxer.
- Una transcripció de més de 400.000 caràcters (unes 10 hores) no cap al validador: talla-la.
