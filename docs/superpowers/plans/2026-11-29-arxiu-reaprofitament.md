# Arxiu públic i reaprofitament (opció A) — pla d'implementació

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Arxiu públic i consultable de les afirmacions verificades de fonts públiques, amb reaprofitament per font (no tornar a transcriure ni analitzar), avisos d'error i retenció adaptada.

**Architecture:** Mòdul nou `backend/src/dada/modules/archive/` (claus de font, cerca, revisió de xifres, avisos) que llegeix i marca les taules del validador (`ValidationRun`, `ValidationClaimRef`) i reutilitza funcions públiques del nucli (`match_indicator`, `judge_series`) sense modificar `pipeline/`. El validador marca cada anàlisi com a pública/privada i canònica en crear-la. Frontend: pàgina `/arxiu`, bàner de reaprofitament al Validador i pàgina d'avisos per a l'administrador.

**Tech Stack:** FastAPI, SQLModel, Alembic (migració 0010), SQLite FTS5 (ILIKE a PostgreSQL), React + TanStack Query + Tailwind, pytest, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-29-arxiu-reaprofitament-design.md`

## Global Constraints

- `pipeline/` no es modifica (regla 1); només s'hi criden `match_indicator`, `judge_series`, `judge_unverifiable` i `load_indicators`/`verdict_rules`.
- Mai no es desa cos ni transcripció: només afirmacions ≤ 300 caràcters, resum extractiu i metadades (regla 5, `MAX_CLAIM_CHARS`).
- Pública = `article_url` amb `origin = fetched`, o `video_id` no nul. El text enganxat (`pasted_text`) és sempre privat.
- Canònica = primera anàlisi pública d'una `source_key`; les següents de la mateixa font es desen **privades**.
- `ARCHIVE_RECHECK_DAYS = 30`; amagar automàticament amb **3** avisos `nou` de `reporter_hash` diferents; `per_page ≤ 50`; comentari ≤ 500 car.
- Motius d'avís: `cita_incorrecta` | `parlant_equivocat` | `xifra_mal_contrastada` | `altres`. Estats: `nou` | `acceptat` | `rebutjat`.
- Procedència dels vídeos: `dada` | `usuari`.
- Textos de la UI en català; etiquetes fixes: «verificació automàtica», «Avisa d'un error», «Com ho sabem?», «en revisió»,
  «transcripció aportada per un usuari — comprova-la al vídeo». Avís legal de l'arxiu: «Verificació automàtica amb dades oficials.
  Pot contenir errors: cada afirmació enllaça la font original i la dada oficial. Si en veus un, avisa'ns.»
- Veredicte sempre amb text, no només color: Verdader 🟢, Dada imprecisa 🟡, Falta context 🔵, Enganyós 🔴, No verificable ⚪.
- Les escriptures públiques (`POST /api/archive/reports`) passen per `require_client("validator")` i `rate_limited`; tot l'admin, per `require_admin`.
- Proves: `backend/.venv/bin/ruff check src tests` i `backend/.venv/bin/python -m pytest -q` en verd; `npm run check`; E2E amb `E2E_EXECUTABLE=/opt/pw-browsers/chromium npm run e2e -- --trace off`.

## Review Focus

1. **Una font ja canònica tornada a analitzar per un visitant amb parlants diferents** → la nova és privada i la canònica no canvia (test a la Tasca 2).
2. **Enllaços equivalents escrits diferent** (`youtu.be/ID`, `youtube.com/watch?v=ID&t=40s`, `m.youtube.com`, URL amb `utm_*`, `/amp`) → mateixa `source_key` (Tasca 1).
3. **Un sol visitant enviant 3 avisos** (mateixa IP el mateix dia) → no amaga res (Tasca 5).
4. **Connector oficial caigut en tornar a contrastar** → es manté el veredicte anterior i no peta l'obertura de l'informe (Tasca 4).
5. **Purga de 30 dies amb una anàlisi pública antiga** → l'anàlisi, les afirmacions, els veredictes i les evidències es conserven; les privades velles s'esborren (Tasca 6).

---

### Task 1: Model de dades, migració 0010 i claus de font

**Files:**
- Modify: `backend/src/dada/domain/models.py` (`ValidationRun`, `ValidationClaimRef`, `TranscriptionJob`, nova `ErrorReport`)
- Create: `backend/alembic/versions/0010_public_archive.py`
- Create: `backend/src/dada/modules/archive/__init__.py`, `backend/src/dada/modules/archive/keys.py`
- Test: `backend/tests/test_archive_keys.py`

**Interfaces:**
- Produces:
  - `ValidationRun`: `public: bool = False` (index), `source_key: str | None` (index), `canonical: bool = False` (index), `provenance: str | None`, `rechecked_at: datetime | None`, `hidden_reason: str | None`, `admin_log: list = []` (JSON).
  - `ValidationClaimRef`: `hidden: bool = False`, `hidden_reason: str | None`.
  - `TranscriptionJob`: `result_sha256: str | None`.
  - `ErrorReport(id, run_id: int FK index, claim_id: int | None, reason: str, comment: str = "", reporter_hash: str index, status: str = "nou", created_at, resolved_at: datetime | None)`.
  - Taula FTS5 `claim_archive_fts(text)` (només SQLite; `rowid = claim_id`), **indexada per codi** (Tasca 2), no per triggers: la publicitat d'una afirmació només se sap després de crear l'anàlisi.
  - `keys.normalize_url(url: str) -> str`
  - `keys.source_key_for(*, source_type: str, origin: str, source_url: str | None, video_id: str | None) -> str | None` → `yt:<id>` si hi ha `video_id`; `url:<normalitzada>` si `source_type == "article_url"` i `origin == "fetched"`; si no, `None`.
  - `keys.is_public_source(*, source_type: str, origin: str, video_id: str | None) -> bool`
  - `keys.lookup_key(url: str) -> str | None` (per a la consulta prèvia: `yt:` si `parse_video_id(url)`, si no `url:` + normalitzada).

- [ ] **Step 1: Write the failing tests** (`test_archive_keys.py`)

```python
@pytest.mark.parametrize("raw,expected", [
    ("https://WWW.Ara.cat/politica/x/?utm_source=tw&fbclid=1#top", "https://ara.cat/politica/x"),
    ("https://www.elpais.com/a/b.html?outputType=amp", "https://elpais.com/a/b.html"),
    ("https://elpais.com/a/b/amp/", "https://elpais.com/a/b"),
    ("http://vilaweb.cat/noticia?id=5&gclid=x&ref=home", "http://vilaweb.cat/noticia?id=5"),
])
def test_normalize_url(raw, expected): assert normalize_url(raw) == expected

