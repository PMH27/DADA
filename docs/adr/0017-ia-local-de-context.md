# ADR 0017 — IA local de context (Ollama a l'ordinador de la persona), entrenable i que només rebaixa

**Estat:** acceptat (2026-11-29) per la persona responsable («model en local, entrenat per nosaltres»).

## Decisió
- **On corre:** a l'ordinador de la persona, amb Ollama; el servidor no executa cap model. Feines a la taula `aijob`, servides pel
  mateix treballador que transcriu (`/api/ai/worker/*`, `WORKER_TOKEN`). L'ordinador rep el prompt versionat i l'esquema; mai les
  dades privades de validació. `LOCAL_AI=auto|off`.
- **Matís de context (`claim_context`, prompt `context-v1`):** per a cada afirmació d'un informe del validador s'envia l'afirmació i
  el tros de conversa (≈ 1.400 caràcters). Sortida tancada (tipus, to, matís, motiu, cita, confiança). Validació: esquema, **cita
  literal** del context, confiança ≥ 0,6. **Només rebaixa** «Verdader» → «Falta context»; es desa a `ValidationClaimRef.context_ai`
  i el `Verdict` original queda intacte. L'informe passa a «assistit per IA».
- **Enfocament de titulars (`outlet_framing`, `framing-v1`):** vegeu l'ADR 0016.
- **Model:** base Qwen3-4B-Instruct-2507 (Apache-2.0, text, cap a 4 GB en Q4); s'entrena amb QLoRA (`scripts/ia_context/entrena.py`)
  sobre afirmacions etiquetades primer per Claude Opus 5.5 (`etiqueta_primera_passada.py`) i revisades per la persona
  (pantalla «IA local · revisió», només al navegador). Guia pas a pas: `docs/ia-local.md`.

## Privacitat i registre
El context és text de tercers: només viu a la feina fins que l'ordinador respon (≤ 24 h; retenció diària). El registre d'IA guarda
longitud + sha256 de l'entrada, no el text. L'etiquetatge amb l'API d'Anthropic és una activitat local de la persona per crear dades
d'entrenament (declaracions públiques), fora del servidor de DADA.

## Per què només rebaixa
La regla d'or 2 diu que el veredicte el calcula un motor determinista. Un matís que només pot afegir prudència («falta context»)
amb una cita verificable no introdueix xifres ni afirma res de nou; pujar un veredicte o canviar-ne un altre sí que ho faria.
