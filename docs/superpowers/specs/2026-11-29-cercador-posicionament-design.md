# Cercador de posicionament dels mitjans i web reduïda — disseny

Data: 2026-11-29 · Estat: proposat, pendent d'aprovació · Substitueix temporalment, com a prioritat, el projecte «Arxiu públic»
(`2026-11-29-arxiu-reaprofitament-design.md`, aprovat i aparcat).

## 1. Per què

L'usuari vol una web pública més senzilla, centrada en la premsa: **Titulars, Temes i Mitjans**, més una secció nova,
el **Cercador**. Hi escrius un tema i veus, per a cada mitjà, **des de quin angle l'explica** i **on cau als eixos**
esquerra–dreta i centralisme–sobiranisme quan en parla. La resta de seccions queda «descatalogada» de moment: fora del menú,
però no s'esborra.

Restriccions de l'usuari: **0 € al mes**; resposta en segons; IA **precalculada en segon pla** (opció A, 2026-11-29).

## 2. Objectius, no-objectius i antiobjectius

**Objectius**
- Menú amb només **Titulars · Temes · Mitjans · Cercador**. Les altres pàgines continuen existint per URL, sense entrada al menú.
  Al peu hi queda un enllaç a «Transparència i metodologia» (obligació de transparència d'IA).
- Cada titular té, desats a la base de dades: angle(s), posició als dos eixos (−3..+3) i la **frase literal** que ho justifica.
  Ho calcula la IA en segon pla; mentrestant hi ha l'angle per regles i l'etiqueta «IA pendent».
- `/cercador`: cerca per tema amb sinònims ca/es i ampliació per IA (amb cau), resultat a l'instant amb el mapa de dos eixos,
  una fila per mitjà (angles en %, posició als eixos amb el nombre de titulars, la classificació general al costat) i els titulars desplegables com a prova.
- Funciona avui des del servidor actual, sense l'ordinador de l'usuari (Groq, pla gratuït); Ollama com a recanvi; regles com a mínim.

**No-objectius**
- Esborrar o refer les seccions descatalogades; l'arxiu públic (aparcat); comptes i pagaments; migració a Oracle.
- Cerca semàntica amb *embeddings* (cal instal·lar models: més endavant, amb `guardian`).
- Analitzar el cos de les notícies: només titular i entradeta (regla 5).

**Antiobjectius**
- Presentar el resultat com «el biaix» o «la ideologia» d'un mitjà: és com en parlen **aquests titulars**, aproximat, amb proves.
- Mostrar una posició als eixos sense cap titular que la justifiqui, o amb una justificació que no sigui literal.
- Superar els límits del pla gratuït (factures o bloqueig): hi ha pressupost diari i, si s'acaba, s'espera a l'endemà.
- Que una cerca pública pugui disparar peticions il·limitades a la IA.

## 3. Restriccions

- Regles d'or 2 i 5 i la de metodologia de «Com s'explica» (`docs/ai-act/com-s-explica.md`): capes separades (classificació
  general del mitjà ≠ anàlisi del text) i mai es deriva un «biaix del mitjà» del text.
- AI Act art. 50: «assistit per IA · aproximat» a tot el que surt de la IA; cada crida queda a `ai_decision_log`.
- Retenció: els titulars es purguen als 90 dies (`RETENTION_DAYS`); la seva anàlisi s'esborra amb ells.
- Instal·lació de tercers (regla 6): **cap paquet nou**. Groq s'usa per HTTP amb `httpx` (ja hi és), amb l'API compatible amb OpenAI.
- Cost 0 €: Groq gratuït (sense targeta) amb pressupost diari configurable; cap servei de pagament.
- L'usuari ha de comprovar que les condicions de Groq permeten l'ús comercial **abans de monetitzar** (si no, es canvia a Ollama al servidor).

## 4. Enfocaments considerats

| | Com | Pros | Contres |
|---|---|---|---|
| **A. Precalcular (triat)** | Cada titular s'analitza un cop en arribar; la cerca només suma | Instantani, peticions acotades | Els titulars nous esperen uns minuts la IA |
| B. Calcular en cercar | IA en el moment de la cerca, amb cau | Sempre complet | 5–20 s per cerca; els límits gratuïts no aguanten el públic |
| C. Només regles | Lèxic per a l'angle | Gratuït i sense dependències | Els eixos no es poden fer bé amb paraules |

Triat: **A** (usuari, 2026-11-29).

## 5. Disseny

### 5.1 Angles

Llista fixa (fitxer nou `config/angles.yaml`, amb el mateix format de lèxic que `config/focus.yaml` per a les regles):
`economic` (Econòmic), `social` (Social), `politic` (Polític / partidista), `judicial` (Judicial / legal),
`institucional` (Institucional), `identitari` (Identitari / nacional), `seguretat` (Seguretat / ordre públic),
`internacional` (Internacional), `huma` (Humà / testimonial). Un titular té un angle principal i, opcionalment, un de secundari.
Si no n'hi ha cap clar, l'angle és `indeterminat` (no compta als percentatges, però es diu quants n'hi ha).

### 5.2 Anàlisi de cada titular (taula nova `ArticleAngle`)

`article_id` (PK, FK `article`), `angles: list[str]` (1–2), `esquerra_dreta: int | None`, `nacional: int | None` (−3..+3),
`evidence: str` (≤ 160, literal), `engine: str` (`groq` | `ollama` | `rules`), `model: str | None`, `prompt_version: str`,
`computed_at`. Migració 0009. S'esborra amb l'article (retenció).

- **Regles, a l'instant:** en ingerir un titular (subscripció a l'esdeveniment `articles.ingested`) es calcula l'angle amb el lèxic.
  Els eixos queden `None`, amb `engine = rules` («IA pendent» a la UI).
- **IA en segon pla:** una tasca de l'APScheduler cada 10 minuts agafa titulars amb `engine = rules`, primer els més nous
  i després el fons dels 90 dies, i els envia **en lots de fins a 20 agrupats per tema** (`cluster_id`; els que no en tenen,
  per proximitat de data). El model veu com titulen el mateix fet els altres mitjans, però puntua **cada titular** per separat.
  - Prompt versionat `angle-v1` (fitxer nou `ai/angle.py`, com `ai/framing_local.py`): mitjans amb **codis neutres** (M1, M2…)
    perquè no jutgi pel nom; per a cada titular, `angles`, `esquerra_dreta`, `nacional` i `evidence`. Si el fet no té dimensió
    política o nacional, 0. Respon només JSON (esquema tancat).
  - **Validació:** esquema estricte, angles de la llista, valors dins l'escala, i la cita ha de ser literal del titular o de
    l'entradeta d'aquell mateix titular (si no, eixos a `None` i es queda l'angle per regles). Res d'això pot crear xifres.
  - **Motors**, per ordre, segons la configuració:
    1. `groq`: variables noves `ANGLE_AI_BASE_URL` (per defecte `https://api.groq.com/openai/v1`), `ANGLE_AI_API_KEY` i `ANGLE_AI_MODEL`.
       Totes tres van separades del `AI_PROVIDER` general, perquè no canviï el validador.
    2. `ollama`: si no hi ha clau de Groq però sí `WORKER_TOKEN`, els lots van a la cua `aijob` (tipus nou `article_angle`) i els
       fa el treballador de l'ordinador (ADR 0017) o, més endavant, el servidor d'Oracle. El protocol és el mateix que les feines d'IA actuals.
    3. Cap: només regles.
  - **Pressupost:** `ANGLE_AI_DAILY_REQUESTS` (per defecte 200) i `ANGLE_AI_PER_MINUTE` (per defecte 20). El recompte surt del
    `ai_decision_log` del dia. Si s'arriba al límit, o Groq respon 429, s'atura fins a la passada següent (amb `Retry-After`)
    o fins a l'endemà.
  - Cada lot queda a `ai_decision_log`: proveïdor, model, `angle-v1`, entrada (titulars públics, que ja són a la BD) i sortida.

### 5.3 Cerca

- **Recuperació:** índex FTS5 nou `article_fts(title, summary)` amb triggers (migració 0009; amb PostgreSQL, `ILIKE`). Els termes
  es normalitzen i s'amplien amb `config/synonyms.yaml` (formes canòniques ca/es), sobre els últims `days` dies (per defecte 90,
  màxim 90).
- **Ampliació per IA:** per a una consulta nova, una sola crida curta al mateix motor (Groq) demana fins a 8 termes relacionats
  en català i castellà (p. ex. «habitatge» → lloguer, alquiler, desnonaments, hipoteca…). Es desa a la cau (taula `SearchExpansion`:
  consulta normalitzada, termes, model, data) durant 7 dies i compta al pressupost diari. A la UI surt «També he cercat: …»,
  amb cada terme com una etiqueta que es pot treure. Si el motor no està disponible o el pressupost s'ha acabat, només sinònims, sense error.
- **Agregació per mitjà**, sobre els titulars trobats:
  - `n` titulars; angles en % (sobre els que tenen angle determinat); quants són «IA pendent».
  - Eixos: mitjana dels titulars puntuats per IA, arrodonida a 0,5, amb el nombre de titulars. Calen **≥ 3 titulars puntuats** per
    mostrar-la; si no, «pocs titulars».
  - Classificació general del mitjà (`auto_classification.effective_value`), sempre en una capa separada.
  - Titulars ordenats per data, amb angle, posició, cita i enllaç a l'original.
- **API:** `GET /api/search?q=&days=90&terms=` (`q` de 2 a 100 caràcters; `terms` opcional per treure termes ampliats) →
  `{query, terms: {synonyms, ai}, days, total, outlets: [...], map: [{slug, name, esquerra_dreta, nacional, n}], pending, notice}`.
  Té límit de peticions per IP (`rate_limited("search", …)`) i cau en memòria de 5 minuts per consulta. Com a molt 300 titulars per cerca
  (els més recents) i 30 per mitjà a la resposta.
- `notice`: «Aproximat i assistit per IA: mostra com en parlen aquests titulars, no la línia editorial del mitjà. Cada posició
  porta el titular que la justifica.»

### 5.4 Web

- **Menú** (`Layout.tsx`): Titulars · Temes · Mitjans · Cercador. Treure del menú Blindspot, Framing, Captura, Verificador,
  Validador, Hemeroteca, IA local i Debat TV; les rutes continuen funcionant (la captura del navegador d'El Periódico continua
  fent servir `/captura`). Peu: «Transparència i metodologia».
- **`/cercador`:** camp gran de cerca; etiquetes «També he cercat»; mapa de dos eixos (Recharts `ScatterChart`, ja instal·lat;
  cada punt és un mitjà amb nom; la mida del punt indica quants titulars); a sota, una fila per mitjà:

```
 Ara        Social 60 % · Econòmic 25 %     Esquerra–dreta −1 · Nacional +2 (12 titulars)    ▸
            Classificació general: −1 · +3
   ▸ «Els lloguers pugen un 12 % i expulsen els veïns del centre» — social · −1 · +0 · 12/11
```
  Avís (`notice`) visible a dalt; «assistit per IA · aproximat»; «IA pendent» als titulars encara sense IA. Estats buits clars
  («Cap titular sobre aquest tema en els últims 90 dies»). Accessible: el mapa té una taula equivalent, i el color no és mai l'única informació.
- **Mode demo:** els titulars de demo porten una anàlisi d'IA fixa (`data/fixtures/angles/demo.json`), perquè el cercador i
  l'E2E funcionin fora de línia.

### 5.5 Proves

- Regles: angles del lèxic (taula de casos ca/es, indeterminat).
- Validació de la IA: angle fora de llista, valor fora d'escala, cita no literal o d'un altre titular → descartats; codis neutres
  (el nom del mitjà no surt al prompt).
- Planificador: pressupost diari i per minut, 429 amb `Retry-After`, fons de 90 dies després dels nous; motor `ollama` via
  cua quan no hi ha clau; res quan no hi ha cap motor.
- Cerca: sinònims, FTS5, ampliació amb cau (una sola crida per consulta i 7 dies), treure termes, `days`, límit de 300,
  «pocs titulars» amb < 3, capa general separada, retenció (s'esborra amb l'article).
- Web: menú amb 4 entrades; rutes amagades encara accessibles; Vitest del client; E2E del cercador en demo (cerca → mapa → fila → titulars).

## 6. Decidit per l'usuari
- Web amb Titulars, Temes, Mitjans i Cercador; la resta, descatalogada de moment.
- «Posicionament» = angle + posició als dos eixos.
- IA precalculada en segon pla (A), a 0 €, amb Groq gratuït, Ollama com a recanvi i regles.

## 7. Decisions preses pel disseny (revisables)
- Els 9 angles de §5.1; mínim de 3 titulars puntuats per mostrar la posició d'un mitjà; mitjana arrodonida a 0,5.
- Ampliació de la consulta per IA (≤ 8 termes, cau de 7 dies) dins del mateix pressupost.
- Les rutes descatalogades continuen accessibles per URL; enllaç de Transparència al peu.
- Pressupost per defecte: 200 peticions al dia i 20 per minut.

## 8. Queda a criteri de qui ho construeixi
- El model concret de Groq (un model obert d'instruccions amb sortida JSON; triar-lo després de comprovar la llista de models i
  els límits del compte) i l'ajust fi del prompt.
- La mida exacta dels lots, l'ordre de prioritat del fons i la forma de la cau en memòria.
- El disseny visual concret dins de l'estil actual.
