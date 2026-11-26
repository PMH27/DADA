# ADR 0008 — Sinònims, lematització i calibratge del clustering (100 % algorítmic)

**Estat:** acceptat · **Data:** 2026-11-26

**Decisió.** El diccionari ca/es que vivia al codi (`CROSSLANG`) passa a `config/synonyms.yaml`, editable i auditable, i s'hi afegeixen tres peces
deterministes (cap LLM): (1) **grups d'equivalència** (atur/desocupació/paro → «paro»; lloguer/alquiler; ibiza/eivissa…), (2) **regles de sufix** per
a plurals i derivats regulars (`core/synonyms.py`), (3) **temes d'afinitat** que afegeixen una etiqueta `#tema` al document de clustering
(lloguer i habitatge comparteixen senyal sense ser sinònims). El RulesProvider usa els grups amb `metrica` per detectar l'indicador d'una afirmació
(«desempleo», «salaris») i compara els marcadors factuals per forma canònica.

**Límits apresos amb dades reals (1.162 titulars, 18 feeds, BD temporal; script fora del repo):**
- Les etiquetes `#tema` **no compten** com a termes compartits (`min_shared_terms`): si hi comptessin, un sol terme comú ja fusionaria.
- Els temes han de ser **específics**. `eleccions` i `preus` van crear clústers de 67 i 41 titulars heterogenis i s'han tret; «vaga» no és d'un tema
  (una vaga de rodalies i una de metges són esdeveniments diferents).
- Formes ambigües fora dels grups: «ocupació» (feina / ocupació d'habitatges), «aturats»/«parados» (persones / trens aturats), «sou» (verb *ser*).
- Llindar de similitud: es manté **0,08** (0,09 → menys cobertura; 0,10 → 138 clústers multimitjà). Sense sinònims: 148 clústers / 663 titulars
  en clústers multimitjà; amb sinònims: 147 / 685 i clústers més purs entre llengües (docents/mestres/profesores; naufragio/naufragi d'Eivissa).
- Recalibrar quan canviïn els feeds. Els clústers de Black Friday (ofertes d'un sol mitjà) continuen sent grans: és soroll de contingut, no de llindar.

**Mitjans sense RSS públic** (`sense_rss` als YAML, revisat el 2026-11-26): Público (cap feed anunciat, `/rss` i variants 404) i El Periódico (el WAF
respon 406 a qualsevol client que no sigui un navegador, també a `/robots.txt`; no se suplanta). 3Cat té feed a `api.3cat.cat/noticies?_format=rss…`.
