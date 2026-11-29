# Cercador de posicionament i web reduïda — pla d'implementació

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Menú reduït a Titulars · Temes · Mitjans · Cercador, i un Cercador que mostra, per a cada mitjà, l'angle i la posició als dos eixos amb què ha titulat un tema, a partir d'una anàlisi de cada titular precalculada en segon pla (regles a l'instant, IA després).

**Architecture:** Mòdul nou `backend/src/dada/modules/search/` (angles per regles, planificador d'IA, cerca i agregació) i `backend/src/dada/ai/angle.py` (prompt `angle-v1`, esquema i validació). La IA va per un client HTTP compatible amb OpenAI (Groq) amb configuració pròpia; si no n'hi ha, la cua `aijob` existent (tipus nou `article_angle`) per al treballador amb Ollama. La cerca fa servir FTS5 sobre `article` i `config/synonyms.yaml`, més una ampliació de la consulta per IA desada a la cau.

**Tech Stack:** FastAPI, SQLModel, Alembic (0009), SQLite FTS5, httpx, APScheduler; React, TanStack Query, Recharts (`ScatterChart`), Tailwind; pytest + respx, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-29-cercador-posicionament-design.md`

## Global Constraints

- Cap paquet nou (regla 6). Groq per `httpx` amb l'API `POST {base}/chat/completions`, `response_format: {"type": "json_object"}`, `temperature: 0`.
- Configuració nova (`core/config.py`): `angle_ai_base_url: str = "https://api.groq.com/openai/v1"`, `angle_ai_api_key: str | None = None`, `angle_ai_model: str | None = None`, `angle_ai_daily_requests: int = 200`, `angle_ai_per_minute: int = 20`, `angle_ai_batch: int = 20`, `angle_ai_interval_minutes: int = 10`, `search_rate_per_minute: int = 30`. Separada d'`AI_PROVIDER`.
- Angles (clau → etiqueta): `economic` Econòmic, `social` Social, `politic` Polític / partidista, `judicial` Judicial / legal, `institucional` Institucional, `identitari` Identitari / nacional, `seguretat` Seguretat / ordre públic, `internacional` Internacional, `huma` Humà / testimonial; més `indeterminat` (no compta als %).
- Eixos −3..+3; cita (`evidence`) ≤ 160 caràcters, **literal** del titular o l'entradeta del mateix titular; mitjans amb codis neutres `M1`, `M2`… al prompt.
- Cerca: `q` 2–100 car.; `days` 1–90 (per defecte 90); ≤ 300 titulars per cerca (els més recents) i ≤ 30 per mitjà a la resposta; mitjana dels eixos arrodonida a 0,5; **≥ 3** titulars puntuats per IA per mostrar-la; ampliació ≤ 8 termes, cau 7 dies; cau en memòria de 5 min per consulta.
- Textos fixos: avís `«Aproximat i assistit per IA: mostra com en parlen aquests titulars, no la línia editorial del mitjà. Cada posició porta el titular que la justifica.»`; `«IA pendent»`; `«pocs titulars»`; `«També he cercat:»`; `«Cap titular sobre aquest tema en els últims {days} dies.»`; peu `«Transparència i metodologia»`.
- Capes separades: la classificació general del mitjà (`auto_classification.effective_value`) mai no es barreja amb la mitjana dels titulars.
- Comandes: `cd backend && .venv/bin/ruff check src tests && .venv/bin/python -m pytest -q`; `cd frontend && npm run check`; `E2E_EXECUTABLE=/opt/pw-browsers/chromium npm run e2e -- --trace off`.

## Review Focus

1. **Groq respon text que no és JSON, o JSON amb un titular inexistent** → el lot no trenca res: aquells titulars es queden amb regles i es tornen a provar a la passada següent, com a molt 3 vegades (Tasca 2).
2. **Consulta amb caràcters especials de FTS5** (`"`, `*`, `-`, `OR`, `NEAR(`) → no hi ha error 500; es tracten com a text (Tasca 3).
3. **Mitjà amb 2 titulars analitzats per IA i 10 pendents** → «pocs titulars», sense posició, però sí amb els angles per regles i el comptador de pendents (Tasca 3).
4. **Pressupost diari esgotat a mitja passada** → s'atura net, sense perdre els resultats ja desats; la cerca continua amb sinònims (Tasques 2 i 3).
5. **Titular purgat per retenció** → la seva anàlisi i la seva fila de FTS desapareixen; cap cerca retorna titulars orfes (Tasca 1).

---

### Task 1: Angles per regles, model, migració 0009 i índex de titulars

**Files:**
- Create: `config/angles.yaml` (format de `config/focus.yaml`: `pes_titular`, `min_puntuacio`, `prioritat`, `angles: {clau: {etiqueta, descripcio, termes, arrels, frases}}`)
- Create: `backend/src/dada/modules/search/__init__.py`, `backend/src/dada/modules/search/angles.py`
- Modify: `backend/src/dada/domain/models.py` (`ArticleAngle`, `SearchExpansion`)
- Create: `backend/alembic/versions/0009_article_angles_and_search.py`
- Modify: `backend/src/dada/modules/press/analysis.py` (`process_articles` crida `compute_rule_angles`), `backend/src/dada/compliance/retention.py` (esborrar `ArticleAngle` dels articles purgats), `backend/src/dada/core/bootstrap.py` (en demo, `apply_demo_angles`)
- Create: `data/fixtures/angles/demo.json` (`{"items": [{"title": <titular de demo>, "angles": [...], "esquerra_dreta": n, "nacional": n, "evidence": "<fragment literal>"}]}` per a ~30 titulars de `headlines.json`)
- Test: `backend/tests/test_search_angles.py`

**Interfaces:**
- Produces:
  - `ArticleAngle(article_id: int PK FK, angles: list[str] JSON, esquerra_dreta: int | None, nacional: int | None, evidence: str = "", engine: str = "rules", model: str | None, prompt_version: str = "rules-v1", attempts: int = 0, computed_at: datetime)`.
  - `SearchExpansion(query: str PK, terms: list[str] JSON, model: str, created_at: datetime)`.
  - FTS5 `article_fts(title, summary)` amb `content='article'`, `content_rowid='id'` i triggers d'insert/delete/update (patró de `statement_fts` a la migració 0003); backfill `INSERT INTO article_fts(article_fts) VALUES('rebuild')`. Només SQLite.
  - `angles.load_angle_config(config_dir: Path) -> AngleConfig` i `angles.ANGLE_LABELS: dict[str, str]`.
  - `angles.classify_angles(title: str, summary: str, cfg: AngleConfig) -> list[str]` (1–2 claus, o `["indeterminat"]`).
  - `angles.compute_rule_angles(session) -> int`: crea `ArticleAngle(engine="rules")` per als articles que no en tenen.
  - `angles.apply_demo_angles(session, fixtures_dir: Path) -> int`: sobreescriu amb `engine="demo"` els titulars que casen per títol exacte.

- [ ] **Step 1: Tests** — `test_classify_angles` (paràmetres ca/es: «El preu del lloguer puja un 12 %» → `economic` primer; «El Suprem rebutja el recurs» → `judicial`; «Els veïns denuncien desnonaments» → `social` o `huma`; text neutre → `["indeterminat"]`); `test_compute_rule_angles_is_idempotent`; `test_demo_angles_loaded` (bootstrap en demo → hi ha `engine == "demo"` amb eixos); `test_fts_finds_article_and_follows_deletes` (cerca `MATCH '"lloguer"'` troba l'article; després de purgar-lo per retenció, ni FTS ni `ArticleAngle`).
- [ ] **Step 2: Run** `pytest -q tests/test_search_angles.py` → FAIL.
- [ ] **Step 3: Implement.** Reutilitza la lògica de puntuació de `modules/press/focus.py` (termes/arrels/frases amb `normalize` i formes canòniques) en lloc de duplicar-la; si no és reutilitzable tal qual, extreu-ne una funció comuna dins de `modules/press/`.
- [ ] **Step 4: Run** → PASS, i `pytest -q tests/test_retention*.py tests/test_focus*.py`.
- [ ] **Step 5: Commit** — `feat(search): rule-based angles, ArticleAngle, article FTS index (migration 0009)`

### Task 2: IA en segon pla (Groq o treballador) amb pressupost

**Files:**
- Create: `backend/src/dada/ai/angle.py`, `backend/src/dada/modules/search/ai_engine.py`, `backend/src/dada/modules/search/scheduler.py`
- Modify: `backend/src/dada/core/config.py` (camps de les Global Constraints), `backend/src/dada/ai/local_jobs.py` (`enqueue_article_angles`, handler a `submit` per `kind == "article_angle"`), `backend/src/dada/main.py` (tasca cada `angle_ai_interval_minutes`, `max_instances=1`, `coalesce=True`), `.env.example`
- Test: `backend/tests/test_search_ai.py`

**Interfaces:**
- Consumes: `ArticleAngle` (Task 1), `AIDecisionLog`, `local_jobs.enabled`, `ANGLE_LABELS`.
- Produces:
  - `angle.PROMPT_VERSION = "angle-v1"`, `angle.SYSTEM_PROMPT: str`, `angle.SCHEMA: dict` (`{"items": [{"id": str, "angles": [str] (1–2, enum de les 9 claus), "esquerra_dreta": int, "nacional": int, "evidence": str ≤160}]}`).
  - `angle.build_batch(articles: list[tuple[Article, Outlet]]) -> tuple[str, dict[str, dict]]` → (prompt d'usuari amb `[A1 · M2] titular\nentradeta`, mapa privat `A1 → {article_id, title, summary}`); codis `M*` per mitjà dins del lot, sense noms ni dominis.
  - `angle.validate(raw: dict, private: dict[str, dict]) -> dict[int, AngleOut]`; `AngleOut(angles: list[str], esquerra_dreta: int | None, nacional: int | None, evidence: str)`. Si la cita no és literal (comparació normalitzant espais i majúscules) → eixos `None` i `evidence = ""`, però l'angle es queda; angles desconeguts → es descarten; cap angle vàlid → l'element es descarta.
  - `ai_engine.GroqEngine(settings, client: httpx.Client | None = None)` amb `.available -> bool` i `.complete_json(system: str, user: str) -> dict`; llança `EngineBusy(retry_after: float | None)` amb 429 i `EngineError` per a la resta.
  - `scheduler.run_angle_pass(session, settings=None, *, engine=None, now=None) -> dict` (`{"batches", "scored", "discarded", "stopped": None | "budget" | "rate" | "error", "queued_local"}`): tria articles amb `engine == "rules"` i `attempts < 3`, primer els de les últimes 24 h i després la resta per data descendent; agrupa per `cluster_id` i, els que no en tenen, per ordre de data (lots ≤ `angle_ai_batch`); per lot, una crida i un `AIDecisionLog(provider="groq", task="article_angle", prompt_version="angle-v1", input_text=<prompt d'usuari>, output=<raw>)`; desa `engine="groq"`, `model`, `prompt_version`; `attempts += 1` als descartats.
  - `scheduler.requests_today(session, now) -> int` (recompte de `AIDecisionLog` amb `task in {"article_angle", "search_expansion"}` i `provider == "groq"` del dia UTC); límit per minut amb comptador en memòria.
  - Sense Groq però amb `local_jobs.enabled(settings)`: `local_jobs.enqueue_article_angles(session, batches)` (un `AIJob` amb ≤ 5 lots, `ref="angles:<data>"`, sense duplicar articles ja encuats); el handler de `submit` aplica `angle.validate` i desa `engine="ollama"`.
- [ ] **Step 1: Tests (respx per a Groq):** lot vàlid → eixos desats i registre d'IA; cita inventada → eixos `None` i angle conservat; JSON trencat / id inexistent → `attempts == 1` i segueix `rules`; a la 3a fallada ja no es torna a triar; 429 amb `Retry-After` → `stopped == "rate"`; pressupost (`angle_ai_daily_requests=1`) → una sola crida i `stopped == "budget"`; el prompt no conté cap `slug` ni nom de mitjà; prioritat de les últimes 24 h; sense clau i amb `WORKER_TOKEN` → `queued_local > 0` i `POST /api/ai/worker/jobs/{id}/result` desa `engine == "ollama"`; sense res → `{"batches": 0}`.
- [ ] **Step 2–4:** FAIL → implementar → PASS (+ `tests/test_local_ai.py`).
- [ ] **Step 5: Commit** — `feat(search): background AI angles via Groq free tier or the local worker, with daily budget`

### Task 3: API de cerca i agregació per mitjà

**Files:**
- Create: `backend/src/dada/modules/search/service.py`, `backend/src/dada/modules/search/api.py`
- Modify: `backend/src/dada/api/router.py` (`search_router`)
- Test: `backend/tests/test_search_api.py`

**Interfaces:**
- Consumes: Tasks 1–2; `core.synonyms.synonyms().canonical`, `trackrecord.service._fts_terms`/`_fts_query` (o equivalents locals), `auto_classification.published_map`/`effective_value`.
- Produces:
  - `service.expand_query(session, q: str, settings, *, engine=None) -> tuple[list[str], list[str]]` → (sinònims, termes d'IA). Termes d'IA: cau `SearchExpansion` (≤ 7 dies); si no n'hi ha i hi ha motor i pressupost, una crida amb `system` fix «Dona fins a 8 termes de cerca relacionats en català i castellà, JSON {"terms": [...]}», validada (strings 2–40 car., sense duplicats, ≤ 8) i registrada (`task="search_expansion"`); si no, `[]`.
  - `service.search(session, q: str, *, days: int = 90, drop_terms: set[str] = frozenset(), settings=None, engine=None, now=None) -> SearchOut`.
  - `SearchOut {query, terms: {synonyms: list[str], ai: list[str]}, days, total, pending, outlets: list[OutletResult], map: list[MapPoint], notice}`;
    `OutletResult {slug, name, n, angles: list[{angle, label, pct}], indeterminate: int, pending: int, axes: {esquerra_dreta: AxisOut, nacional: AxisOut}, general: {esquerra_dreta: int | None, nacional: int | None}, headlines: list[HeadlineOut]}`;
    `AxisOut {value: float | None, n: int, note: str | None}` (`note = "pocs titulars"` si `n < 3`);
    `HeadlineOut {article_id, title, url, published_at, angles, esquerra_dreta, nacional, evidence, engine, ai_assisted}`;
    `MapPoint {slug, name, esquerra_dreta: float, nacional: float, n: int}` (només mitjans amb tots dos eixos).
  - `GET /api/search?q=&days=&drop=` (`drop` repetible) → `SearchOut`; `rate_limited("search", "search_rate_per_minute")`; cau en memòria de 5 min per (q normalitzada, days, drop).
  - Consulta FTS: cada terme entre cometes dobles (s'eliminen les cometes de l'usuari), units amb `OR`; a PostgreSQL, `ILIKE` per terme.
- [ ] **Step 1: Tests:** «habitatge» troba titulars amb «lloguer»/«vivienda» (sinònims o ampliació amb respx); la segona cerca no fa cap crida (cau `SearchExpansion`); `drop=lloguer` el treu; `days=7` filtra; `q` de 1 o 101 car. → 422; consulta `"habitatge OR * NEAR(` → 200; mitjà amb 2 puntuats → `axes.esquerra_dreta.value is None` i `note == "pocs titulars"`; mitjana arrodonida a 0,5 (−1, −1, 0 → −0,5); `general` ve d'`effective_value` i no canvia la mitjana; més de 300 coincidències → `total` és el real, i se'n processen 300; cap coincidència → `outlets == []`; `notice` exacte.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5: Commit** — `feat(search): topic search API with synonyms, cached AI query expansion and per-outlet positioning`

### Task 4: Web: menú reduït i pàgina Cercador

**Files:**
- Modify: `frontend/src/app/Layout.tsx` (`SECTIONS` → una secció «Premsa» amb Titulars, Temes, Mitjans i metodologia, Cercador; `TABS = ["/", "/temes", "/mitjans", "/cercador"]`; peu amb enllaç «Transparència i metodologia» a `/transparencia`), `frontend/src/app/App.tsx` (ruta `cercador`; les altres rutes es mantenen), `frontend/src/shared/api/client.ts` (tipus de Task 3), `frontend/src/shared/ui/icons.tsx` (icona de cerca si no n'hi ha)
- Create: `frontend/src/features/search/searchApi.ts`, `searchApi.test.ts`, `SearchPage.tsx`, `PositionMap.tsx`, `OutletRow.tsx`, `angleStyle.ts`

**Interfaces:**
- Consumes: `GET /api/search` (Task 3).
- Produces:
  - `searchApi.searchTopic(q: string, days: number, drop: string[]): Promise<SearchResult>` (sense paràmetres buits; `drop` repetit).
  - `SearchPage`: `h1` «Cercador»; camp i botó «Cerca»; l'estat es reflecteix a l'URL (`?q=&days=&drop=`) perquè es pugui compartir; etiquetes «També he cercat:» amb un botó × per terme (afegeix a `drop`); avís (`notice`); `PositionMap` (Recharts `ScatterChart`, X esquerra–dreta, Y centralisme–sobiranisme, −3..+3, cada punt amb el nom del mitjà, mida segons `n`) i, a sota, una `<table>` equivalent per accessibilitat; llista d'`OutletRow` (angles en %, eixos amb `n` o «pocs titulars», «Classificació general: …» en una línia separada, «IA pendent: N», desplegable amb els titulars i la seva cita; enllaç a l'original en pestanya nova `noreferrer noopener`); estat buit amb el text exacte.
  - `angleStyle(key: string): {label: string; className: string}` per a les 9 claus i `indeterminat`.
- [ ] **Step 1: Vitest:** `searchTopic` construeix `q`, `days` i `drop` repetit; `angleStyle("economic").label === "Econòmic"`.
- [ ] **Step 2–4:** FAIL → implementar → `npm run check` PASS.
- [ ] **Step 5: Commit** — `feat(web): reduced menu (Titulars, Temes, Mitjans, Cercador) and topic search page`

### Task 5: E2E, documentació i lliurament

**Files:**
- Modify: `frontend/e2e/screens.spec.ts` (el test del menú només recorre Titulars, Temes, Mitjans i metodologia, Cercador; afegir `/cercador` a `SCREENS`; les pàgines descatalogades continuen a `SCREENS` per URL)
- Create: `frontend/e2e/cercador.spec.ts`
- Create: `docs/adr/0018-cercador-de-posicionament.md`
- Modify: `docs/ai-act/com-s-explica.md` (o `docs/methodology-spectrum.md`: secció «Cercador»), `docs/ai-act/*` registre de riscos (fila nova: posició aproximada de titulars, Groq com a encarregat), `docs/rgpd/*` (Groq rep només titulars públics), `CLAUDE.md` (secció curta), `docs/superpowers/specs/2026-11-29-arxiu-reaprofitament-design.md` i el seu pla (l'ADR de l'arxiu passa a ser el 0019 i la migració, la 0010)

- [ ] **Step 1: E2E** `cercador.spec.ts`: menú amb 4 entrades (i no «Validador URL/vídeo»); `/validador` encara carrega per URL; Cercador → «Rodalies» (tema de les fixtures) → es veu l'avís, el mapa (o la taula equivalent) i almenys 2 files de mitjà; en desplegar-ne una, hi ha un titular amb la cita; treure un terme de «També he cercat» (si n'hi ha) actualitza l'URL; cerca sense resultats → text buit exacte. Cap error de consola.
- [ ] **Step 2:** `E2E_EXECUTABLE=/opt/pw-browsers/chromium npm run e2e -- --trace off` → tot PASS.
- [ ] **Step 3:** suite sencera del backend i `npm run check`; documentació; commit; push a `claude/intelligent-meitner-3gr55o`; PR; CI en verd; merge amb el SHA complet; comprovar a producció que `/api/search?q=habitatge` respon i que el menú té 4 entrades.
