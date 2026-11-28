# DADA com a «Ground News en català» amb IA — recerca i proposta (28-11-2026)

## 1. Què fa Ground News (i què en tenim)

| Funció de Ground News | Què és | DADA avui |
|---|---|---|
| **Agrupació d'una mateixa notícia** de molts mitjans | Una «story» amb tots els articles | ✅ Temes (TF-IDF + sinònims ca/es), finestra de 72 h |
| **Distribució del biaix** de la cobertura | Quants mitjans d'esquerra/centre/dreta la cobreixen | ✅ Cobertura per bandes, **dos eixos** (esquerra–dreta i centralisme–sobiranisme: Ground no en té cap equivalent) |
| **Blindspot** | Notícies que només cobreix un costat | ✅ Blindspot Radar |
| **Factualitat i propietat** dels mitjans | Puntuacions de tercers (AllSides, Ad Fontes, MBFC) | ⚠️ Propietat revisada per persones (8/20 verificada); sense factualitat |
| **Resum per IA** de cada story | Resum neutral un cop hi ha prou articles | ❌ (el validador fa resum extractiu, els temes no) |
| **My News Bias** | Tauler de la «dieta» informativa de l'usuari | ❌ |
| **Local / mapa** | Notícies per territori | ❌ |
| Extensió de navegador, newsletter «Blindspot» | Distribució | ⚠️ Bookmarklet de captura |

**El que DADA ja té i Ground News no:** verificació de xifres contra fonts oficials amb un motor determinista (veredicte amb cita, URL
i valor oficial), hemeroteca de declaracions amb contradiccions sota revisió humana, termòmetre de framing amb desglossament visible,
eix nacional i transparència AI Act. **És la diferenciació**: Ground News diu *qui* cobreix una notícia; DADA pot dir també *si les dades són certes*.

