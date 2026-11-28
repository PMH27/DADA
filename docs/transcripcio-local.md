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

**GPU NVIDIA (opcional).** La roda de PyTorch de PyPI per a Windows és només CPU, i la transcripció també funciona sense GPU (més lenta).
Per usar la GPU:
- **pyannote:** reinstal·la `torch==2.11.0` i `torchaudio==2.11.1` des de l'índex CUDA de PyTorch (l'ordre exacta és a
  [pytorch.org/get-started](https://pytorch.org/get-started/locally/)).
- **faster-whisper:** necessita cuBLAS i cuDNN 9 per a CUDA 12 (vegeu la secció «GPU» de
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper#gpu)).

Amb 4 GB de VRAM: el model `large-v3` en `int8_float16` hi cap (~3 GB). L'script allibera la GPU abans de separar parlants, perquè no
calgui tenir els dos models alhora.

## 2. Token de Hugging Face (només per separar parlants)

1. Crea un compte a Hugging Face i un **token de lectura** (Settings → Access Tokens).
2. Accepta les condicions de [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1).
3. Defineix-lo només a la sessió (no el desis a cap fitxer del repositori):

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

## 6. Límits i avisos

- **Diarització:** pyannote s'equivoca sobretot quan les veus es trepitgen o en intervencions molt curtes. Revisa l'assignació.
- **Descàrrega d'URL:** les condicions d'ús de YouTube i d'altres plataformes poden prohibir descarregar contingut. Fes-ho només per a
  verificació personal i, si pots, usa fitxers propis o subtítols oficials.
- **Llengua barrejada** (debat en català amb intervencions en castellà): el model AINA és només per al català; amb `--idioma auto`
  es detecta una sola llengua per a tot el fitxer.
- Una transcripció de més de 400.000 caràcters (unes 10 hores) no cap al validador: talla-la.
