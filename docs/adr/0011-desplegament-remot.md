# ADR 0011 — Desplegament remot (Railway + Vercel)

**Estat:** acceptat · **Data:** 2026-11-27 · **Complementa** els ADR 0009 i 0010 (guarda «local» i SSRF).

**Context.** DADA era una eina local d'una sola persona (`docs/beta-tancament.md`: «no és apta per a Internet»). Es vol el frontend a Vercel (`https://dada-opal.vercel.app`) i el
backend a Railway, mantenint el motor determinista, la no-retenció del cos de tercers, l'RGPD / AI Act i la regla de `guardian` (cap dependència nova).
L'auditoria prèvia va trobar: la guarda «`Host` local» donaria 403 a qualsevol amfitrió públic; si només s'hi afegia el domini, `/api/validator/url` (que fa peticions de xarxa) quedaria obert
a tothom; l'`Origin` el posa el navegador i no és autenticació; hi havia POST d'administració sense cap guarda; els ids dels informes són seqüencials; el verificador desava el text enganxat
i el registre d'IA en conservava les frases 365 dies; i el frontend feia `fetch("/api/…")` relatiu.

## Decisions

1. **Dos modes de desplegament** (`DADA_DEPLOYMENT=local|remote`). `local` és exactament el comportament anterior (cap token obligatori, `Host` local, docs obertes). `remote` **no arrenca** si falta
   `ADMIN_TOKEN` o `APP_SECRET` (≥ 24 car.), `ALLOWED_HOSTS` o `CORS_ORIGINS` amb orígens https (`core/config.py`): una configuració incompleta mai queda silenciosament oberta.
2. **Una sola guarda** (`core/guards.py`) en lloc de dues còpies. En remot l'`Origin` és obligatori i ha de ser de `CORS_ORIGINS`; el `Host` el valida `TrustedHostMiddleware` (+ `healthcheck.railway.app`).
   `/docs` i `/openapi.json` estan tancats en remot; CORS només concedeix `GET/POST/PATCH` i les capçaleres `Content-Type`, `Accept`, `Authorization`, `X-DADA-Client`.
3. **Administració amb token** (`Authorization: Bearer <ADMIN_TOKEN>`, comparació en temps constant, 8 intents fallits/min i IP abans de 429). Protegeix: `retention/run`, `press/ingest`, `press/process`,
   `trackrecord/detect`, `PATCH /contradictions/{id}` (la decisió humana de l'AI Act no pot ser anònima), `GET /compliance/ai-decisions`, `POST /segments` (captura) i l'historial del verificador. En local només
   s'exigeix si hi ha `ADMIN_TOKEN`. El frontend desa el token a `sessionStorage` i només l'envia a l'API.
4. **Fases de la descàrrega d'URL** (`VALIDATOR_URL_FETCH`):
   - **A · demo:** `DADA_MODE=demo` usa el `FixtureFetcher`; no hi ha cap petició de sortida, per tant cap SSRF. És l'estat inicial de la imatge.
   - **B · live sense URL (`off`, per defecte en remot):** RSS i APIs oficials reals; el validador només accepta text i transcripció enganxats. `POST /url` d'un article → 403 amb el motiu. Un vídeo no fa xarxa.
   - **C · live amb URL (`token`):** la descàrrega només la pot demanar l'administrador, amb: límit per IP (5/min) i global (×6), màxim 2 descàrregues simultànies, **connexió fixada a una IP validada**
     (`PinnedNetworkBackend`: es resol una vegada, es comprova que totes les adreces són públiques i el socket va a aquella IP; TLS/SNI i `Host` segueixen sent els del nom; anul·la el DNS rebinding i fa de
     filtre de sortida també per a les redireccions), temps total de 45 s i espera de cortesia màxima de 15 s (si cal esperar més, `massa_peticions` en lloc de bloquejar un fil).
     `VALIDATOR_URL_FETCH=on` amb `DADA_MODE=live` en remot **és un error de configuració**. Es manté `robots.txt`, UA honest, cap suplantació i cap salt de murs.
5. **Claus d'accés per informe i afirmació.** Els ids són seqüencials; en remot, `GET /validator/runs/{id}` i la seva exportació, i `GET /factcheck/claims/{id}`, exigeixen `?k=` = HMAC-SHA256(`APP_SECRET`, `tipus:id`)
   retallat a 24 hex. No es desa res a la BD (no cal migració). Sense clau → 404 (no revela si l'id existeix). L'administrador hi accedeix amb el token.
6. **No-retenció del cos també al verificador.** En remot, després de `verify_text` (el nucli `pipeline/` no es toca), el verificador buida `TextSegment.text`, esborra les frases que no són afirmacions verificades
   (opinions, > 300 car.) i substitueix l'entrada del registre d'IA per longitud + sha256, com el validador. El que veu la persona és la resposta de la petició; no es conserva el que no és verificable.
7. **Límits.** Ritme per IP (20/min; topall global ×6, perquè un `X-Forwarded-For` falsificat no doni peticions il·limitades), mida màxima de petició 2,5 MB (també sense `Content-Length`), `secure_delete=ON` i
   `wal_checkpoint(TRUNCATE)` després de la purga diària (el text esborrat no queda al fitxer ni al WAL). El servidor corre amb `--no-access-log` (els registres d'accés duen IP i claus).
8. **Imatge i execució.** `Dockerfile` a l'arrel (context = arrel, perquè el backend llegeix `config/` i `data/fixtures/`), `python:3.14-slim` fixada per digest, només rodes binàries de `requirements.lock.txt`
   (cap paquet nou; totes les dependències de runtime tenen roda `cp314` manylinux a PyPI), `uvicorn --workers 1` (APScheduler i SQLite dins del procés), SQLite al volum `/data`. L'entrypoint fa `chown` del volum
   (Railway el munta com a root) i baixa privilegis a l'usuari `dada`. No s'afegeix `railway.json` (Railway l'ha declarat obsolet); la configuració va documentada a `docs/desplegament-railway-vercel.md`.
9. **Frontend.** `VITE_API_URL` (variable de *build*) prefixa totes les rutes (`shared/api/base.ts`); buida = relatives (proxy de Vite). Es prefereix l'URL absolut al *rewrite* de Vercel: evita el *timeout*
   del proxy, no canvia el `Host` i fa que l'`Origin` tingui sentit. `frontend/vercel.json`: fallback SPA i capçaleres bàsiques.

## Conseqüències
- Cap dependència nova. Cap migració. Mode local intacte (480 tests previs en verd) + `tests/test_remote_deployment.py`.
- **No és un sistema multiusuari:** hi ha *un* administrador i visitants anònims amb accés per clau. Si algun dia cal comptes, aquest ADR es substitueix (no s'amplia).
- **Risc residu acceptat:** el rate limit és en memòria i per procés (un sol worker); darrere d'un proxy que no sobreescrigui `X-Forwarded-For` es pot rotar d'IP, però el topall global ho acota.
  Els visitants poden enviar text de tercers al servidor: cal el registre d'activitats i la DPIA abans d'obrir-ho al públic (vegeu `docs/rgpd/`).
- Pendent: CSP al frontend (cal provar-la en un navegador amb el domini real d'API), rotació/revocació del `ADMIN_TOKEN` sense redesplegar, i rate limit compartit si mai hi ha > 1 rèplica.
- No verificat en aquesta sessió (no hi ha Docker ni compte de Railway): la construcció de la imatge, l'`entrypoint` en un contenidor real i el *healthcheck* de Railway. Els proves cobreixen el codi i la configuració, no la plataforma.
