# ADR 0015 — Transcripció automàtica des de la web: Speechmatics (fitxers) + l'ordinador de la persona (enllaços)

**Estat:** acceptat (2026-11-29) per la persona responsable («B + C»). Completa l'ADR 0013 (opció A, script local).

## Context
La persona vol transcriure des de la web, sense instal·lar res. YouTube bloqueja les descàrregues des de centres de dades
(Railway) i el navegador no pot baixar YouTube (CORS); per tant, un enllaç només es pot baixar des d'una connexió domèstica.

## Decisió
- **B · Fitxer → Speechmatics.** `POST /api/transcription/jobs/file?language=ca|es|auto`, amb el fitxer com a **cos binari** (sense
  multipart, per no afegir `python-multipart`; regla 6). El servidor el passa en flux a un fitxer temporal, el reenvia a
  `https://eu1.asr.api.speechmatics.com/v2/jobs` (multipart `config` + `data_file`, `diarization: speaker`; API verificada el 2026-11-29 a
  la documentació oficial) i l'esborra. `GET /api/transcription/jobs/{id}` consulta l'estat (com a molt cada 5 s); quan és `done`, baixa
  el `json-v2`, el converteix a WebVTT amb `<v Parlant N>` (`S1` → «Parlant 1», `UU` → «Parlant no identificat») i esborra la feina a
  Speechmatics. Límit de pujada 500 MB (Speechmatics accepta < 1 GB). Clau: `SPEECHMATICS_API_KEY` (sense clau, l'opció no apareix).
  Preu publicat: des de 0,12 $/h, amb 100 $ de crèdit inicial.
- **C · Enllaç → l'ordinador.** `POST /api/transcription/jobs/url` posa la feina a la cua. L'ordinador executa
  `scripts/transcriu.py --treballador --servidor <API>` amb `DADA_WORKER_TOKEN`: demana feina (`/worker/claim`, termini de 30 min amb
  batecs cada minut), baixa i transcriu a casa (ADR 0013) i retorna el WebVTT (`/worker/jobs/{id}/result`) o l'error (`/fail`).
  Si el termini caduca, la feina torna a la cua (3 intents). L'ordinador sempre inicia la connexió: cap port obert.
- El resultat omple la pestanya **Vídeo** (origen `transcribed`) i segueix el flux de sempre: assignar parlants → verificar.

## Seguretat i dades
- En remot, crear i consultar feines exigeix el **token d'administració** (cost i feina a l'ordinador). `WORKER_TOKEN` és un token
  diferent (≥ 24 caràcters, no pot ser l'admin) i només serveix per als endpoints del treballador.
- L'àudio no es desa; el text de la transcripció es buida a les **24 h** i la feina s'esborra als 7 dies (retenció diària).
- En mode demo no surt cap petició: el fitxer dona una transcripció simulada (`data/fixtures/transcription/demo.vtt`).
- RGPD: Speechmatics és un nou encarregat (regió EU1); addendes al registre d'activitats i a la DPIA.

## Alternatives descartades
Transcripció al navegador (WebGPU): sense instal·lació, però qualitat inferior en català, diarització poc madura, necessitaria un
paquet npm nou i canviar la CSP; i tampoc no resol YouTube.
