# ADR 0010 — Validador de notícies (URL) i vídeos (transcripció)

**Estat:** acceptat · **Data:** 2026-11-26

**Context.** La Fase 2 afegeix dues *fonts de segments* (article per URL, transcripció de vídeo) i una vista, sobre el pipeline compartit (`pipeline/` no es toca).
Les dues fonts són contingut de tercers amb dret d'autor, entrada **no fiable** (una URL arbitrària i un text arbitrari) i, en el cas de YouTube, sense via oficial
per baixar els subtítols d'un vídeo aliè (segons la documentació, `captions.download` de l'API de dades exigeix OAuth del propietari; no s'ha pogut verificar en aquesta sessió).

## Decisions

1. **Descàrrega segura** (`modules/validator/safe_fetch.py`). La URL es valida abans i a cada redirecció: només http/https als ports 80/443, sense usuari/clau, sense
   dominis locals i **totes** les adreces a què resol han de ser públiques (`ipaddress.is_global`, també IPv4 mapejada a IPv6; cobreix loopback, xarxes privades,
   link-local i metadades de núvol). Redireccions només al mateix host i si `robots.txt` permet la ruta final. UA honest (ASCII, validat a la configuració), cap cookie,
   cap proxy d'entorn, mida màxima de 2 MB, només HTML. `robots.txt` amb el parser de `press/robots.py` (un error ≠ 404 vol dir «tot prohibit») i espera
   `max(Crawl-delay, 3 s)` entre peticions al host, persistida al cau. Mai no es reintenta davant 401/403/406/429/503: es retorna un resultat tipat (`AccessOutcome`) amb un
   missatge clar i es proposa enganxar el text. **Risc residu:** entre la resolució DNS i la connexió el DNS podria canviar (DNS rebinding); s'accepta perquè DADA és una eina local d'un sol usuari.
2. **Extractor sense dependències** (`url_extractor.py`): `HTMLParser` de l'stdlib + els ajudants de `press/discovery.py` (JSON-LD, Open Graph). Paywall detectat per
   `isAccessibleForFree=false`, `article:content_tier` o text insuficient: s'analitza només el que és públic (titular, entradeta, paràgrafs visibles) i s'avisa. Si cal més
   qualitat, s'avaluarà `trafilatura` (cadena `lxml`, `courlan`, `htmldate`…) **només amb `guardian`** i sobre fixtures.
3. **Transcripcions** (`transcript.py`, `youtube.py`). Parsers propis de VTT/SRT i del format copiat de YouTube («0:12 text»). Per defecte
   `YOUTUBE_TRANSCRIPT_BACKEND=none`: DADA **no** baixa res de YouTube; la persona enganxa o puja la transcripció i, en mode demo, un adaptador `mock` serveix fixtures.
   `youtube-transcript-api 1.2.5` es va auditar amb `guardian` (🟡 GROC): codi net, però usa l'API InnerTube no documentada identificant-se com a client `ANDROID` i crea
   la cookie de consentiment de YouTube en nom de l'usuari; xoca amb l'ADR 0009 i no s'instal·la. La configuració només accepta `none` (un valor no revisat falla a l'arrencada).
   Transcripció local (`faster-whisper`): pas opcional posterior, només sobre fitxers que pugi la persona, amb auditoria `guardian` pròpia (cap roda `cp314` confirmada per a `av`; el paquet no declara Python ≥ 3.12).
