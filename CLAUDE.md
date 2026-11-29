# DADA — Detector d'Afirmacions, Debats i Actualitat

Plataforma web **local** d'anàlisi mediàtica i verificació factual. Tres fases sobre un únic nucli compartit perquè no calgui refer l'arquitectura.

- **Fase 1 (MVP):** comparador de premsa per temàtiques i espectre + motor de verificació factual + hemeroteca (Track Record).
- **Fase 2:** validador de notícies (URL) i vídeos (transcripció + anàlisi).
- **Fase 3:** àudio en temps real per a debats TV + vista «Segona Pantalla».

Idioma del projecte: **català** (codi, noms de variables i commits en anglès; documentació, UI i comentaris de domini en català).

## Regles d'or (no es negocien)

1. **Pipeline unificat de `TextSegment`.** Tota entrada (titular RSS a F1, article d'URL o transcripció de YouTube a F2, fragment d'àudio a F3) es converteix en un `TextSegment` i passa pel mateix flux: detectar afirmacions verificables → extreure camps estructurats → relacionar amb font oficial → verificar → veredicte. Les fases noves només afegeixen *fonts de segments* i *vistes*; mai no es toca el nucli (`pipeline/`). *(Decisió de l'usuari, 2026-11-28: corregir errors del nucli sí que es pot, sempre amb test de regressió; el que no es fa és adaptar-lo a una fase concreta.)*
2. **Anti-al·lucinació.** La IA només *classifica* i *extreu camps estructurats* (mètrica, territori, període, valor, unitat). Les xifres oficials surten **sempre** dels connectors públics. El veredicte el calcula un **motor determinista de regles** (`verdict_engine`) amb toleràncies a `config/verdict_rules.yaml`. Mai no s'accepta una xifra generada per un LLM com a dada oficial.
3. **Veredictes:** `Verdader`, `Enganyós`, `Falta context`, `Dada imprecisa`, `No verificable`. Tot veredicte porta cita, URL oficial, valor oficial i data de consulta.
4. **Contradiccions (Hemeroteca):** sempre «possible contradicció — pendent de revisió humana». Mai s'afirmen automàticament.
5. **Drets d'autor:** de les notícies només es desa **titular, entradeta, URL, data i mitjà**. Mai el cos sencer. No es salten murs de pagament. Sempre enllaç a l'original.
6. **Instal·lació de tercers (regla de l'usuari):** abans d'instal·lar qualsevol skill, plugin, servidor MCP, hook o paquet pip/npm, s'usa la skill `guardian` i **no s'instal·la res sense confirmació explícita**. Es fixen versions exactes.

## Modes (`DADA_MODE`)

- `demo` (per defecte): fixtures locals (RSS, respostes d'APIs oficials, declaracions, votacions). Totes les pantalles funcionen fora de línia i sense claus.
- `live`: connexions reals. Cada connector té adaptador `live` i `fixture`.

## Capa d'IA (`AI_PROVIDER`)

Interfície `AIProvider` (`classify_claims`, `score_framing`, `extract_slots`, `stance`):

| Proveïdor | Notes |
|---|---|
| `rules` (defecte) | Regles + lèxics ca/es, sense dependències |
| `ollama` | Models locals quantitzats de 2B–4B (Salamandra-2B, Qwen3.5-4B), pensat per a GPU de 4 GB VRAM |
| `openai_compatible` | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` (Groq, Together AI, Scaleway…) |
| `anthropic` | API de Claude |

Cada sortida d'IA es registra a `ai_decision_log` (proveïdor, model, versió del prompt, entrada, sortida, data) i s'exporta a CSV/JSON. La UI mostra l'etiqueta «assistit per IA» a tot el que n'hagi passat.

## Stack

- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2 / SQLModel, Alembic, SQLite (WAL + FTS5; PostgreSQL opcional via `DATABASE_URL`), APScheduler + bus d'esdeveniments intern, httpx + feedparser, scikit-learn (TF-IDF). Tests: pytest, pytest-asyncio, respx.
- **Frontend:** React + Vite + TypeScript + Tailwind CSS + TanStack Query + React Router + Recharts; client tipat amb `openapi-typescript`. Tests: Vitest + Playwright (e2e en mode demo).

## Estructura

```
backend/src/dada/
  core/        config, db, logging, event_bus, scheduler, http_client, cache, text, synonyms (sinònims/lematització ca-es)
  domain/      Outlet, Article, Cluster, Actor, Statement, TextSegment, Claim, Evidence, Verdict, AIDecisionLog
  ai/          base.py, schemas.py, rules/ (lexicons + RulesProvider), llm.py (Ollama/OpenAICompatible/Anthropic),
               audit.py (ai_decision_log), factory.py (AI_PROVIDER), prompts/ (versionats)
  pipeline/    segmenter, checkworthiness, slot_extractor, matcher, verdict_engine   <- NUCLI COMPARTIT
  connectors/official/   base (cau), ine, idescat, eurostat, bde, norms (boe+dogc), registry (gateway demo/live)
  modules/     press/ (catalog, ingestion, discovery+robots (Público), capture (bookmarklet), clustering, analysis=blindspot+framing,
               focus+explain («Com s'explica»), api), factcheck/, trackrecord/,
               validator/ (F2: safe_fetch, url_extractor, transcript, youtube, summary, attribution, crossref, service, export, api), live/ (F3)
  compliance/  api (export ai_decision_log), overview (transparència), retention
  api/         routers i esquemes públics
frontend/src/  app/, shared/, features/{press,factcheck,trackrecord,validator,live,transparency}
config/        outlets/*.yaml, spectrum_axes.yaml, synonyms.yaml, focus.yaml, clustering.yaml, blindspot.yaml, framing.yaml, indicators.yaml, verdict_rules.yaml
frontend/e2e/  Playwright (mode demo, ports 8100/5180, BD data/e2e.db, navegador del sistema)
docs/          architecture.md, adr/, ai-act/, rgpd/, methodology-spectrum.md
data/          fixtures/ (versionat) · dada.db, cache/ (gitignored)
docs/          architecture.md, adr/, methodology-spectrum.md, ai-act/, rgpd/
scripts/       dev.ps1, seed.py, check_feeds.py
```

## Lògica clau de la Fase 1

- **Mitjans:** un YAML per mitjà amb eixos `esquerra_dreta` (-3..+3), `nacional` (centralisme↔sobiranisme), propietat i fiabilitat; cada valor amb `justificacio` i `fonts[]`, més `revisat_el` i `revisor`. Historial a `outlet_classification_history`.
- **Clustering:** TF-IDF (paraules + n-grames de caràcters, stopwords ca/es), assignació incremental amb finestra de 72 h.
- **Blindspot Radar:** cobertura per franja normalitzada pel nombre de mitjans; alerta si una banda ≥ 70 % i l'altra ≤ 15 % (configurable a `blindspot.yaml`).
- **Framing:** clickbait, adjectius valoratius, lèxic emocional i actors citats; puntuació 0–100 **amb desglossament visible**.
- **Veredictes (per defecte):** ≤ 2 % diferència = Verdader; 2–10 % = Dada imprecisa; > 10 % o tendència contrària = Enganyós; falta període/base o dada selectiva = Falta context; sense sèrie/font = No verificable.

## Compliment normatiu (resum; detall a la skill `dada-compliance`)

- **RGPD:** només dades públiques de persones amb rellevància pública, minimització (mai el cos de les notícies), retenció amb purga, tot en local.
- **AI Act (risc limitat, art. 50):** etiqueta «assistit per IA», `ai_decision_log` exportable, supervisió humana. Mitjans: classificació
  automàtica publicada si ≥ 2 fonts coincideixen, canvis retinguts fins a confirmació humana (ADR 0016); el YAML humà és referència i reserva.

## Skills del projecte (`.claude/skills/`)

- `dada-official-connectors`: patró per afegir/modificar connectors oficials i indicadors (endpoint verificat, cau, fixtures, tests).
- `dada-compliance`: RGPD (minimització, retenció, drets) i AI Act (etiquetes d'IA, `ai_decision_log`, supervisió humana, classificació de mitjans). Orientació tècnica, no assessorament jurídic.
- Hook `PostToolUse` (`.claude/settings.json` → `scripts/hooks/post_edit_check.py`): `ruff check` en editar `.py` i `tsc --noEmit` en editar `.ts/.tsx`; només parla si hi ha errors.

## Pla d'execució de la Fase 1 (3 blocs, cadascun verificat i amb commit)

- **Bloc 1 (passos 0–5):** git, CLAUDE.md, esquelet backend i frontend (`scripts/dev.ps1`), models de domini + seed (20 mitjans, 60 titulars, 5 actors, dades oficials simulades), catàleg YAML de mitjans, ingesta RSS (demo i live).
- **Bloc 2 (passos 6–9):** capa d'IA completa, clustering, Blindspot Radar, Termòmetre de framing.
- **Bloc 3 (passos 10–15):** pipeline d'afirmacions, connectors oficials, Hemeroteca, Compliment/Transparència, tests E2E Playwright.

Cada bloc acaba amb tests en verd i un commit.

## Convencions

- Entorn: Windows + PowerShell. Scripts a `scripts/*.ps1`.
- Backend en un `venv` a `backend/.venv` (gitignored). Dependències fixades a `backend/requirements*.txt` (+ `requirements.lock.txt` amb les transitives); `frontend/package.json` amb versions exactes. Ports de desenvolupament: API 8100, web 5180 (5173/8000 poden estar ocupats per altres projectes).
- No es fan commits amb secrets; `.env` mai al repo (només `.env.example`).
- Abans d'implementar cada connector oficial es verifica l'endpoint actual a la documentació.

## Decisions i límits del Bloc 2 (per no oblidar-los)

- **Framing determinista:** tots els proveïdors (també els LLM) deleguen `score_framing` al RulesProvider: és una mesura
  comparable i reproduïble entre mitjans, no una opinió d'un model. Les puntuacions són aproximades (llistes de paraules).
- **Anti-al·lucinació als LLM (`ai/llm.py`):** les afirmacions han de ser frases literals del text i els valors numèrics
  han d'aparèixer al text; si no, es descarten. Si el servei falla, sortida del RulesProvider amb `engine=rules_fallback`.
- **`ai_assisted`** (etiqueta de la UI) només és true quan hi ha intervingut un LLM en aquella sortida concreta.
- **Clustering:** assignació incremental per similitud amb el membre més proper o el centroide, llindar 0.08 i com a mínim
  2 arrels comunes (`config/clustering.yaml`). Calibrat sobre les fixtures de demo (que tenen resums coherents per esdeveniment);
  amb feeds reals cal re-calibrar-lo i, més endavant, valorar embeddings multilingües opcionals.
- **Blindspot:** la cobertura es normalitza pels mitjans AMB dades a la finestra; un feed caigut no compta com a «ignorant».
  Absència al RSS no implica absència de cobertura (ho diu la UI).
- **Demo:** `rebase_demo_dates` reajusta les dates sintètiques a cada arrencada perquè la finestra de 72 h no les deixi enrere.
- Encara no hi ha FTS5 (cerca amb `ILIKE`) ni etiquetatge de clústers amb LLM.
- **Sinònims (ADR 0008):** `config/synonyms.yaml` (grups ca/es, regles de sufix, temes específics). Els temes NO compten per a `min_shared_terms`; no afegir-ne d'amplis (eleccions, preus). Llindar real recalibrat: es manté 0,08.

## Decisions i límits del Bloc 3 (Fase 1 tancada)

- **Nucli corregit (2026-11-28, amb declaracions reals):** període mensual («octubre de 2026» → `2026-10`); les dates de referència («des de febrer de 2023», «respecte al 2025») no són el període; mètriques sense sèrie (renda, habitatge, immigració, pensions) es detecten perquè no ocupi el seu lloc una altra mètrica posterior de la frase → «No verificable».
- **Verificador:** `pipeline/service.py::verify_text`. Normes (BOE/DOGC) i sèries numèriques tenen jutges separats a `verdict_engine`. Una xifra certa sense
  període, o amb territori ambigu, és «Falta context». La mètrica d'una frase és la que apareix PRIMER (el «PIB» de «% del PIB» és el denominador).
- **Connectors:** endpoints verificats amb peticions reals el 2026-11-26 (`docs/adr/0006`). Idescat indicadors (503) i votacions del Congrés (només imatges) NO
  s'han pogut usar: l'importador de vots té fixtures + adaptador JSON genèric. **2026-11-28:** sèries de l'INE congelades substituïdes (`EPA423474`, `IPC290750`);
  l'atur de Catalunya ve de l'INE (`EPA452504`) i ja és `live`; el gateway refusa sèries congelades (`check_fresh`) → «No verificable».
  Indicadors nous (2026-11-28): PIB (`CNTR6654`), preu d'habitatge Espanya/Catalunya (`IPV1376`/`IPV1379`), IPC de Catalunya (`IPC294107`).
- **Hemeroteca:** FTS5 per cerca i per trobar candidats; detecció heurística (falsos positius esperats) → sempre `pendent_revisio`; revisió humana per API/UI.
- **Retenció:** tasca diària a les 03:30 UTC; una migració que reconstrueixi `statement` ha de recrear els triggers FTS5.
- **E2E:** `npm run e2e` (a `frontend/`) neteja `data/e2e.db`, arrenca backend+frontend i recorre totes les pantalles; falla si hi ha errors JS/consola o HTTP >= 400.
- **Pendent (Fase 3):** àudio en temps real, segona pantalla. (El validador d'URL/vídeo, de la Fase 2, és als blocs 4a i 4b; vegeu més avall.)
- **Mitjans (2026-11-26):** els 20 estan `revisat` per Pol; la propietat només és `verificat` en 8 (la resta, sense contrastar) i les fonts són majoritàriament la Viquipèdia: substituir-les per fonts primàries (qui som, OJD/EFCSN). El Confidencial: la font el diu «conservador» i el valor és 0.
- **Captura i descobriment (ADR 0009):** Público s'ingereix per portada respectuosa (`tipus: portada_html`: robots.txt amb comodins, Crawl-delay ≥ 5 s, UA honest); El Periódico (WAF 406) només per captura des del navegador (`/captura`, `POST /api/segments`: capçalera `X-DADA-Client`, `Host` local, només dominis del catàleg, sense camp per al cos). Mai se suplanta un navegador; davant 403/406/429/503 la passada s'atura i el mitjà queda en pausa 1 h (pressupost de 30 peticions, delay persistit). L'E2E de captura és a `z-captura.spec.ts` (s'executa l'últim perquè afegeix un titular).
- **«Com s'explica» (docs/ai-act/com-s-explica.md):** dues capes SEPARADES a la taula del tema: classificació humana del mitjà (YAML) i anàlisi del text per regles (framing, veus, enfocament de `config/focus.yaml`). Etiquetes aproximades; mai es deriva un «biaix del mitjà» del text.
- **E2E «fitxa d'actor» (resolt 2026-11-26):** el `getByText("pendent de revisió humana")` per subcadena trobava 2 elements en estat pendent (l'etiqueta d'estat i l'avís de l'API «…pendent de revisió humana. No és una conclusió.») → violació de strict mode; només passava per carrera si la UI encara no s'havia refrescat. Ara s'usa el text exacte de l'etiqueta i s'espera que desaparegui «Tornar a pendent». No era de sinònims ni de mitjans.

## Decisions i límits dels Blocs 4a/4b (Fase 2: validador d'URL i vídeo)

- **Disseny:** ADR 0010. El validador és una *font de segments* + una vista; `pipeline/` no es toca. `service.py` crida `verify_text` per tros i després **buida el cos**
  (`TextSegment.text`, frases no verificables, entrada de `classify_claims` del registre d'IA → longitud + sha256). Només es desa el que és verificable.
- **API (`/api/validator/*`, bloc 4b):** `POST /url` (notícia o YouTube), `POST /text` (text enganxat), `POST /transcript` (enganxada/pujada), `GET /examples` (demo),
  `GET /runs/{id}` i `GET /runs/{id}/export?format=json|csv|md`. Els POST exigeixen `Host` local + `X-DADA-Client: validator` + `Origin` vàlid (com la captura, ADR 0009);
  esquemes amb `extra="forbid"`; les URL que arriben com a camp (`/text`) han de ser http(s). Un accés bloquejat/no permès/sense transcripció retorna **200 amb un informe buit tipat** (`access`, `access_note`) i no desa res.
- **Transcripció:** només a la resposta de creació (una línia **per cue**, amb el seu enllaç `watch?v=ID&t=Ns`); `GET /runs/{id}` ja no la té. `source_url` és `null` per als vídeos (hi ha `video_id`).
- **Exportació:** afirmació literal, orador, segon, veredicte, xifra oficial, URL de la font i data de consulta + resum extractiu; **mai el cos ni la transcripció**. El CSV neutralitza fórmules (`=`, `+`, `-`, `@`).
- **UI `/validador`:** pestanyes URL · Vídeo · Text (rol `tablist`, fletxes); l'informe es reobre amb `?run=ID`. Els segons són enllaços a YouTube en **pestanya nova** (`noreferrer noopener`), mai un embed ni scripts de tercers.
  Etiquetes: «resum extractiu per regles (TextRank) — sense IA» al resum; «assistit per IA» només si hi ha intervingut un LLM (`engine == "llm"`; `rules_fallback` no compta), també a les candidates de l'Hemeroteca, que compten per a `ai_assisted` de l'informe;
  la Hemeroteca mostra «possible contradicció — pendent de revisió humana» i no crea cap `Contradiction`.
- **No hi ha client OpenAPI generat:** `frontend/src/shared/api/client.ts` té els tipus escrits a mà (el script `gen:api` no s'usa); els tipus del validador hi són (`ValidationReport`…). Un test de backend vigila que les rutes i l'esquema `ValidationReportOut` són a `/openapi.json`.
- **Pendent:** transcripció automàtica de YouTube (cal `guardian` + ADR; `youtube-transcript-api` va quedar en GROC) i transcripció local amb `faster-whisper`; extractor millor (`trafilatura`) només amb `guardian`; `TrustedHostMiddleware` global (els GET no passen per la guarda local, com la resta de l'API).

## Tancament de la beta (2026-11-27)

- Detall, verificació i desplegament: `docs/beta-tancament.md`. Beta = ús **local d'una sola persona**; per exposar-ho a Internet cal autenticació, substituir la guarda `Host` local/`X-DADA-Client`, SSRF des del núvol
  (IP fixada + filtre de sortida), rate limiting, backend persistent (no serverless) i rewrites/`CORS_ORIGINS` al frontend.
- **Registre d'IA del validador:** cap frase de tercers (entrada → longitud + sha256 a totes les tasques). **Afirmacions desades:** ≤ 300 caràcters i ≤ 100 per informe (`MAX_CLAIM_CHARS`, `MAX_KEPT_CLAIMS`).
- **Proveïdors:** `openai_compatible`, `anthropic` i `ollama` amb `LLM_BASE_URL` no loopback són remots: el validador usa `rules` tret de `VALIDATOR_ALLOW_REMOTE_LLM=true`. `ai_assisted` de l'informe és cert si un LLM ha classificat qualsevol frase o triat una candidata de l'Hemeroteca.

## Desplegament remot — Railway + Vercel (2026-11-27, ADR 0011)

- Guia pas a pas: `docs/desplegament-railway-vercel.md`. **`DADA_DEPLOYMENT=local|remote`**: `local` = comportament de sempre; `remote` **no arrenca** sense `ADMIN_TOKEN`, `APP_SECRET` (≥ 24 car.), `ALLOWED_HOSTS` i `CORS_ORIGINS` https.
- **Guardes:** `core/guards.py` (`require_client`, `require_admin`) substitueix les dues còpies antigues. L'`Origin` NO és autenticació: tot el que escriu/purga/revisa/exporta el registre d'IA/captura exigeix `Authorization: Bearer <ADMIN_TOKEN>`
  (en local només si hi ha token). `core/access.py`: claus `?k=` (HMAC amb `APP_SECRET`) per a informes del validador i detall d'afirmacions del verificador en remot; l'admin no les necessita. `core/ratelimit.py`, `core/bodylimit.py`.
- **Fases:** A `DADA_MODE=demo` (fixtures, cap petició de sortida) → B `live` amb `VALIDATOR_URL_FETCH=off` (per defecte en remot; text/transcripció enganxats) → C `token` (URL només per a l'admin). `on` + live en remot és un error de configuració.
- **SSRF en remot:** `PinnedNetworkBackend`/`PinnedTransport` a `safe_fetch.py` (resol una vegada, valida i connecta a la IP; filtra també redireccions), temps total 45 s, espera de cortesia ≤ 15 s (`massa_peticions`), 2 descàrregues simultànies.
- **No-retenció al verificador remot:** després de `verify_text` es buida el segment, s'esborren opinions i frases > 300 car. i el registre d'IA queda en longitud + sha256 (`factcheck/api.py::_scrub_remote`). `pipeline/` no s'ha tocat.
- **Frontend:** `VITE_API_URL` (build) via `shared/api/base.ts` (`apiUrl`, `withKey`, token a `sessionStorage`); `app/AdminKey.tsx`; `frontend/vercel.json`. Un sol worker i una sola rèplica (APScheduler + SQLite al volum `/data`). No hi ha `railway.json` (obsolet).
- **Verificat (2026-11-28):** build del `Dockerfile` i arrencada amb Docker en local (volum `/data`, usuari no privilegiat, `Host` aliè → 400, `/docs` → 404) i a Railway
  (healthcheck `/api/health` amb `healthcheck.railway.app` → SUCCESS). La imatge no porta pytest/ruff/respx (filtrats del lock al `Dockerfile`). Logs INFO a stdout, WARNING+ a stderr.
- **Desplegament actual:** Railway, projecte `DADA` (abans `pleasant-perfection`), servei `dada-api` (branca `main`; *watch patterns*: només reconstrueix si canvia el backend, `config/`, fixtures o el `Dockerfile`; volum `dada-data` a `/data`, `PORT=8000`),
  domini `dada-api-production-d32d48d7.up.railway.app`. El pla gratuït de Railway no deixa crear més projectes; `supportive-renewal` és buit i s'ha d'esborrar des del panell.
  Vercel: projecte `dada-web` (arrel `frontend`, producció des de `main`, només construeix si canvia `frontend/`, `VITE_API_URL` → Railway), domini `https://dada-web-eta.vercel.app` (= `CORS_ORIGINS`).
  Els projectes antics de Vercel (`dada`/dada-opal i `dadacat`) ja s'han esborrat. Prova de punta a punta (2026-11-28): preflight CORS,
  POST del validador, `Origin` aliè → 403, admin sense token → 401, informe sense `k` → 404, `/docs` → 404.
- **Clustering (2026-11-28):** una sola multiplicació dispersa per article nou; la similitud amb el centroide surt dels productes amb els membres i de la norma incremental
  (mateixa partició que abans; 1.500 articles: 56–85 s → 4–11 s).
- **CI (`.github/workflows/ci.yml`, 2026-11-28):** backend (ruff + pytest), frontend (`npm run check`), E2E en demo amb el Chrome del runner (`E2E_CHANNEL=chrome`)
  i build + arrencada de la imatge Docker. Accions oficials fixades per SHA. Per bloquejar desplegaments trencats cal activar la protecció de `main` a GitHub (CI obligatòria).
- **CSP (`frontend/vercel.json`):** `script-src`/`style-src 'self'` (sense `unsafe-inline`), `connect-src 'self'` + el domini de Railway, `frame-ancestors 'none'`. **Si canvia el domini
  de l'API, s'ha de canviar també aquí** (a més de `VITE_API_URL`); `src/app/vercelConfig.test.ts` la vigila. Provada amb el build de producció a totes les pantalles: cap violació.
- **Parlants (2026-11-28, ADR 0013):** el validador llegeix parlants de WebVTT `<v Nom>`, `SPEAKER_00:`/`Nom Cognom:` a l'inici de línia i
  JSON de WhisperX; els trossos no barregen parlants; `POST /api/validator/transcript` accepta `speakers` (etiqueta → slug o `null`) i
  `POST /api/validator/transcript/speakers` previsualitza sense desar. Atribució: `assignat` > `etiqueta` (nom = un sol actor) > sense assignar;
  `speaker_slug` global només per a línies sense parlant. `ValidationClaimRef.speaker_label` (migració 0006). UI: quadre «Parlants» a Vídeo.
- **Transcripció local (opció A):** `scripts/transcriu.py` (yt-dlp → faster-whisper/AINA → pyannote community-1) → `.dada.vtt`/`.json`.
  Dependències fixades a `scripts/requirements-transcriu*.txt` **sense instal·lar** (regla 6); guia `docs/transcripcio-local.md`.
  Execució real amb models no provada aquí.
  **GPU (2026-11-29):** `scripts/requirements-gpu.txt` (torch/torchaudio `2.11.0+cu128` amb sha256, `--no-deps`; porten `cublas64_12`/`cudnn64_9` a
  `torch\lib`, que `enable_gpu_libraries()` fa visibles a CTranslate2). El treballador sobreviu a talls de xarxa, envia sense parlants si
  pyannote falla, i `treballador.ps1` buida el teclat abans de cada pregunta (l'Enter de més d'enganxar saltava el token de HF), confirma
  si es deixa buit i pot recordar els tokens (variables d'usuari, `-Oblida`). La web recorda la feina en curs (`localStorage`).
  Prova de punta a punta: `tests/test_video_verifier_e2e.py`.
  **YouTube «not a bot» (2026-11-29):** `-Cookies firefox|chrome|edge…` / `-FitxerCookies` (→ `--cookies-navegador`/`--cookies`,
  `cookiesfrombrowser`/`cookiefile` de yt-dlp); errors de baixada explicats en català sense codis ANSI (`DownloadProblem`).
- **Indicadors (2a tanda, 2026-11-28):** renda per persona/llar (`ECV3943`/`ECV3907`, `ECV4275`/`ECV4257`, €), lloguer IPC (`IPC291806`/`IPC296459`),
  població estrangera (`ECP701`/`ECP183197`), nascuts a l'estranger (`ECP239561`), ocupats EPA (`EPA387796`, `scale: 1000`). El motor accepta
  xifres en euros només contra sèries en euros. `renda_real`/poder adquisitiu → «No verificable». Sense sèrie: pensions, afiliació, salaris, dèficit.
- **Proposta automàtica de mitjans (ADR 0014):** `modules/press/proposals.py` + `config/classification_signals.yaml` (Wikidata P1387/P1142/P127
  amb QID verificats al camp `wikidata` del YAML + lèxic marcat als titulars). Només lectura (`/api/outlet-proposals`, exportació md/csv),
  mai escriu el YAML ni l'estat, etiqueta «proposta automàtica — pendent de revisió humana». E2E local: `E2E_EXECUTABLE=/camí/chromium`.
- **Transcripció automàtica des de la web (ADR 0015):** fitxer → `POST /api/transcription/jobs/file` (cos binari, sense multipart)
  → Speechmatics EU1 (`SPEECHMATICS_API_KEY`), WebVTT amb `<v Parlant N>`, feina esborrada a Speechmatics; enllaç → cua per a l'ordinador
  (`scripts/transcriu.py --treballador`, `WORKER_TOKEN` ≠ admin, termini 30 min, 3 intents). En remot, admin per crear/consultar.
  Àudio mai desat; text 24 h. Taula `transcriptionjob` (migració 0007). UI: «Transcripció automàtica» a Vídeo (origen `transcribed`).
- **Classificació automàtica de mitjans (ADR 0016):** `modules/press/auto_classification.py` + `audience.py` (`config/audience_ceo.yaml`,
  microdades del BOP del CEO, instantània real a `data/fixtures/audience/ceo_bop.json`). Setmanal (dll 04:15 UTC); `effective_value` per a la
  cobertura/Blindspot. `/api/outlet-classification`, admin `recompute` i `accept`. Taules `outletautoclassification`, `outletframingscore`.
- **IA local (ADR 0017):** `ai/local_jobs.py` (cua `aijob`, `/api/ai/worker/*`), `ai/context.py` (prompt `context-v1`, cita literal,
  només rebaixa), `ai/framing_local.py`. Treballador: `scripts/transcriu.py` crida Ollama (`DADA_OLLAMA_MODEL`, per defecte
  `qwen3:4b-instruct`). Kit d'entrenament `scripts/ia_context/` + pantalla `/ia-local` (revisió al navegador). Guia: `docs/ia-local.md`.
  Migració 0008 (també `ValidationClaimRef.context_ai`).
- **Cercador i web reduïda (2026-11-29, ADR 0018):** menú públic = Titulars · Temes · Mitjans · Cercador (la resta, fora del menú però
  per URL; Transparència al peu). `modules/search/` + `ai/angle.py` (prompt `angle-v1`, codis neutres, cita literal): `ArticleAngle` per
  titular (regles de `config/angles.yaml` a l'instant; IA en segon pla cada 10 min amb Groq `ANGLE_AI_*` o la cua del treballador),
  pressupost al `ai_decision_log`; `GET /api/search` (FTS5 `article_fts` + sinònims + ampliació per IA amb cau de 7 dies), posició amb
  ≥ 3 titulars analitzats, classificació general a part. Migració 0009. Demo: `data/fixtures/angles/demo.json` (el mapa no surt: cap tema
  arriba a 3 titulars per mitjà). L'arxiu públic (aprovat i aparcat) passa a ADR 0019 i migració 0010.
- **Pendent:** rotació del token sense redesplegar. RGPD en remot: registre d'activitats i DPIA per la persona responsable. Seguiment del pla: full «DADA · Pla de treball i seguiment» (artifact Sheets).
