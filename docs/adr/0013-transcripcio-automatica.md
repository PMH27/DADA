# ADR 0013 — Transcripció automàtica amb detecció de parlants

**Estat:** acceptat (2026-11-28): **opció A** (tot local). Paquets fixats però **no instal·lats** a DADA: la persona els instal·la al seu
ordinador després de `guardian` i confirmació explícita (regla d'or 6). B i C queden com a alternatives futures.

## Objectiu
A partir d'un **fitxer** d'àudio/vídeo o d'una **URL** (YouTube, X, TikTok, Instagram…): transcriure amb marques de temps, **separar
els parlants** (diarització), assignar cada parlant a un actor conegut i verificar cada afirmació amb el nucli actual.

## Programari existent (no cal crear-lo de zero)

| Peça | Opció | Català | Notes |
|---|---|---|---|
| Descàrrega d'URL | **yt-dlp** | — | Suporta YouTube i centenars de xarxes. Des d'IP de centre de dades (Railway) YouTube sol bloquejar («Sign in to confirm you're not a bot»); des d'una connexió domèstica funciona. Les condicions d'ús de YouTube prohibeixen descarregar: risc legal a valorar. |
| Transcripció (local) | **faster-whisper** + model **AINA** `projecte-aina/faster-whisper-large-v3-ca-3catparla` (Apache-2.0, 710 h de TV catalana) | ✅ el millor obert per al català | GPU de 4 GB: viable (int8). CPU: ~1–2× la durada de l'àudio. |
| Alineació + diarització (local) | **WhisperX** + **pyannote** `speaker-diarization-community-1` | independent de la llengua | Requereix token de Hugging Face i acceptar la llicència del model. DER publicat ~11 % en vídeos (VoxConverse). |
| Tot en un (API) | **Speechmatics** | ✅ WER 4,7 % (FLEURS, dada del proveïdor) | Diarització inclosa; empresa del Regne Unit (adequació RGPD). Només `httpx`: **cap paquet nou**. |
| Tot en un (API) | **AssemblyAI** | ✅ WER 5,1 % (dada del proveïdor) | Diarització; EUA. Només `httpx`. ~0,3–0,45 $/h. |

## Opcions

**A. Tot local al teu ordinador (recomanada per privacitat i cost 0).** Un script `scripts/transcriu.py` (yt-dlp → faster-whisper AINA →
pyannote) genera una transcripció amb parlants i la puja a DADA. Res surt del teu ordinador, no hi ha bloquejos de YouTube i aprofita
la GPU. Paquets nous (només al teu `venv`, no a la imatge del servidor): `yt-dlp`, `faster-whisper`, `whisperx`/`pyannote.audio` (+ `torch`).

**B. API al servidor (la més senzilla d'usar).** Puges el fitxer (o una URL directa d'àudio) a la web i el backend crida Speechmatics o
AssemblyAI. Sense paquets nous; cal una clau d'API, cost per hora i actualitzar el registre d'activitats i la DPIA (l'àudio surt cap a un
encarregat). Les URL de YouTube continuarien sent un problema des del servidor.

**C. Híbrida:** A per a YouTube/xarxes (descàrrega a casa) i B com a alternativa quan no tinguis l'ordinador.

## Capa comuna (feta, 2026-11-28)
Capa comuna a totes les opcions: transcripcions **amb parlants** (WebVTT `<v Nom>`, SRT/text «Nom: …», JSON de WhisperX), grups de
segments que no barregin parlants, afirmacions atribuïdes a cada parlant, i a la pantalla una assignació «SPEAKER_00 → Pedro Sánchez»
abans de verificar (amb creuament a l'Hemeroteca per orador).

## Fonts
[faster-whisper català (AINA)](https://huggingface.co/projecte-aina/faster-whisper-large-v3-ca-3catparla) ·
[WhisperX i diarització](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/whisperx-diarization-word-level-timestamps) ·
[pyannote en producció](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/pyannote-speaker-diarization-production) ·
[Speechmatics català](https://www.speechmatics.com/speech-to-text/catalan) ·
[AssemblyAI multilingüe](https://www.assemblyai.com/blog/multilingual-speech-to-text-api) ·
[yt-dlp i IP de centres de dades](https://dev.to/osovsky/i-was-building-a-cloud-video-service-youtube-turned-me-into-an-ip-trafficker-1l9o)

## Implementació (2026-11-28)
- **Capa comuna** (`modules/validator/transcript.py`, `service.py`, `api.py`): parlants a WebVTT `<v Nom>`, a l'inici de línia
  (`SPEAKER_00:`, `Nom Cognom:`, `MODERADORA:`) i al JSON; els trossos no barregen parlants; `POST /api/validator/transcript` accepta
  `speakers` (etiqueta → slug o `null`, ≤ 30) i `POST /api/validator/transcript/speakers` previsualitza parlants i actor suggerit **sense
  desar res**. Atribució per afirmació: `assignat` (persona) > `etiqueta` (el nom coincideix amb un sol actor) > sense assignar; l'orador
  global (`speaker_slug`) només val per a les línies sense parlant. `ValidationClaimRef.speaker_label` (migració 0006, ≤ 60 caràcters).
- **UI:** quadre «Parlants» a la pestanya Vídeo (assignació abans de verificar) i resum de parlants a l'informe.
- **Opció A:** `scripts/transcriu.py` (yt-dlp → faster-whisper/AINA → pyannote community-1, repartiment per paraula i tall on canvia
  el parlant) → `.dada.vtt`/`.dada.json`. Dependències a `scripts/requirements-transcriu.txt` i `.lock.txt` (Windows + Python 3.14).
  Telemetria de pyannote i Hugging Face desactivada. Guia: `docs/transcripcio-local.md`. Funcions pures provades a
  `backend/tests/test_transcriu_script.py`; **l'execució real amb els models no s'ha provat** (cap paquet instal·lat).
