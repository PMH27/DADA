# Tancament de la beta (Fases 1 i 2) — 2026-11-27

Estat: **beta tancada per a ús local d'una sola persona.** Fase 3 (àudio en temps real, segona pantalla) pendent. **No és apta per exposar-la a Internet** tal com és
(vegeu «Desplegament»).

## Què inclou
- **Fase 1:** comparador de premsa (temes, Blindspot, framing, «Com s'explica»), verificador, Hemeroteca, transparència, captura des del navegador.
- **Fase 2:** validador d'URL, text i vídeo (transcripció) sobre el mateix pipeline (`/validador`, `/api/validator/*`, ADR 0010).

## Verificació del tancament
| Suite | Resultat |
|---|---|
| `pytest` (backend) | 480 passats |
| `ruff check` | net |
| `tsc --noEmit` · `vitest` · `vite build` | net · 19 passats · compila |
| Playwright E2E (mode demo, `npm run e2e`) | 46 passats |

## Auditoria (code-reviewer + tdd-guide)
Cap troballa crítica ni alta per al model local d'un sol usuari. Corregit en aquest tancament:
- **Etiqueta «assistit per IA»:** també si un LLM ha classificat frases que després es descarten (no només les afirmacions conservades) o ha triat candidates de l'Hemeroteca.
- **Afirmacions desades:** una afirmació > 300 caràcters (transcripcions sense puntuació) es descarta (`counts.discarded`) i com a molt se'n conserven 100 per informe.
- **Registre d'IA:** el validador ja no deixa cap frase de tercers a `ai_decision_log` (entrada → longitud + sha256 a totes les tasques; es conserva la sortida estructurada). Així «30 dies» és cert també per a aquest registre.
- **Ollama remot:** `AI_PROVIDER=ollama` amb un `LLM_BASE_URL` que no és loopback es tracta com a remot (bloquejat tret de `VALIDATOR_ALLOW_REMOTE_LLM=true`).
- `hide_parameters=True` a SQLAlchemy (els errors de SQL no imprimeixen text de tercers); `Accept-Encoding: identity` al fetcher (sense bombes de descompressió); `_safe` del CSV neutralitza fórmules precedides d'espais.
- **Tests afegits:** migració 0004 sobre una BD existent + upgrade/downgrade + sense deriva respecte dels models; retenció mixta (només s'esborra el que és vell, límit exacte 29/31 d); mode live amb
  `PageFetcher` (respx); guarda de LLM remot llegida de l'entorn; límits d'afirmacions; registre d'IA sense frases; assercions exactes en lloc de `in (200, 422)`.

## Límits coneguts que es mantenen (beta)
- El resum extractiu desa fins a 3 frases literals (≤ 300 car.) i les afirmacions verificables també es desen (30 d): és el mínim per mostrar l'informe. No és el cos.
- DNS rebinding entre `check_url` i la connexió (ADR 0010): acceptat en local; **bloquejant en núvol**.
- Fins que el procés acaba, el cos viu en memòria; si el procés mor enmig d'una petició pot quedar a la BD fins a la purga diària. SQLite pot conservar el text buidat a pàgines lliures/WAL fins al checkpoint.
- Els GET (informes, exportació, registre d'IA) i alguns POST antics (`/api/compliance/retention/run`, `/api/press/ingest`, `/api/trackrecord/detect`) no passen per la guarda `Host` + `X-DADA-Client`: un web extern podria disparar-los contra `localhost` (impacte baix: ingesta i purga de dades que caduquen igualment).
- Sense límit de temps total per descàrrega; l'espera de cortesia (fins a 120 s) bloqueja el fil de la petició.
- Sense transcripció automàtica de YouTube (cal `guardian` + ADR) ni transcripció local.

## Desplegament (Vercel + backend remot): què cal abans d'exposar-ho
> **Actualització 2026-11-27:** els bloquejants 2–6 s'han resolt al codi amb l'[ADR 0011](adr/0011-desplegament-remot.md) i la guia [`desplegament-railway-vercel.md`](desplegament-railway-vercel.md).
> L'1 (autenticació) s'ha cobert amb *un* administrador (`ADMIN_TOKEN`) i accés per clau als informes: no hi ha comptes d'usuari. El que queda és el RGPD en remot (apartat de sota), que no el pot resoldre el codi.
> El text que segueix és el diagnòstic original, es conserva com a històric.

**Bloquejants (diagnòstic original):**
1. **Autenticació i autorització.** Tot és anònim; els informes tenen id seqüencial. Cal login/sessions, propietat per informe i protegir els endpoints d'administració (retenció, ingesta, revisió de contradiccions).
2. **La guarda «local» deixa de servir.** `LOCAL_HOSTS` + `X-DADA-Client` retornen 403 a qualsevol `Host` públic (captura i validador). S'ha de substituir per autenticació + CSRF/`Origin` — no n'hi ha prou ampliant la llista (obriria l'SSRF a tothom).
3. **SSRF des del núvol.** Connectar a la IP ja validada (anul·la el DNS rebinding) i filtrar la sortida (metadades `169.254.169.254`, RFC1918). Rate limiting per usuari/IP, quota de sortida, límit de concurrència i deadline global per descàrrega.
4. **Backend persistent.** Vercel (serverless) no serveix per al backend: APScheduler dins del procés, SQLite WAL + FTS5 + `data/cache` necessiten disc persistent i un sol worker. Usar un contenidor (VPS/Fly/Railway) amb volum, o PostgreSQL (perdent FTS5: la cerca de l'Hemeroteca cau a `ILIKE`; revisar els triggers de retenció).
5. **Frontend a Vercel.** El client fa `fetch("/api/…")` relatiu: el proxy de Vite només existeix en desenvolupament. Cal `vercel.json` amb *rewrites* a l'API (o una `VITE_API_URL`) i `CORS_ORIGINS` amb el domini de Vercel. Un rewrite canvia el `Host` i el *timeout* de Vercel pot tallar una descàrrega lenta.
6. **Configuració de producció:** `DADA_MODE=live` explícit (el per defecte és `demo`), `AI_PROVIDER=rules` (o Ollama en loopback), cap `VALIDATOR_ALLOW_REMOTE_LLM`, `.env` fora del repo, HTTPS/HSTS, logs sense cos.

**RGPD en remot:** el text enganxat ja no és «tot en local»: cal actualitzar el registre d'activitats i la DPIA (responsable, encarregat, base jurídica, informació a l'usuari, transferències) abans d'obrir-ho.
La resta de recomanacions (límit de mida al proxy, log d'abús, `secure_delete`/checkpoint de SQLite) són a l'auditoria.

## Següents passos
Fase 3 (àudio en temps real + segona pantalla); autenticació i desplegament; `TrustedHostMiddleware` global i guarda a tots els POST; transcripció automàtica de YouTube i local (amb `guardian` + ADR).
