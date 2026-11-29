# ADR 0018 — Cercador de posicionament dels mitjans i web reduïda

- Estat: acceptat (2026-11-29)
- Disseny: `docs/superpowers/specs/2026-11-29-cercador-posicionament-design.md` · Pla: `docs/superpowers/plans/2026-11-29-cercador-posicionament.md`

## Context
La web pública es concentra en la premsa: **Titulars, Temes, Mitjans** i un **Cercador** nou. La resta de pantalles queda fora del
menú (continuen funcionant per URL). Al Cercador, la persona escriu un tema i veu, per a cada mitjà, **des de quin angle** l'explica i
**on cau als eixos** esquerra–dreta i centralisme–sobiranisme quan en parla. Requisits: 0 € al mes, resposta en segons.

## Decisió
1. **Anàlisi precalculada de cada titular** (`ArticleAngle`): angle per regles a l'instant (`config/angles.yaml`, motor de
   `focus.py`); la IA en segon pla hi afegeix l'angle refinat, els eixos (−3..+3) i una **cita literal** (prompt `angle-v1`).
2. **Motors**: Groq (API compatible amb OpenAI, pla gratuït, `ANGLE_AI_*`, separat d'`AI_PROVIDER`), o la cua del treballador
   (Ollama, ADR 0017) si no hi ha clau, o només regles. Pressupost diari i per minut comptat al `ai_decision_log`.
3. **Cerca**: FTS5 sobre `article` + sinònims ca/es + ampliació per IA (≤ 8 termes, cau 7 dies, es poden treure). Agregació per mitjà:
   angles en %, mitjana dels eixos (arrodonida a 0,5) amb **≥ 3 titulars** analitzats per la IA, classificació general a part.
4. **Mai «biaix del mitjà»**: l'avís diu que és com en parlen *aquests titulars*, aproximat, i cada posició porta el titular que la justifica.

## Alternatives
- Calcular la IA en el moment de la cerca: 5–20 s per cerca i els límits gratuïts no aguanten el públic.
- Només regles: els eixos no es poden fer bé amb llistes de paraules.

## Conseqüències
- Els titulars nous tarden uns minuts a tenir eixos («IA pendent»); el fons dels 90 dies es processa a poc a poc.
- Dependència d'un pla gratuït de tercers (Groq): pot canviar; recanvi amb Ollama. Cal comprovar-ne les condicions d'ús comercial
  abans de monetitzar. Groq només rep titulars i entradetes públics (cap dada personal de visitants).
- En demo, l'anàlisi d'IA és una fixture sintètica (`data/fixtures/angles/demo.json`) i cap tema arriba a 3 titulars per mitjà:
  el mapa mostra l'avís explicatiu.