**Crítiques a Ground News que convé evitar:** les puntuacions de biaix són de tercers, sense metodologia pròpia i amb disputes de
llicència ([CJR](https://www.cjr.org/analysis/the-business-of-balance-ground-news.php)); «blindspot» pot suggerir ocultació quan és
una tria editorial legítima; equidistància falsa ([crítica](https://scoott-blog.pages.dev/posts/2024/01/ground)). DADA ja hi respon:
classificació humana auditable amb fonts i l'avís «absència al RSS no implica absència de cobertura».

## 2. Lliçons de la primera prova real (28-11-2026)
- **19/19 feeds i Público** funcionen: 1.353 titulars en una passada; agrupació en ~3 s.
- **Les sèries oficials es congelen** sense avís (EPA i IPC de l'INE): ja corregit i protegit (`check_fresh`).
- **La majoria d'afirmacions polítiques reals queden fora d'abast** (renda real, PIB, immigració, habitatge, pensions): cal ampliar indicadors (§4.1).
- **Errors del nucli** (no tocats per la regla d'or 1, pendents de decisió):
  1. «octubre de 2026» s'extreu com a any → «Falta context» (hauria de ser mes).
  2. «des de febrer de 2023» es pren com a període de l'afirmació.
  3. «La renda real… un 10 % per sobre de la inflació» es compara amb l'IPC → «Enganyós»; hauria de ser «No verificable».

## 3. Principis (no negociables) aplicats a la IA nova
La IA **classifica, extreu, agrupa i resumeix amb cites**; **mai** produeix una xifra oficial ni un veredicte. Tot el que passa per un
LLM porta «assistit per IA» i queda a `ai_decision_log`. De les notícies només hi ha titular i entradeta (drets d'autor), així que tota
funció es construeix sobre això, sobre declaracions públiques i sobre fonts oficials.

## 4. Propostes, per prioritat

### 4.1 Més abast al verificador (impacte alt, risc baix) — sense IA
Els debats reals parlen de: **PIB i creixement** (INE CNTR), **salari mínim i salaris** (INE EES/ETCL), **habitatge** (preus de lloguer
INCASÒL/Idescat, índex de preus d'habitatge INE), **immigració i població estrangera** (ECP per nacionalitat), **pensions** (Seguretat Social),
**afiliació** (Seguretat Social), **dèficit i deute per CCAA** (BdE), **llistes d'espera** (Salut). Cada un amb la skill de connectors.

### 4.2 Reutilitzar verificacions existents (impacte alt) — IA per aparellar afirmacions
Importar les verificacions publicades en format **ClaimReview** (Verificat, Maldita, Newtral; via l'API Fact Check Tools de Google)
i aparellar-hi les afirmacions noves amb **embeddings multilingües**. És el que fa [Full Fact AI](https://fullfact.org/ai/) (claim matching
sobre mitjans monitorats, 40 organitzacions). DADA mostraria «Aquesta afirmació ja l'ha verificada Verificat: Fals» amb enllaç, sense
inventar res. Ideal per a la Fase 3 (debats en directe).

### 4.3 Temes més bons (impacte alt) — embeddings
Substituir o complementar TF-IDF amb **embeddings multilingües** (ca/es al mateix espai): menys dependència de sinònims manuals i
millor agrupació entre mitjans en català i en castellà. Opció local (model obert petit) o via proveïdor; calibrar amb la mateixa eina de reagrupació.

### 4.4 Pàgina de tema «a la Ground News» (impacte alt, risc mitjà)
- **Línia de temps**: qui ho publica primer i com evoluciona la cobertura (ja tenim dates).
- **Resum de punts d'acord i desacord**: només a partir de titulars i entradetes, **cada frase amb els mitjans que la sostenen**
  (resum extractiu o LLM amb cites obligatòries i validació literal, com ja fa `ai/llm.py`). Etiqueta «assistit per IA».
- **Comparador de titulars**: el mateix fet vist per cada banda, amb el framing al costat (ja el calculem).
- **Veus citades** per banda (ja tenim actors citats).

### 4.5 Assistent de recerca sobre l'hemeroteca (impacte mitjà)
Preguntes en llenguatge natural («què han dit els partits sobre l'habitatge aquest mes?») resoltes per **recuperació + resposta amb cites**
només sobre titulars, entradetes i declaracions desades. Si no hi ha font, «no ho sé». Cap xifra que no vingui d'un connector.

### 4.6 «La meva dieta informativa» (impacte mitjà, privacitat delicada)
Com *My News Bias*, però **només al navegador** (localStorage), sense compte ni servidor: quins mitjans i bandes llegeixes i què et perds.

### 4.7 Català i proximitat
- **Mitjans comarcals i locals** (Ground News té pestanya local): ampliar el catàleg amb fonts comarcals revisades per persones.
- **Models en català**: Salamandra (BSC/AINA) per a tasques de classificació en local; avaluar-los amb proves en català ([informe Salamandra](https://arxiv.org/abs/2502.08489)).
- Col·laboració amb **Verificat** (verificador en català): font ClaimReview i validació metodològica.

### 4.8 Fase 3 (debats en directe)
Transcripció local (Whisper/faster-whisper, amb `guardian`), detecció d'afirmacions en temps real amb el nucli actual, i 4.2
(«ja verificada») com a primera capa: és el que dona valor en directe.

## 5. Ordre recomanat
1. **4.1** (3–5 indicadors nous) + corregir els 3 errors del nucli (cal la teva decisió sobre la regla d'or 1).
2. **4.4** línia de temps i comparador de titulars (sense IA) → **4.3** embeddings.
3. **4.2** ClaimReview + aparellament → base per a la **Fase 3**.
4. **4.4** resum amb cites, **4.5** assistent, **4.6** dieta informativa.

## Fonts
[Ground News (Viquipèdia)](https://en.wikipedia.org/wiki/Ground_News) · [Ressenya 2026](https://www.stationx.net/ground-news-review/) ·
[Ground News: puntuacions de biaix](https://ground.news/about-bias-ratings) · [CJR: «The business of balance»](https://www.cjr.org/analysis/the-business-of-balance-ground-news.php) ·
[Ground News: My News Bias / local](https://digitaltrends.com/news/ground-news-app-media-bias) · [Full Fact AI](https://fullfact.org/ai/) ·
[Nieman Lab sobre Full Fact (2026)](https://niemanlab.org/2026/06/full-fact-is-battling-ai-generated-elections-content-with-ai-tools-of-its-own) ·
[CLEF CheckThat! 2026](https://arxiv.org/pdf/2602.09516) (verificació de xifres amb LLM: més difícil que la no numèrica) ·
[Detecció de framing amb LLM (LREC 2026)](http://www.lrec-conf.org/proceedings/lrec2026/workshops/politicalnlp/pdf/2026.politicalnlp-1.2.pdf) ·
[Salamandra](https://arxiv.org/abs/2502.08489) · [3Cat: IA en català](https://www.3cat.cat/3catinfo/quina-es-la-millor-ia-en-catala-i-com-tenir-ne-una-de-privada-a-casa/noticia-amp/3417589/)
