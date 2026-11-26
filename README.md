# DADA — Detector d'Afirmacions, Debats i Actualitat

Plataforma web local d'anàlisi mediàtica i verificació factual. Arquitectura i regles del projecte: [`CLAUDE.md`](CLAUDE.md).

## Arrencada ràpida (Windows / PowerShell)

```powershell
# 1. Backend (un cop)
py -3.14 -m venv backend\.venv
backend\.venv\Scripts\python -m pip install --only-binary=:all: -r backend\requirements-dev.txt

# 2. Frontend (un cop)
cd frontend; npm install --ignore-scripts; cd ..

# 3. Arrencar (mode demo, sense xarxa)
.\scripts\dev.ps1            # API http://127.0.0.1:8100/docs · Web http://localhost:5180
```

El mode `demo` carrega 20 mitjans, 60 titulars **sintètics**, 5 actors **sintètics** i dades oficials **simulades**. Per veure RSS reals: `.\scripts\dev.ps1 -Mode live`.

## Scripts

| Script | Per a què |
|---|---|
| `scripts/dev.ps1` | Arrenca backend + frontend |
| `scripts/seed.py` | Recarrega les dades de demostració (idempotent) |
| `scripts/check_feeds.py [--discover]` | Comprova els RSS reals de cada mitjà |

## Tests

```powershell
cd backend;  .venv\Scripts\python -m pytest -q ; .venv\Scripts\ruff check src tests
cd frontend; npm test ; npm run build
```

## Estat

Fase 1: Bloc 1 (esquelet, catàleg de mitjans, ingesta RSS) i Bloc 2 (capa d'IA, temes, Blindspot Radar, framing) fets.
Pendent: Bloc 3 (pipeline d'afirmacions, connectors oficials, hemeroteca, transparència, E2E). Veure `CLAUDE.md`.

Proveïdors d'IA: `AI_PROVIDER=rules` (per defecte) · `ollama` · `openai_compatible` (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`) · `anthropic`. Veure `.env.example`.
Registre d'ordres d'IA exportable: `/api/compliance/ai-decisions?format=csv|json`.