@pytest.mark.parametrize("url", ["https://youtu.be/dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=40s",
                                 "https://m.youtube.com/watch?v=dQw4w9WgXcQ"])
def test_youtube_forms_share_a_key(url): assert lookup_key(url) == "yt:dQw4w9WgXcQ"

def test_public_rules():
    assert is_public_source(source_type="video_transcript", origin="pasted", video_id="dQw4w9WgXcQ")
    assert is_public_source(source_type="article_url", origin="fetched", video_id=None)
    assert not is_public_source(source_type="pasted_text", origin="pasted", video_id=None)
    assert not is_public_source(source_type="video_transcript", origin="uploaded", video_id=None)
    assert source_key_for(source_type="pasted_text", origin="pasted", source_url="https://ara.cat/x", video_id=None) is None

def test_migration_backfills_existing_runs(settings_env):  # run_migrations fins a 0008, inserir 3 runs (vídeo, fetched, pasted), migrar a 0009
    ...  # vídeo i fetched → public+canonical+provenance("usuari" per al vídeo); pasted → privat; dues del mateix vídeo → només la més antiga canònica
```

- [ ] **Step 2: Run to verify they fail** — `cd backend && .venv/bin/python -m pytest -q tests/test_archive_keys.py` → FAIL (mòdul inexistent).
- [ ] **Step 3: Implement** `keys.py` (paràmetres de seguiment a treure: `utm_*`, `fbclid`, `gclid`, `mc_cid`, `mc_eid`, `ref`, `outputType=amp`; sufix `/amp`; reutilitza `dada.modules.validator.youtube.parse_video_id`) i els camps de model. Migració 0010: columnes amb `batch_alter_table`, taula `errorreport`, `CREATE VIRTUAL TABLE claim_archive_fts USING fts5(text)` si el dialecte és SQLite, i backfill en Python (`source_key_for`/`is_public_source`; canònica = `min(id)` per clau; omple `claim_archive_fts` amb les afirmacions de les canòniques).
- [ ] **Step 4: Run tests** → PASS; `pytest -q tests/test_migrations*.py` (si existeix) també.
- [ ] **Step 5: Commit** — `feat(archive): data model, migration 0009 and source keys`

### Task 2: El validador publica, marca canònica i procedència

**Files:**
- Modify: `backend/src/dada/modules/validator/service.py` (`_Source.provenance`, `_run_pipeline`, `validate_transcript`, `build_report`)
- Modify: `backend/src/dada/modules/validator/api.py` (`TranscriptIn.job_id`, `_load_run`)
- Modify: `backend/src/dada/modules/validator/transcription.py` (`_finish` desa `result_sha256`)
- Create: `backend/src/dada/modules/archive/index.py`
- Test: `backend/tests/test_archive_publish.py`

**Interfaces:**
- Consumes: Task 1 (`source_key_for`, `is_public_source`, camps nous).
- Produces:
  - `index.index_run(session, run_id: int) -> None` / `index.unindex_run(session, run_id: int) -> None` / `index.unindex_claim(session, claim_id: int) -> None` (FTS5; no fan res a PostgreSQL).
  - `validate_transcript(..., job_id: str | None = None)`: `provenance = "dada"` si `job_id` és una `TranscriptionJob` `done`, `kind == "url"`, amb el mateix `video_id` (`parse_video_id(job.source_url)`) i `sha256(raw) == job.result_sha256`; si no, `"usuari"` (només quan hi ha `video_id`).
  - `TranscriptIn.job_id: str | None = Field(None, max_length=64)`.
  - `build_report(session, run_id, *, transcript=None, provider_note=None, include_hidden: bool = False)`: veredicte = el **més recent** (`order_by(Verdict.id.desc())`); sense `include_hidden`, les afirmacions amagades no hi surten i `counts["en_revisio"] = n`. `ValidationReportOut` guanya `public: bool`, `canonical: bool`, `provenance: str | None`, `rechecked_at: datetime | None`.
  - `_load_run`: si la run és `public` i sense `hidden_reason`, no demana `k`; en altres casos, com ara. L'admin (`admin_presented`) rep `include_hidden=True`.

- [ ] **Step 1: Write the failing tests** (`test_archive_publish.py`, fixture `local` com a `test_video_verifier_e2e.py`)
  - `test_video_is_public_and_canonical`: POST `/api/validator/transcript` amb `video_url` → informe `public is True`, `canonical is True`, `provenance == "usuari"`.
  - `test_second_analysis_of_same_video_is_private_and_does_not_replace`: segona anàlisi del mateix vídeo amb `speakers` diferents → `public is False`, i `GET /api/archive/lookup` (Tasca 3) — aquí, comprovar a la BD que l'única `canonical` és la primera.
  - `test_pasted_text_with_url_is_private`.
  - `test_provenance_dada_only_with_matching_job`: crear feina d'enllaç, el treballador l'envia (com a `test_transcription.py`), POST amb `job_id` i el mateix text → `"dada"`; amb el text canviat d'un caràcter → `"usuari"`; amb el `job_id` d'una feina d'un altre vídeo → `"usuari"`.
  - `test_public_run_opens_without_key_in_remote` i `test_private_run_still_needs_key_in_remote` (configuració remota com a `test_transcription.py::test_remote_requires_admin_for_transcription`).
  - `test_hidden_claim_excluded_and_counted`: marcar `ValidationClaimRef.hidden` → l'informe no la mostra i `counts["en_revisio"] == 1`; amb token d'admin, sí.
  - `test_public_claims_are_indexed`: després de crear-la, `SELECT rowid FROM claim_archive_fts WHERE claim_archive_fts MATCH '"atur"'` conté els `claim_id`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** A `_run_pipeline`, abans de crear la `ValidationRun`: calcula `key`/`public`; si `public` i ja hi ha una canònica amb la mateixa `source_key` → `public = False`, `canonical = False`; si no, `canonical = public`. Després del `commit`, si `canonical`: `index_run`. A `transcription._finish`, `job.result_sha256 = sha256(vtt)`. A `ValidatorPage`, no hi ha canvis en aquesta tasca.
- [ ] **Step 4: Run** `pytest -q tests/test_archive_publish.py tests/test_validator*.py tests/test_video_verifier_e2e.py tests/test_transcription.py` → PASS.
- [ ] **Step 5: Commit** — `feat(archive): validator marks public/canonical runs and transcript provenance`

### Task 3: API de l'arxiu: consulta prèvia, cerca i filtres

**Files:**
- Create: `backend/src/dada/modules/archive/service.py`, `backend/src/dada/modules/archive/api.py`
- Modify: `backend/src/dada/api/router.py` (incloure `archive_router`)
- Test: `backend/tests/test_archive_api.py`

**Interfaces:**
- Consumes: Task 1–2.
- Produces:
  - `GET /api/archive/lookup?url=` → `LookupOut {found: bool, run_id: int | None, title: str | None, created_at: datetime | None, claims: int, verdicts: dict[str, int]}` (només la canònica, pública i no amagada; `url` ≤ 2000).
  - `GET /api/archive/claims?q=&actor=&verdict=&outlet=&indicator=&source=video|noticia&date_from=&date_to=&page=1&per_page=20` → `ArchivePage {items: list[ArchiveClaimOut], total: int, page: int, per_page: int, notice: str}`.
  - `ArchiveClaimOut {claim_id, run_id, text, speaker: SpeakerOut | None, speaker_label, source: {kind: "video"|"noticia", title, outlet_or_channel, url, video_id, start_s, timestamp, watch_url}, verdict: VerdictOut | None, ai_assisted: bool, provenance: str | None, created_at}`.
  - `GET /api/archive/facets` → `{verdicts: dict[str,int], actors: list[{slug,name,count}] (top 20), outlets: list[{name,count}] (top 20), total: int}`.
  - `service.search_claims(session, filters: ArchiveFilters, page: int, per_page: int) -> tuple[list[ArchiveClaimOut], int]`; `q` amb FTS5 a SQLite (`_fts_terms`/`_fts_query` de `trackrecord.service`, operador `AND`, prefix) i `ILIKE` a PostgreSQL; ordre per data descendent (per `rank` si hi ha `q`).
  - `ARCHIVE_NOTICE` = l'avís legal de les Global Constraints.
  - Límit: `rate_limited("archive", "rate_limit_per_minute")` a tots tres GET.

- [ ] **Step 1: Write the failing tests**: lookup troba amb una altra forma de l'enllaç (`youtu.be/…`) i no troba una font privada; cerca `q="atur"` retorna només afirmacions de canòniques públiques; filtres `verdict=Enganyós`, `actor=marta-vidal-demo`, `source=video`, dates; `per_page=51` → 422; paginació (`total`, segona pàgina); afirmació amagada no surt; `facets.verdicts` coincideix amb els recomptes.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** — `feat(archive): lookup, search and facets API`

### Task 4: Tornar a contrastar les xifres (≥ 30 dies)

**Files:**
- Create: `backend/src/dada/modules/archive/recheck.py`
- Modify: `backend/src/dada/modules/validator/api.py` (`_load_run` crida `recheck_if_stale` per a runs públiques)
- Modify: `backend/src/dada/core/config.py` (`archive_recheck_days: int = 30`)
- Test: `backend/tests/test_archive_recheck.py`

**Interfaces:**
- Consumes: `Claim.slots`, `Verdict.details["indicator"]`, `dada.pipeline.matcher.match_indicator`, `dada.pipeline.verdict_engine.judge_series`, `OfficialGateway.fetch_series(ind, last_n=12)`, `load_indicators`, `verdict_rules`, `Slots.model_validate`.
- Produces: `recheck_run(session, run_id: int, *, gateway=None, now=None) -> dict` (`{"checked": n, "changed": m}`) i `recheck_if_stale(session, run, *, now=None) -> bool`.
  - Només afirmacions amb un veredicte que tingui `details.indicator` (sèries); les de normes i les «No verificable» sense indicador no es toquen.
  - Si el resultat (etiqueta o `official_value` o `official_period`) canvia: `Evidence` + `Verdict` nous amb el mateix format de `details` que fa el nucli i `details["recheck_of"] = <id anterior>`; si no canvia, res de nou. Sempre `run.rechecked_at = now`.
  - `ConnectorError` → es manté el veredicte anterior i es compta a `"errors"`; no s'aixeca cap excepció.
  - Cap crida a la IA ni a la transcripció.
- [ ] **Step 1: Tests:** dades oficials de la fixture canviades (gateway fals que retorna un altre valor) → `changed == 1` i `build_report` mostra el veredicte nou; mateixes dades → `changed == 0`, no hi ha `Verdict` nou; connector que llança `ConnectorError` → veredicte anterior intacte; `recheck_if_stale` no fa res si `rechecked_at` té menys de 30 dies i ho fa si en té més; afirmació de norma ignorada.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5: Commit** — `feat(archive): recheck official figures of archived runs older than 30 days`

### Task 5: Avisos d'error i accions de l'administrador

**Files:**
- Create: `backend/src/dada/modules/archive/reports.py`
- Modify: `backend/src/dada/modules/archive/api.py`
- Test: `backend/tests/test_archive_reports.py`

**Interfaces:**
- Consumes: Task 1–3; `client_ip` (`core/ratelimit.py`), `require_client`, `require_admin`, `Settings.app_secret` (en local sense secret: valor fix de desenvolupament).
- Produces:
  - `POST /api/archive/reports` `{run_id, claim_id?, reason, comment?}` (`extra="forbid"`, comentari ≤ 500) → 201 `{id, hidden: bool}`. Només sobre runs públiques. `reporter_hash = sha256(f"{ip}|{secret}|{date.today()}")`. Duplicat del mateix hash per a la mateixa afirmació → 200 sense crear-ne un altre.
  - `reports.maybe_hide(session, claim_id) -> bool`: amaga (`hidden=True`, `hidden_reason="en revisió: 3 avisos"`, `unindex_claim`) quan hi ha ≥ 3 avisos `nou` amb `reporter_hash` diferents.
  - Admin (`require_admin`): `GET /api/admin/archive/reports?status=nou`, `POST /api/admin/archive/reports/{id}/resolve {status: acceptat|rebutjat}`, `POST /api/admin/archive/claims/{claim_id}/visibility {hidden: bool, reason?}`, `POST /api/admin/archive/claims/{claim_id}/speaker {actor_slug: str | None}`, `POST /api/admin/archive/runs/{run_id}/visibility {public: bool, reason?}`, `POST /api/admin/archive/runs/{run_id}/canonical`, `DELETE /api/admin/archive/runs/{run_id}` (esborra refs, claims, verdicts, evidences, avisos; FTS). Cada acció afegeix `{"at": iso, "action": str, "detail": str}` a `run.admin_log`.
  - Resoldre `rebutjat` de tots els avisos d'una afirmació amagada automàticament la torna a mostrar i reindexar.
- [ ] **Step 1: Tests:** 3 avisos de 3 IP diferents → `hidden`; 3 de la mateixa IP → no; avís sobre una run privada → 404; sense capçalera de client → 403; admin sense token en remot → 401; `canonical` passa a una altra run i la vella deixa de ser-ho; `DELETE` deixa la BD sense rastre de la run (ni FTS); `admin_log` registra cada acció.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5: Commit** — `feat(archive): error reports with auto-hide and admin moderation`

### Task 6: Retenció i documentació de compliment

**Files:**
- Modify: `backend/src/dada/compliance/retention.py`
- Create: `docs/adr/0019-arxiu-public-i-reaprofitament.md`
- Modify: `docs/rgpd/*` (registre de tractaments, DPIA, retenció/drets), `docs/ai-act/*` (etiqueta «verificació automàtica»), `.claude/skills/dada-compliance/SKILL.md`, `CLAUDE.md`
- Test: `backend/tests/test_retention.py` (casos nous)

**Interfaces:**
- Consumes: `ValidationRun.public`, `ErrorReport`.
- Produces: `run_retention` exclou les runs `public` i protegeix les seves `Claim`/`Verdict`/`Evidence`/`TextSegment` (subconsulta de `claim_id` de `ValidationClaimRef` de runs públiques); esborra `ErrorReport` resolts de fa > 365 dies; `report["deleted"]["error_reports"]`.
- [ ] **Step 1: Tests:** run pública de fa 60 dies es conserva amb afirmacions, veredictes i evidències; privada de fa 60 dies s'esborra; avís resolt de fa 400 dies s'esborra, un de `nou` es conserva; `dry_run` compta igual.
- [ ] **Step 2–4:** FAIL → implementar → PASS (suite sencera del backend).
- [ ] **Step 5:** ADR 0019 (context, decisió, alternatives A/B/C, conseqüències), RGPD (finalitat periodística art. 85, conservació indefinida de fonts públiques, supressió a petició via admin, hash diari dels avisos sense IP), CLAUDE.md (secció nova curta). Commit — `feat(archive): keep public analyses in retention; ADR 0019 and compliance docs`

### Task 7: Web: Arxiu, bàner de reaprofitament, avisos i administració

**Files:**
- Modify: `frontend/src/shared/api/client.ts` (tipus `ArchiveClaim`, `ArchivePage`, `ArchiveFacets`, `ArchiveLookup`, `ErrorReportIn`; `ValidationReport` + `public`, `canonical`, `provenance`, `rechecked_at`)
- Create: `frontend/src/features/archive/archiveApi.ts`, `archiveApi.test.ts`, `ArchivePage.tsx`, `ClaimCard.tsx`, `ReportErrorButton.tsx`, `AdminReportsPage.tsx`, `verdictStyle.ts`
- Modify: `frontend/src/app/App.tsx` (rutes `arxiu`, `avisos`), `frontend/src/app/Layout.tsx` (entrada «Arxiu» al grup del Verificador; «Avisos» només si hi ha token d'admin), `frontend/src/features/validator/ValidatorPage.tsx` (bàner de reaprofitament i `job_id`), `AutoTranscribe.tsx` (`onTranscript(vtt, sourceUrl, jobId)`), `ReportView.tsx` (etiquetes de publicació i procedència, «Avisa d'un error»), `validatorApi.ts` (`job_id` al cos de `/transcript`)

**Interfaces:**
- Consumes: API de les Tasques 3 i 5.
- Produces:
  - `archiveApi.lookup(url: string): Promise<ArchiveLookup>`, `searchClaims(filters: ArchiveFilters, page: number): Promise<ArchivePage>`, `facets(): Promise<ArchiveFacets>`, `reportError(body: ErrorReportIn): Promise<{id: number; hidden: boolean}>`, admin: `listReports(status)`, `resolveReport(id, status)`, `setClaimVisibility(id, hidden, reason)`.
  - `verdictStyle(label: string | null): {emoji: string; text: string; className: string}` (els 5 veredictes + «sense veredicte»).
  - `ClaimCard({claim: ArchiveClaim})`: veredicte (emoji + text), cita, parlant, font (enllaç al segon en pestanya nova `noreferrer noopener`), dada oficial; «Com ho sabem?» (`<details>`: regla, sèrie, enllaç oficial, data de consulta); «verificació automàtica», «assistit per IA» si escau, avís de procedència `usuari`; `ReportErrorButton`.
  - Bàner al Validador (pestanyes URL i Vídeo): `useQuery(["archive-lookup", url], …, {enabled: validUrl})` amb debounce de 500 ms → «Aquest vídeo ja està analitzat (fa X, N afirmacions) · Veure l'informe · Analitza'l igualment». «Veure l'informe» navega a `?run=ID`; mentre el bàner és visible, els botons de transcriure/analitzar queden darrere d'«Analitza'l igualment».
- [ ] **Step 1: Vitest** (`archiveApi.test.ts`): `searchClaims` construeix la query sense paràmetres buits; `verdictStyle("Enganyós").emoji === "🔴"`; `verdictStyle(null).text === "Sense veredicte"`.
- [ ] **Step 2–4:** FAIL → implementar → `npm run check` PASS.
- [ ] **Step 5: Commit** — `feat(web): public archive page, reuse banner, error reports and admin review`

### Task 8: E2E i lliurament

**Files:**
- Create: `frontend/e2e/arxiu.spec.ts`

- [ ] **Step 1: E2E:** Validador → Vídeo → exemple de transcripció (amb `video_url`) → Analitza → `/arxiu` mostra les afirmacions amb «verificació automàtica»; cercar «atur» les filtra; tornar a Validador, escriure el mateix enllaç → bàner «ja està analitzat» → «Veure l'informe» obre l'informe; «Avisa d'un error» → motiu → enviat. Cap error de consola ni HTTP ≥ 400 (excepte els esperats).
- [ ] **Step 2:** `cd frontend && E2E_EXECUTABLE=/opt/pw-browsers/chromium npm run e2e -- --trace off` → tot PASS (els 53 existents + els nous).
- [ ] **Step 3:** suite sencera del backend + `npm run check`; commit; push a `claude/intelligent-meitner-3gr55o`; PR; CI en verd; merge amb el SHA complet.
