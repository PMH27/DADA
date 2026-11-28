# ADR 0016 — Classificació automàtica de mitjans (model Ground News adaptat)

**Estat:** acceptat (2026-11-29) per la persona responsable. **Substitueix parcialment l'ADR 0005**: els valors que fa servir el
producte poden ser automàtics; la classificació humana del YAML queda com a referència i reserva. Amplia l'ADR 0014 (propostes).

## Context
La persona no vol intervenir constantment. Ground News no classifica: fa la mitjana de tres agències externes (AllSides, Ad Fontes,
Media Bias/Fact Check), que gairebé no cobreixen mitjans catalans i tenen llicència. Se n'adopta el **model** (diverses fonts
independents, mitjana publicada), no les dades.

## Decisió
Quatre fonts per eix (−3..+3), calculades cada setmana (`modules/press/auto_classification.py`, dilluns 04:15 UTC):

| Font | Què mesura | Pes |
|---|---|---|
| **Audiència (CEO)** | Ideologia (`IDEOL_0_10`) i eix Espanya–Catalunya (`ESP_CAT_0_10`) mitjans, ponderats (`PONDERA`), de qui s'informa de política amb el mitjà (`INF_POL_PREMSA_DIARI`, `INF_POL_TV_CANAL`, `INF_POL_RADIO_EMISORA`) al Baròmetre d'Opinió Política presencial (dades obertes, 2024–2026, 16.000 respostes). Valor = (mitjana del mitjà − mitjana de la població) × 1,2; mínim 30 respostes. Es recalcula cada mes en live (≈ 300 MB en flux); instantània real a `data/fixtures/audience/ceo_bop.json`. | 0,4 |
| **IA local sobre titulars** | Per a temes que cobreixen ≥ 3 mitjans, el model local compara com titula cadascun (codis neutres M1, M2…, sense el nom) i en dona la inclinació amb una cita literal; mitjana de 90 dies, mínim 10 temes, ×2 perquè la comparació dins del tema dilueix cap a 0. | 0,3 |
| **Wikidata** | P1387/P1142 amb QID verificats (ADR 0014). | 0,15 |
| **Lèxic marcat** | Expressions marcades als titulars i entradetes (ADR 0014). | 0,15 |

**Publicació:** calen ≥ 2 fonts que coincideixin (diferència ≤ 1); valor = mitjana ponderada amb arrodoniment simètric. La primera
vegada es publica sola; un canvi ≥ 1 punt es **reté** fins que una persona el confirma (`POST /api/admin/outlet-classification/{slug}/{eix}/accept`,
token d'administració, botó «Confirma» a Mitjans). Sense prou fonts o amb fonts en desacord: avís i es manté el valor anterior o, si no
n'hi ha, el de la revisió humana. La cobertura per bandes i el Blindspot fan servir el valor **efectiu** (`effective_value`).

## Límits
- L'audiència és **a Catalunya**: per als mitjans estatals amb pocs lectors aquí (ABC, Público, La Razón) no hi ha prou respostes.
- Mesura **qui llegeix** el mitjà, no el contingut; per això no pot publicar sola (calen 2 fonts).
- La IA local depèn que l'ordinador de la persona estigui engegat; sense ella, molts mitjans es queden amb el valor humà.
- La **fiabilitat factual** continua sense valoració.

## AI Act
La classificació publicada porta «classificació automàtica» i les fonts; supervisió humana per excepció (avisos i confirmació).
Registre de riscos 25–26.
