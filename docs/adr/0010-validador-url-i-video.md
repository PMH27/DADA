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
