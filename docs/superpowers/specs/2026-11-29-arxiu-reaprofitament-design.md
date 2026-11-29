# Arxiu públic de verificacions i reaprofitament d'anàlisis (opció A) — disseny

Data: 2026-11-29 · Estat: proposat, pendent d'aprovació · Primer dels cinc projectes del pla «DADA obert al públic a 0 €»

## 1. Per què

DADA s'obrirà al públic i s'ha de poder mantenir a **0 € al mes** (decisió de l'usuari). Cada transcripció i cada anàlisi
costen temps de màquina, i avui cada vegada es fa tot de zero, encara que el mateix vídeo o la mateixa notícia ja s'hagin
analitzat. A més, totes les anàlisis s'esborren als 30 dies, i per això no queda cap memòria consultable.

Volem dues coses:
1. Un **arxiu públic i consultable** de les afirmacions verificades (qui ho va dir, on, quan, veredicte, font oficial).
2. **Reaprofitament:** si algú porta una font que ja s'ha analitzat, se li mostra l'informe a l'instant, sense transcriure,
   sense IA i sense tornar a analitzar.

Decisions de l'usuari (2026-11-29): obert al públic i monetitzable; opció **A** (reaprofitament per font) ara i **B**
(afirmacions semblants) més endavant; les anàlisis es publiquen **soles**, marcades «verificació automàtica», amb un botó
«Avisa d'un error» que revisa l'usuari; l'arxiu es fa ja amb l'estil nou i senzill de la web.

## 2. Objectius, no-objectius i antiobjectius

**Objectius**
- Arxiu públic a `/arxiu`: cercador de text i filtres (persona, veredicte, mitjà o canal, tema o indicador, data).
- Les anàlisis de **fonts públiques** es conserven indefinidament; les privades continuen amb la purga de 30 dies.
- Abans d'analitzar un enllaç (notícia o YouTube), DADA mira si ja és a l'arxiu i ofereix l'informe existent.
- Si un informe arxivat té més de 30 dies quan s'obre, es tornen a contrastar les xifres amb les dades oficials actuals
  **a partir dels camps ja extrets**, sense transcripció ni IA.
- Botó «Avisa d'un error» a cada afirmació pública, i una llista d'avisos per a l'administrador.
- Dret d'oposició i supressió: l'administrador pot amagar o esborrar una anàlisi o una afirmació.

**No-objectius (d'aquest projecte)**
- Opció B (cerca d'afirmacions semblants entre fonts diferents): projecte posterior. Aquí només es deixa preparat l'índex FTS5.
- Comptes d'usuari, quotes i pagaments; web simplificada completa; migració a Oracle/Cloudflare; botó de YouTube; IA al
  servidor. Són els projectes següents.
- Activar la descàrrega de notícies des del servidor (`VALIDATOR_URL_FETCH`): és una decisió apart (seguretat/SSRF).

**Antiobjectius (seria un fracàs encara que funcionés)**
- Publicar com a dita per un polític una frase que només ha aportat un visitant sense cap font comprovable.
- Que un sol visitant pugui amagar, substituir o reescriure una verificació publicada.
- Desar transcripcions senceres o cossos de notícies per poder-les reaprofitar (es manté la minimització: només afirmacions
  ≤ 300 caràcters, resum extractiu i metadades).
- Que l'arxiu afirmi coses sense font: tot veredicte continua portant cita, URL oficial, valor oficial i data de consulta.

## 3. Restriccions

- Regles d'or 1–5 de `CLAUDE.md`: `pipeline/` no s'adapta a aquest projecte (només s'hi criden funcions existents); la IA no aporta xifres;
  contradiccions sempre pendents de revisió; drets d'autor (mai el cos).
- RGPD: base de l'arxiu = interès legítim / finalitat periodística sobre declaracions públiques de persones amb rellevància
  pública (art. 85, com ja es fa amb `Statement`). Cal actualitzar el registre de tractaments, la DPIA i la política de retenció.
- AI Act (art. 50): l'etiqueta «assistit per IA» es manté on hi ha intervingut un LLM; «verificació automàtica» a tot l'arxiu.
- Cost 0 €: SQLite al mateix servidor, sense serveis nous.
- Desplegament actual (Railway + Vercel) i el futur (Oracle + Cloudflare): no s'hi depèn de res específic.

## 4. Enfocaments considerats

| | Com | Estalvi | Complexitat |
|---|---|---|---|
| **A. Per font (triat)** | Identitat de la font (URL normalitzada o `video_id` de YouTube) → informe existent | Gran (el cas habitual) | Baixa |
| B. A + afirmacions semblants | FTS5 per afirmació: «ja verificada a…» | Més gran | Mitjana (projecte següent) |
| C. Memòria de la IA | Cau de la classificació per frase | Petit (no estalvia transcripció) | Baixa |

Triat: **A** (usuari, 2026-11-29). B vindrà després i reaprofitarà l'índex FTS5 que es crea aquí.

## 5. Disseny

### 5.1 Què és públic i què és privat

Una anàlisi (`ValidationRun`) és **pública** si té una font pública identificable:
- **notícia descarregada pel servidor** (`source_type = article_url`, `origin = fetched`), o
- **vídeo de YouTube** (`video_id` no nul), sigui quin sigui l'origen de la transcripció.

És **privada** si és text enganxat sense descàrrega (`pasted_text`, encara que porti URL) o un fitxer pujat sense `video_id`.
Les privades es comporten com ara: purga als 30 dies i, en remot, clau `?k=`.

Per què es publiquen els vídeos encara que la transcripció l'aporti el visitant: cada afirmació enllaça el **segon exacte**
del vídeo, així que qualsevol persona la pot comprovar. Es mostra un avís clar segons la procedència de la transcripció
(`provenance`, desat a la fila):
- `dada`: la va fer DADA (feina de transcripció del servidor o del treballador), comprovat al servidor (§5.3);
- `usuari`: la va enganxar o pujar un visitant: «transcripció aportada per un usuari — comprova-la al vídeo».

Les notícies de text enganxat **no** es publiquen mai soles, encara que portin URL: el text no es pot comprovar contra
l'original. Un administrador en pot publicar una a mà.

### 5.2 Model de dades (migració 0009)

`ValidationRun`, columnes noves:
- `public: bool` (índex): calculat en crear-la segons §5.1. L'administrador el pot canviar.
- `source_key: str | None` (índex): identitat de la font: `yt:<video_id>` o `url:<url normalitzada>`.
- `canonical: bool` (índex): la primera anàlisi pública d'una `source_key` és la canònica (és la que surt a l'arxiu i al reaprofitament).
- `provenance: str | None`: `dada` | `usuari` (només vídeos).
- `rechecked_at: datetime | None`: darrera vegada que es van tornar a contrastar les xifres.
- `hidden_reason: str | None`: si l'administrador l'ha amagada (dret d'oposició, error greu…).

`ValidationClaimRef`, columnes noves: `hidden: bool` (afirmació amagada), `hidden_reason: str | None`.

Taula nova `ErrorReport`: `id`, `run_id`, `claim_id | None`, `reason` (`cita_incorrecta` | `parlant_equivocat` |
`xifra_mal_contrastada` | `altres`), `comment` (≤ 500 car.), `reporter_hash` (sha256 de IP + `APP_SECRET` + dia: distingeix
persones sense desar la IP), `status` (`nou` | `acceptat` | `rebutjat`), `created_at`, `resolved_at`.

Índex FTS5 `claim_archive_fts(text)` sobre les afirmacions de les anàlisis públiques, amb triggers per a SQLite (com
`statement_fts`; amb PostgreSQL, `ILIKE`). Les migracions que reconstrueixin taules l'han de recrear.

Dades existents: la migració marca com a públiques i canòniques les anàlisis que compleixen §5.1, amb `provenance = usuari`
si no se'n sap l'origen.

### 5.3 Reaprofitament

**Normalització de la URL** (`source_key`): esquema i domini en minúscules, sense `www.`, sense fragment ni paràmetres de
seguiment (`utm_*`, `fbclid`, `gclid`, `mc_*`, `ref`…) ni barra final, i variants AMP (`/amp`, `?outputType=amp`) reduïdes a
l'original. YouTube: qualsevol forma d'enllaç → `yt:<video_id>` (`parse_video_id` existent).

**Consulta prèvia:** `GET /api/archive/lookup?url=…` → `{found, run_id, title, created_at, claims, verdicts}` de l'anàlisi
canònica, o `{found: false}`. La web la crida quan s'escriu un enllaç a Validador (URL o Vídeo), **abans** de transcriure o
descarregar res, i mostra: «Aquest vídeo ja està analitzat (fa 3 dies, 5 afirmacions) · [Veure l'informe] · [Analitza'l igualment]».

**Si s'analitza igualment** una font que ja té anàlisi canònica, la nova anàlisi es desa **privada** (com una de text enganxat).
La canònica no la reemplaça ningú tret de l'administrador (acció «Fes-la canònica»). Així un visitant no pot sobreescriure
una verificació publicada (antiobjectiu).

**Procedència `dada` (vídeos):** quan la web envia una transcripció que ve d'una feina de transcripció (`TranscriptIn.job_id`,
camp nou opcional), el servidor comprova que la feina existeix, és `done`, és de tipus enllaç amb el mateix `video_id` i que
el sha256 del text coincideix amb el del resultat de la feina (el sha256 es desa a la feina en acabar, abans de la purga de 24 h).
Si coincideix → `provenance = dada`; si no → `usuari`. Si la transcripció d'una feina es desa amb parlants assignats pel
visitant, l'assignació continua marcada com a «parlant assignat per qui va fer l'anàlisi» (com ara).

**Tornar a contrastar:** en obrir una anàlisi pública amb `rechecked_at` (o `created_at`) de fa més de
`ARCHIVE_RECHECK_DAYS` (30), el servidor torna a jutjar cada afirmació numèrica **amb els camps ja extrets** (`Claim.slots`),
fent servir les funcions existents del matcher i de `verdict_engine` i els connectors (amb la seva cau), sense IA ni
transcripció. Si el veredicte o el valor oficial canvien, s'afegeix un `Verdict` nou (l'anterior es conserva: historial
auditable) i l'informe mostra «Actualitzat amb les dades oficials del dd/mm/aaaa». Com a molt una vegada per anàlisi cada
30 dies, i amb el límit de peticions existent. Si un connector falla, es manté el veredicte anterior.

### 5.4 Arxiu públic (API)

- `GET /api/archive/claims?q=&actor=&verdict=&outlet=&indicator=&source=video|noticia&from=&to=&page=&per_page=` →
  afirmacions de les anàlisis **públiques i canòniques**, sense les amagades, ordenades per data (o per rellevància si hi ha `q`).
  Cada element: text, parlant (actor o etiqueta, i com s'ha assignat), font (títol, mitjà/canal, enllaç al segon o a la notícia),
  veredicte (etiqueta, valor oficial, font oficial, data de consulta), `ai_assisted`, `provenance`, `run_id`.
- `GET /api/archive/facets` → recomptes per veredicte, persones i mitjans més freqüents (per als filtres).
- `GET /api/validator/runs/{id}`: les anàlisis públiques ja **no demanen** `?k=` en remot; les privades sí, com ara.
- Paginació: `per_page` ≤ 50. Límit de peticions per IP com la resta de l'API pública.

### 5.5 Avisos d'error i revisió

- `POST /api/archive/reports` (guarda de client existent + límit de peticions): `{run_id, claim_id?, reason, comment?}`.
- Un mateix `reporter_hash` només compta una vegada per afirmació. Quan una afirmació té **3 avisos `nou` de persones
  diferents**, s'amaga automàticament («en revisió») fins que l'administrador decideix. Un sol avís no amaga res.
- Administrador (`require_admin`): `GET /api/admin/reports`, `POST /api/admin/reports/{id}/resolve` (`acceptat` | `rebutjat`),
  i accions sobre l'afirmació o l'anàlisi: amagar o mostrar (amb motiu), esborrar (dret de supressió: esborra les afirmacions, els
  veredictes i les evidències de l'anàlisi), canviar o treure el parlant, fer canònica, fer pública o privada.
- Tot el que fa l'administrador queda registrat (qui no cal: només hi ha un administrador; sí què i quan) en un camp d'historial
  de l'avís o de l'anàlisi.

### 5.6 Retenció

`compliance/retention.py`: la purga de 30 dies **exclou** les anàlisis públiques i tot el que en penja (`ValidationClaimRef`, `Claim`,
`Verdict`, `Evidence` i el `TextSegment` ja buidat). Les privades es continuen purgant igual. Els `ErrorReport` resolts
s'esborren passat un any; els comentaris no s'exporten enlloc. S'actualitza la documentació RGPD (registre, DPIA, retenció,
drets) i l'ADR nou **0018 — Arxiu públic i reaprofitament**.

### 5.7 Web (estil nou i senzill)

- **Menú:** s'hi afegeix **Arxiu** (la reorganització completa del menú és el projecte de la web simplificada).
- **`/arxiu`:** cercador gran i filtres en desplegables (Persona, Veredicte, Mitjà, Data). Llista de targetes:

```
🔴 Enganyós   «L'atur és del 25 %»
   Joan Serra · Debat TV3 · ▶ 0:40           Dada oficial (INE, EPA 3T 2026): 10,9 %
   verificació automàtica · ▸ Com ho sabem? · ⚑ Avisa d'un error
```
  Colors i icona per veredicte, sempre amb text (no només color): Verdader 🟢, Dada imprecisa 🟡, Falta context 🔵,
  Enganyós 🔴, No verificable ⚪. «Com ho sabem?» desplega la regla, la sèrie oficial, l'enllaç i la data de consulta.
  «Avisa d'un error» obre un formulari curt (motiu + comentari opcional).
- **Validador:** en escriure un enllaç, el banner de reaprofitament (§5.3). L'informe d'una anàlisi pública porta «Publicada a
  l'arxiu · verificació automàtica» i, als vídeos, l'avís de procedència.
- **Administració:** una pàgina «Avisos» (visible només amb el token d'administrador) amb els avisos i les accions de §5.5.
- Avís legal fix a l'arxiu: «Verificació automàtica amb dades oficials. Pot contenir errors: cada afirmació enllaça la font
  original i la dada oficial. Si en veus un, avisa'ns.»

### 5.8 Proves

- Backend: normalització d'URL (taula de casos), §5.1 per a cada tipus de font, reaprofitament (troba / no troba / privada
  si ja n'hi ha una de canònica), procedència `dada` vs `usuari` (sha256), tornar a contrastar (canvia / no canvia / connector
  caigut), cerca i filtres, avisos (un sol avís no amaga; 3 persones diferents sí; la mateixa persona 3 vegades no), accions
  d'administrador (requereixen token), retenció (públiques es conserven, privades es purguen), migració de dades existents.
- E2E (demo): analitzar un vídeo → apareix a `/arxiu` → tornar a posar l'enllaç mostra «ja analitzat» → avisar d'un error.

## 6. Decidit per l'usuari
- Obert al públic, monetitzable i a 0 € al mes; migració futura a Oracle + Cloudflare; botó del navegador per a YouTube.
- Opció A ara, B després.
- Publicació automàtica amb «verificació automàtica» i «Avisa d'un error» revisat per l'usuari.

## 7. Decisions preses pel disseny (revisables)
- Els vídeos es publiquen encara que la transcripció l'aporti un visitant, amb l'avís de procedència; el text enganxat no es publica sol.
- La primera anàlisi pública d'una font és la canònica i cap visitant la pot substituir.
- 3 avisos de persones diferents amaguen una afirmació fins a la revisió.
- Tornar a contrastar les xifres passats 30 dies, només a partir dels camps extrets.
- Conservació indefinida de les anàlisis públiques, amb supressió a petició.

## 8. Queda a criteri de qui ho construeixi
- Noms exactes de funcions i fitxers (proposta: `modules/archive/{keys,service,api,reports}.py`), la paginació i l'ordre per rellevància de FTS5.
- Tornar a jutjar: el nucli ja exposa `matcher.match_indicator(slots, catalog)` i `verdict_engine.judge_series(...)`
  (i `judge_norm` per a normes); es criden des de `modules/archive/` amb els `Claim.slots` desats, sense tocar `pipeline/`.
  Si calgués una funció nova al nucli, s'ha de justificar i acompanyar d'un test de regressió (regla 1).
- En mode demo, els identificadors de vídeo de demo (`demo-atur-01`) funcionen igual que un `video_id` real.
- El matís de context de la IA local (ADR 0017) que arriba després de crear l'anàlisi s'aplica igual a l'anàlisi canònica.
- Les anàlisis públiques també s'exporten (json/csv/md) sense clau; les privades continuen demanant-la en remot.
- Disseny visual concret de les targetes dins de l'estil existent (Tailwind).
