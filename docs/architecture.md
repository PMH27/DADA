# Arquitectura de DADA

DADA és una aplicació web **local** (backend FastAPI + frontend React) construïda en tres fases sobre un únic nucli compartit.

```
  entrades                nucli compartit (pipeline/)                          sortides
  ────────                ───────────────────────────                          ────────
  titular RSS (F1) ─┐
  text enganxat (F1)─┤    TextSegment ─► afirmacions ─► camps ─► indicador ─► font oficial ─► veredicte
  URL/vídeo (F2)  ──┤        │             (IA: classifica)  (IA: extreu)   (matcher)  (connectors)  (motor de regles)
  àudio en viu (F3)─┘        └───────────────── ai_decision_log (auditoria) ─────────────────────────┘
```

| Capa | On | Notes |
|---|---|---|
| API | `backend/src/dada/api`, `modules/*/api.py` | Routers per mòdul; OpenAPI a `/docs` |
| Nucli | `pipeline/` | `segmenter`, `checkworthiness`, `slot_extractor`, `matcher`, `verdict_engine`, `service` |
| IA | `ai/` | `AIProvider` (rules · ollama · openai_compatible · anthropic), `AuditedProvider`, prompts versionats |
| Fonts oficials | `connectors/official/` | INE, Idescat, Eurostat, Banc d'Espanya, BOE, DOGC; memòria cau en disc; mode demo amb fixtures |
| Premsa | `modules/press/` | catàleg YAML de mitjans, ingesta RSS, clustering, Blindspot, framing |
| Hemeroteca | `modules/trackrecord/` | actors, declaracions, votacions, FTS5, possibles contradiccions amb revisió humana |
| Validador (F2) | `modules/validator/` | descàrrega segura, extractor d'articles, transcripcions, resum TextRank, creuament amb l'Hemeroteca, exportació; API `/api/validator/*` |
| Compliment | `compliance/` | registre d'IA exportable, retenció, informació de transparència |
| Dades | SQLite (WAL + FTS5), Alembic | PostgreSQL possible via `DATABASE_URL` (FTS5 és només SQLite) |
| Frontend | `frontend/src` | React + Vite + TS + Tailwind + TanStack Query + Recharts |

## Com encaixen les fases 2 i 3
- **F2 (validador d'URL/vídeo) — implementada (blocs 4a/4b, ADR 0010):** una *font de segments* (`validator/`) extreu el text o la transcripció, crea
  `TextSegment` (`SegmentSource.ARTICLE_URL` / `PASTED_TEXT` / `VIDEO_TRANSCRIPT`) i crida `verify_text` per tros; després el servei **buida el cos** i només
  conserva afirmacions verificables, veredictes, metadades públiques i un resum extractiu. La vista és `/validador` (frontend `features/validator`).

```
POST /api/validator/{url|text|transcript}
  safe_fetch (SSRF, robots, sense reintents) ─┐
  text enganxat / transcripció .vtt .srt ─────┼─> url_extractor / transcript (cues)
                                              └─> service._run_pipeline ─> verify_text (nucli) ─> _scrub (buida el cos)
                                                     ├─ attribution + crossref ─> candidates «pendent de revisió humana»
                                                     └─ summary (TextRank) ─> ValidationRun + ValidationClaimRef
GET /api/validator/runs/{id}  ·  GET /api/validator/runs/{id}/export?format=json|csv|md   (sense el cos ni la transcripció)
```
- **F3 (debat en temps real):** `live/` capta àudio, fa ASR per fragments i publica cada fragment al `event_bus`; el pipeline ja
  existent els converteix en targetes que s'envien per WebSocket a la vista «Segona pantalla».
- El nucli (`pipeline/`) i el model de dades no canvien: només s'hi afegeixen taules de sessió.

## Modes
`DADA_MODE=demo` (per defecte): fixtures locals (titulars, actors, vots i dades oficials **simulades**; les normes són registres reals
desats) → totes les pantalles funcionen sense xarxa ni claus. `DADA_MODE=live`: RSS i APIs oficials reals, amb memòria cau.

## Regles que no es negocien
Veure `CLAUDE.md` i els ADR: la IA no genera xifres oficials ni veredictes; els mitjans els classifiquen persones; les contradiccions
sempre es revisen a mà; cada sortida d'IA es registra; només es desa el titular/entradeta, mai el cos de les notícies.
