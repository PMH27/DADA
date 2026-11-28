# Desplegament: backend a Railway + frontend a Vercel

Guia operativa de l'[ADR 0011](adr/0011-desplegament-remot.md). Tres fases escalonades; passa a la següent només quan la
comprovació de l'anterior és correcta. **Cap pas d'aquí instal·la paquets nous** (la imatge usa `requirements.lock.txt`, ja revisat amb `guardian`).

## 0. Abans de començar
1. Genera dos secrets aleatoris (cadascun ≥ 24 caràcters) i guarda'ls en un gestor de contrasenyes:
   ```powershell
   backend\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(32))"   # una vegada per a ADMIN_TOKEN i una altra per a APP_SECRET
   ```
2. Comprova en local que tot va: `cd backend; .venv\Scripts\python -m pytest -q` i `cd frontend; npm run check`.
3. El repositori ha d'estar a GitHub (Railway i Vercel el construeixen des d'allà). No hi ha d'haver cap `.env` versionat (`git ls-files | findstr /i "\.env"` només ha de mostrar `.env.example`).

## 1. Railway (backend)
1. **New Project → Deploy from GitHub repo.** Railway detecta el `Dockerfile` de l'arrel. *Root Directory*: l'arrel del repo (no `backend/`).
2. **Volum:** Service → *Volumes* → afegeix-ne un amb *mount path* `/data`. (Sense volum, la BD i el cau es perden a cada desplegament.) Un sol volum implica **una sola rèplica** i una breu interrupció a cada redesplegament.
3. **Domini públic:** Settings → Networking → *Generate Domain* (p. ex. `dada-api-production.up.railway.app`).
4. **Healthcheck:** Settings → *Healthcheck Path* = `/api/health`. (Railway el fa amb l'amfitrió `healthcheck.railway.app`; l'app l'accepta sempre. Verificat a Railway el 2026-11-28.) Si el domini generat apunta a un port concret (p. ex. 8000), posa també la variable `PORT` amb aquest valor.
5. **Variables** (Service → Variables). *Fase A:*

   | Variable | Valor |
   |---|---|
   | `ADMIN_TOKEN` | el secret generat |
   | `APP_SECRET` | l'altre secret generat |
   | `ALLOWED_HOSTS` | el domini de l'API, sense `https://` (p. ex. `dada-api-production.up.railway.app`) |
   | `CORS_ORIGINS` | `https://dada-web-eta.vercel.app` (https, **sense** `/` final; separa'n diversos amb comes) |

   La imatge ja porta `DADA_DEPLOYMENT=remote`, `DADA_MODE=demo`, `AI_PROVIDER=rules`, `DATABASE_URL=sqlite:////data/dada.db` i `CACHE_DIR=/data/cache`. Railway injecta `PORT`.
   **Si falta algun dels quatre de la taula, l'app no arrenca** i als *Deploy Logs* surt `DADA_DEPLOYMENT=remote necessita: …`.
6. **Comprova:** `https://<domini>/api/health` → `{"status":"ok","mode":"demo",…}`. `https://<domini>/docs` → 404 (és el correcte).

> Railway ha declarat obsolet `railway.json` (Config as Code); per això no n'hi ha cap al repositori i tot es configura des del panell.

## 2. Vercel (frontend)
1. Project → Settings → Environment Variables: `VITE_API_URL` = `https://<domini de Railway>` (https, sense `/` final). És de *build*: **cal redesplegar** després de canviar-la.
   El mateix domini ha de ser a `connect-src` de la CSP de `frontend/vercel.json`; si no, el navegador bloqueja les crides a l'API.
2. *Root Directory*: `frontend`. Vercel detecta Vite; `frontend/vercel.json` afegeix el fallback SPA (les rutes com `/validador` no donen 404) i capçaleres bàsiques.
3. Obre `https://dada-web-eta.vercel.app`: la capçalera ha de dir **DEMO** i mostrar els mitjans i titulars. Si diu «No es pot connectar amb el backend», revisa `VITE_API_URL` i `CORS_ORIGINS` (és l'error més comú: una barra final o `http://`).
4. Domini propi o *preview deployments*: afegeix-los a `CORS_ORIGINS` (comes). Els previews de Vercel tenen un domini diferent a cada desplegament; no s'admeten amb comodins a propòsit.

### Prova de la fase A
- Validador → pestanya **URL** → carrega un exemple de demo → informe amb afirmacions. L'URL del navegador conté `?run=…&k=…`; sense la `k`, l'informe dona 404 (comprova-ho en una finestra privada).
- Capçalera dreta: apareix el camp **Token d'administració**. Introdueix `ADMIN_TOKEN` → surt «Administració». Transparència → «Simula la purga ara» funciona; sense token diu que és només per a l'administració.
- Verificador: verifica un text d'exemple; el detall funciona des de l'enllaç de l'informe; «Verificacions recents» només hi surt amb el token.

## 3. Fase B — dades reals, sense descarregar URL
A Railway: `DADA_MODE=live`. Es farà la ingesta RSS cada `INGEST_INTERVAL_MINUTES` i les APIs oficials seran reals.
- `VALIDATOR_URL_FETCH` queda a `auto` (= `off` en remot): la pestanya URL avisa que s'ha d'enganxar el text; **Text** i **Transcripció** funcionen sense xarxa.
- Les dades de demo (sintètiques) continuen a la BD fins que no s'esborrin; en `live` el seed no es torna a executar. Per començar de zero, esborra el volum o la BD abans de canviar de mode.
- Comprova `/api/health` → `"mode":"live"` i que apareixen titulars reals al cap d'uns minuts.

## 4. Fase C — descàrrega d'URL (només administrador)
A Railway: `VALIDATOR_URL_FETCH=token`. Només qui introdueix `ADMIN_TOKEN` pot fer servir la pestanya URL. Salvaguardes: IP fixada i filtre de sortida, 2 descàrregues simultànies, 5/min per IP, 45 s en total, `robots.txt` i espera de cortesia.
- Prova: introdueix el token i analitza una URL pública. Una URL a `http://169.254.169.254/…` o `http://localhost` ha de donar «url_no_permesa».
- **No** posis `VALIDATOR_URL_FETCH=on` (amb `live` en remot, l'app ho rebutja en arrencar).
- Obrir-ho a tothom (sense token) requeriria autenticació d'usuaris, quota per usuari i una revisió de seguretat externa: no és aquest disseny.

## Operació
- **Rotar un secret:** canvia `ADMIN_TOKEN` a Railway (redesplega) i surt/entra al navegador. Canviar `APP_SECRET` invalida els enllaços `?k=` ja compartits (els informes continuen existint fins a la purga de 30 dies).
- **Retenció:** purga diària a les 03:30 UTC (titulars 90 d, textos i informes 30 d, registre d'IA 365 d). Ajustable amb `RETENTION_DAYS`, `SEGMENT_RETENTION_DAYS`, `AI_LOG_RETENTION_DAYS`.
- **Còpies de seguretat:** el volum de Railway és l'únic lloc amb dades. Les dades de demo es regeneren; el que cal preservar són les revisions humanes (contradiccions) i el registre d'IA: exporta'ls amb el token des de Transparència.
- **Logs:** el servidor corre sense registre d'accés (conté IP i claus). Els errors es registren sense text de tercers.
- **Només una rèplica i un worker.** No escalis el servei horitzontalment sense abans moure el rate limit i l'scheduler fora del procés.

## RGPD / AI Act abans d'obrir-ho al públic
La interfície ja mostra «assistit per IA», «resum extractiu per regles — sense IA» i els avisos de retenció; el registre d'IA és exportable. **El que no resol el codi** (cal fer-ho abans de
convidar altra gent): registre d'activitats de tractament i DPIA actualitzats (ara hi ha responsable, encarregats —Railway i Vercel—, possibles transferències fora de l'EEE i text enganxat per tercers), informació als usuaris sobre
què passa amb el text enganxat, i la base jurídica. Vegeu `docs/rgpd/`. Orientació tècnica, no assessorament jurídic.