4. **No es desa el cos** (regla d'or 5; RGPD, minimització). `service.py` crida `verify_text` per tros i, **després de cada crida i també si falla**, buida `TextSegment.text`, esborra
   les frases no verificables de `Claim` (opinions, context) i substitueix l'entrada de `classify_claims` del `ai_decision_log` per longitud + sha256 (si falla, també les altres tasques). Es
   desen només: les afirmacions verificables (una frase literal cadascuna, amb el seu veredicte, font oficial i segon del vídeo), les metadades públiques, el resum extractiu de
   ≤ 3 frases de ≤ 300 caràcters i els recomptes. Tot s'esborra amb la retenció de segments (30 dies, `ValidationRun` inclòs). La transcripció només viu a la resposta de creació.
   Risc residu: si el procés mor enmig d'una petició, el cos d'un tros pot quedar a la BD fins a la purga diària (segments 30 d; registre d'IA 365 d).
5. **IA.** Resum **extractiu** TextRank (TF-IDF + PageRank; frases literals, determinista, sense IA generativa). Amb un proveïdor LLM **remot** (`openai_compatible`, `anthropic`) el cos
   de tercers no surt de la màquina: s'usa `rules` tret que `VALIDATOR_ALLOW_REMOTE_LLM=true` (Ollama local sí que es pot usar). Etiqueta «assistit per IA» només si un LLM hi ha intervingut.
6. **Hemeroteca.** L'orador és el que indica la persona o el que es detecta al text (nom complet + verb de citació, heurística; si hi ha dos actors, cap). El creuament proposa **candidates**
   «possible contradicció — pendent de revisió humana» (`stance` per regles, mateix llindar que l'Hemeroteca). **No** es crea cap `Contradiction`: les candidates viuen i moren amb l'informe;
   només una persona pot afegir l'afirmació com a declaració a l'Hemeroteca.
7. **Tests.** Cap xarxa real: `respx` + resolutor DNS fals; casos SSRF (127.0.0.1, `::ffff:127.0.0.1`, `169.254.169.254`, `2130706433`, redireccions a hosts privats), robots, bloquejos sense reintent,
   i proves que comproven que el cos no queda a cap taula (ni després d'un error).

## Conseqüències
- Cap dependència nova (`scikit-learn`, `numpy` i `httpx` ja estaven fixats). Migració Alembic 0004 (`validationrun`, `validationclaimref`).
- El mode `live` només pot analitzar URLs si el mitjà ho permet; en cas contrari es cau a «enganxa el text» (igual que a l'ADR 0009).
- Els segons de cada afirmació de vídeo són els de la primera cue de la frase dins el tros (`TimedSegment.start_at`).

## Addenda — Bloc 4b: API i pantalla (2026-11-27)

8. **API.** `modules/validator/api.py` exposa `POST /api/validator/url` (detecta si és YouTube amb `parse_video_id`), `POST /text`, `POST /transcript`, `GET /examples` (només en demo),
   `GET /runs/{id}` i `GET /runs/{id}/export?format=json|csv|md`. Els POST són els únics que fan xarxa o escriuen: exigeixen `Host` local, `X-DADA-Client: validator` (valor propi, la clau de la
   captura no val) i, si hi ha `Origin`, que sigui de `CORS_ORIGINS`. Esquemes `extra="forbid"` i mides màximes; les URL com a camp (`/text`, `/transcript`) han de ser http(s) sense credencials;
   `ValidatorError` → 422 amb un missatge per a la persona; un id inexistent o purgat → 404.
   Un accés no permès o bloquejat **no és un error HTTP**: és un informe buit amb `access`/`access_note` (res no es desa), perquè la UI pugui explicar-ho i proposar enganxar el text.
9. **Transcripció per cue.** L'informe de creació porta una línia per cue original (`TimedSegment.cue_lines`), no per tros agrupat, perquè cada marca de temps porti al segon exacte. La transcripció
   segueix sense desar-se (`GET /runs/{id}` no la retorna).
10. **Exportació.** JSON (l'informe sense `transcript` + `export_notice`), CSV (BOM per a Excel; una fila per afirmació; cel·les que comencen per `= + - @` es prefixen amb `'`) i Markdown (text de tercers escapat).
    Només hi ha el que ja és a la BD: mai el cos. Una afirmació és una única frase literal i el resum, ≤ 3 frases de ≤ 300 caràcters (cita acotada).
11. **UI.** `/validador` té pestanyes URL · Vídeo · Text. Els enllaços de temps van a `https://www.youtube.com/watch?v=ID&t=Ns` amb `target="_blank" rel="noreferrer noopener"`; **no hi ha embed** ni
    cap script de YouTube (es podria oferir com a opció explícita més endavant, amb el seu propi avís de privadesa). El fitxer .vtt/.srt es llegeix al navegador i només se'n envia el text.
    L'informe es reobre amb `?run=ID`. Només es renderitzen com a enllaç les URL http(s). L'etiqueta «assistit per IA» surt només si hi ha intervingut un LLM (també a les candidates de l'Hemeroteca); el resum porta «resum extractiu per regles (TextRank) — sense IA».
12. **Client tipat.** El repositori no genera `schema.d.ts` (el script `gen:api` no s'usa): els tipus són a `client.ts`. La coherència amb l'API la vigila un test (`/openapi.json`) i l'E2E.

## Addenda — tancament de la beta (2026-11-27)

13. **Registre d'IA.** Després de cada tros, **totes** les tasques del validador (`classify_claims`, `extract_slots`, `stance`) substitueixen l'entrada per longitud + sha256; la sortida estructurada
    (camps, relació) es conserva per a la traçabilitat, i la de `classify_claims` es resumeix en recomptes. Cap frase de tercers sobreviu 365 d al registre quan l'informe s'esborra als 30 d.
14. **Límits de les afirmacions.** Una afirmació > 300 caràcters (sovint una transcripció sense puntuació) es descarta (`counts.discarded`) i no se'n conserven més de 100 per informe.
15. **LLM remot.** `ollama` només és local si `LLM_BASE_URL` apunta a loopback; altrament es tracta com els proveïdors de tercers. `ai_assisted` de l'informe inclou les frases descartades classificades per un LLM.
16. **Fetcher.** `Accept-Encoding: identity` (sense bombes de descompressió). SQLAlchemy amb `hide_parameters=True`.
17. **Pendent per a un desplegament públic** (vegeu `docs/beta-tancament.md`): IP fixada contra DNS rebinding, deadline global i cua per a l'espera de cortesia, autenticació, rate limiting.
