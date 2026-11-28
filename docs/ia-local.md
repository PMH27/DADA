# IA local de DADA: posar-la en marxa i entrenar-la (ADR 0017)

La IA local corre **al teu ordinador** amb [Ollama](https://ollama.com). Fa dues feines que el servidor li encarrega:

1. **Matís de context** de les afirmacions del validador: tipus (xifra, causa, promesa…), to (assertiu, irònic, exagerat…) i, si
   cal, un matís («veritat a mitges») amb una **cita literal** del context. Només pot **rebaixar** un «Verdader» a «Falta context»;
   mai no aporta xifres ni puja cap veredicte, i el veredicte del motor de regles es conserva al costat.
2. **Enfocament dels titulars** per a la classificació automàtica de mitjans (ADR 0016): compara com titula cada mitjà el mateix fet.

Si l'ordinador està apagat, DADA funciona igual amb les regles: la IA local només hi afegeix matisos i senyals.

## Fase A — Fer-la servir ja (sense entrenar)

1. Instal·la **Ollama** (ollama.com → Download per a Windows).
2. Baixa el model base (≈ 2,5 GB; cap a una GPU de 4 GB):
   ```powershell
   ollama pull qwen3:4b-instruct
   ```
3. Engega el treballador com per a la transcripció (`scripts\treballador.ps1`, vegeu `docs/transcripcio-local.md`). Si Ollama és
   engegat, el treballador també agafa les feines d'IA. Per fer servir un altre model: `$env:DADA_OLLAMA_MODEL = "dada-context"`.
4. Al validador, cada afirmació mostrarà «assistit per IA · tipus · to» i, si s'escau, el matís amb la cita.

> Per què **Qwen3-4B-Instruct-2507** i no Qwen3.5-4B: és de la mateixa família i mida, però només text (Qwen3.5-4B és multimodal,
> imatge + text), i això fa l'entrenament i la conversió a Ollama molt més senzills i fiables. Llicència Apache-2.0.

## Fase B — Entrenar-la amb les nostres dades (pas a pas)

L'objectiu és un model **ajustat a com parlen els polítics en català i castellà** i a les nostres etiquetes. Calen unes
**500–1.000 afirmacions etiquetades**. Les etiqueta primer un model gran i tu només revises les dubtoses.

| Pas | Què fas | On | Temps aproximat |
|---|---|---|---|
| 1 | Reunir transcripcions de debats i entrevistes (`.vtt`, `.srt`, `.txt` amb marques de temps) en una carpeta | El teu ordinador | segons quantes en tinguis |
| 2 | `prepara_dades.py` → afirmacions candidates amb el seu context | El teu ordinador | minuts |
| 3 | `etiqueta_primera_passada.py` → primera passada amb Claude Opus 5.5 | El teu ordinador (API d'Anthropic) | ≈ 1 h per 1.000 |
| 4 | Revisar només les dubtoses a **DADA → IA local · revisió** | Navegador (res no surt de l'ordinador) | 2–4 h per 1.000 |
| 5 | `entrena.py` (QLoRA) a Google Colab o Kaggle amb GPU gratuïta | Núvol, un cop | 1–2 h |
| 6 | Convertir a GGUF i crear el model a Ollama | El teu ordinador | 20 min |
| 7 | `avalua.py`: comparar el model entrenat amb el base | El teu ordinador | minuts |

### Pas 2 — Preparar les dades
```powershell
backend\.venv\Scripts\python scripts\ia_context\prepara_dades.py C:\dada-dades\transcripcions dades\candidates.jsonl
```
Fa servir el detector d'afirmacions de DADA (regles). No pugis `dades\` enlloc ni al repositori: són texts de tercers.

### Pas 3 — Primera passada amb un model gran
```powershell
py -3.14 -m venv .venv-ia
.\.venv-ia\Scripts\pip install -r scripts\ia_context\requirements-etiqueta.txt   # anthropic==2.14.0 (regla 6: revisa-ho)
$env:ANTHROPIC_API_KEY = "..."   # o «ant auth login»
.\.venv-ia\Scripts\python scripts\ia_context\etiqueta_primera_passada.py dades\candidates.jsonl dades\etiquetades.jsonl
```
Cada afirmació surt **una vegada** cap a l'API d'Anthropic (són declaracions públiques) només per crear les dades d'entrenament.
Es marca per revisar tot el que té matís, confiança < 0,75 o una cita que no és literal. Si s'interromp, torna-ho a executar: continua.

### Pas 4 — Revisió (tu)
DADA → **IA local · revisió** → carrega `etiquetades.jsonl` → corregeix i confirma els dubtosos → descarrega
`etiquetades-revisades.jsonl`. El fitxer no surt del navegador. Criteri: un matís només si la cita del context ho demostra.

### Pas 5 — Entrenar (Colab o Kaggle, GPU T4)
1. Puja el repositori (o la carpeta `scripts/ia_context` + `backend/src/dada/ai/context.py`) i `etiquetades-revisades.jsonl`.
2. ```bash
   pip install -r scripts/ia_context/requirements-entrena.txt
   python scripts/ia_context/entrena.py etiquetades-revisades.jsonl sortida_model
   ```
   Guarda un 15 % per a la prova (`sortida_model/test.jsonl`). Resultat: `sortida_model/model-fusionat`.

### Pas 6 — Convertir per a Ollama
Amb [llama.cpp](https://github.com/ggml-org/llama.cpp) (al mateix Colab):
```bash
python llama.cpp/convert_hf_to_gguf.py sortida_model/model-fusionat --outfile dada-context-f16.gguf
llama.cpp/build/bin/llama-quantize dada-context-f16.gguf dada-context-q4_k_m.gguf Q4_K_M
```
Baixa `dada-context-q4_k_m.gguf` (≈ 2,5 GB) a la carpeta `scripts\ia_context\` i:
```powershell
cd scripts\ia_context
ollama create dada-context -f Modelfile
$env:DADA_OLLAMA_MODEL = "dada-context"
```

### Pas 7 — Avaluar abans de fer-lo servir
```powershell
backend\.venv\Scripts\python scripts\ia_context\avalua.py sortida_model\test.jsonl --model qwen3:4b-instruct
backend\.venv\Scripts\python scripts\ia_context\avalua.py sortida_model\test.jsonl --model dada-context
```
Fes-lo servir només si millora el base, sobretot en **precisió del matís** (un matís fals és pitjor que un d'oblidat). Torna a
entrenar cada cop que tinguis unes centenars d'afirmacions revisades més.

## Garanties
- El servidor valida cada resposta: esquema tancat, cita literal del context, confiança ≥ 0,6. Si no, el matís es descarta.
- **Només rebaixa** «Verdader» → «Falta context». El `Verdict` del motor de regles es conserva i es mostra al costat.
- Tot el que passa pel model surt marcat «assistit per IA» i queda al registre d'IA (sense text de tercers: longitud + empremta).
- El text de context només viu a la feina fins que l'ordinador respon (com a molt 24 h).
- **Què no s'ha provat aquí:** l'execució real d'Ollama, l'etiquetatge amb l'API i l'entrenament (els paquets no s'han instal·lat;
  regla 6). Sí que s'ha provat tota la part del servidor i del treballador amb tests.
