# DADA — Detector d'Afirmacions, Debats i Actualitat

Plataforma web **local** d'anàlisi mediàtica i verificació factual, en tres fases sobre un únic nucli compartit.
Arquitectura: [`docs/architecture.md`](docs/architecture.md) · regles del projecte: [`CLAUDE.md`](CLAUDE.md) · decisions: [`docs/adr/`](docs/adr).

## Estat
**Beta tancada (Fases 1 i 2)** per a ús local d'una sola persona: vegeu [`docs/beta-tancament.md`](docs/beta-tancament.md) (verificació, límits i
què cal abans d'un desplegament a hosting). Fase 3 (debat TV en temps real) pendent.

| Pantalla | Què fa |
|---|---|
| Titulars | Titulars RSS (només titular/entradeta/URL), filtre per mitjà i cerca |
| Mitjans i metodologia | Catàleg de 20 mitjans amb espectre multieix **provisional** i justificat |
| Temes · Blindspot · Framing | Clusters de notícies, temes coberts només per un extrem, to dels titulars |
| Verificador | Enganxa un text → afirmacions verificables vs opinions → veredicte amb cita, valor oficial i enllaç a la font |
| Hemeroteca | Declaracions i votacions per actor; **possibles** contradiccions sempre pendents de revisió humana |
| Validador | URL d'una notícia, text enganxat o transcripció d'un vídeo → afirmacions verificables amb veredicte, resum extractiu (TextRank, sense IA), segons clicables a YouTube i exportació JSON/CSV/Markdown; **no es desa el text de tercers** |
| Transparència | IA, metodologia, RGPD, retenció, supervisió humana i exportació del registre d'IA |

## Arrencada ràpida (Windows / PowerShell)

```powershell
# 1. Backend (un cop)
py -3.14 -m venv backend\.venv
backend\.venv\Scripts\python -m pip install --only-binary=:all: -r backend\requirements-dev.txt

# 2. Frontend (un cop)
cd frontend; npm install --ignore-scripts; cd ..

# 3. Arrencar (mode demo, sense xarxa ni claus)
.\scripts\dev.ps1            # API http://127.0.0.1:8100/docs · Web http://localhost:5180
```

Els ports són 8100 (API) i 5180 (web) per no col·lidir amb altres projectes a 8000/5173.

**Mode demo (per defecte):** 20 mitjans, 60 titulars **sintètics**, 5 actors i votacions **sintètics**, dades oficials **simulades** i 2 normes reals desades.
Tot el que és sintètic està marcat a la UI. **Mode live:** `.\scripts\dev.ps1 -Mode live` (RSS i APIs oficials reals).

## Configuració (`.env`, vegeu `.env.example`)
`DADA_MODE` · `AI_PROVIDER=rules|ollama|openai_compatible|anthropic` (+ `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`) · `RETENTION_DAYS` ·
`SEGMENT_RETENTION_DAYS` · `AI_LOG_RETENTION_DAYS`. Tota la lògica ajustable és a `config/*.yaml` (mitjans, espectre, clustering, blindspot, framing,
indicadors, toleràncies dels veredictes).

## Desplegament remot (Railway + Vercel)
`DADA_DEPLOYMENT=remote` activa el mode per a Internet: token d'administració, claus d'accés als informes, límits de ritme i mida, descàrrega d'URL tancada per defecte i SSRF
amb connexió fixada (sense paquets nous). Es desplega per fases (demo → live sense URL → URL només per a l'administrador). Guia: [`docs/desplegament-railway-vercel.md`](docs/desplegament-railway-vercel.md) ·
decisió: [`docs/adr/0011-desplegament-remot.md`](docs/adr/0011-desplegament-remot.md). El frontend llegeix `VITE_API_URL` (vegeu `frontend/.env.example`).

## Scripts
| Script | Per a què |
|---|---|
| `scripts/dev.ps1 [-Mode live] [-Seed]` | Arrenca backend + frontend |
| `scripts/seed.py` | Recarrega les dades de demostració (idempotent) |
| `scripts/check_feeds.py [--discover]` | Comprova els RSS reals de cada mitjà |
| `scripts/delete_actor.py SLUG [--yes]` | Dret de supressió: esborra un actor i les seves declaracions |

## Verificació
```powershell
cd backend;  .venv\Scripts\python -m pytest -q ; .venv\Scripts\ruff check src tests ..\scripts
cd frontend; npm run typecheck ; npm test ; npm run build
cd frontend; npm run e2e        # Playwright sobre 8100/5180, BD pròpia (data/e2e.db); usa Edge (E2E_CHANNEL=chrome per a Chrome)
```
`npm run e2e` no descarrega navegadors: fa servir l'Edge/Chrome instal·lat. Necessita els ports 8100 i 5180 lliures.

## Compliment
RGPD i AI Act: [`docs/rgpd/`](docs/rgpd) (registre d'activitats, DPIA lleugera, retenció) i [`docs/ai-act/`](docs/ai-act) (fitxa del sistema, registre de riscos).
Orientació tècnica, no assessorament jurídic.
