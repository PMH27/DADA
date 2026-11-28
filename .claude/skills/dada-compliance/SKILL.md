---
name: dada-compliance
description: Requisits de compliment RGPD i AI Act (art. 50) de DADA i com mantenir-los quan es toca la capa d'IA, l'emmagatzematge de dades, la retenció, la classificació de mitjans o es crea una font/funcionalitat nova (Fase 2/3). Usa-la abans de modificar backend/src/dada/ai/, compliance/, models de domini, config/outlets/ o docs/rgpd i docs/ai-act.
---

# Compliment RGPD i AI Act (DADA)

> Orientació tècnica, no assessorament jurídic.

## RGPD
- Només **dades públiques de persones amb rellevància pública** (interès legítim / finalitat periodística, art. 85).
- **Minimització:** de les notícies només es desa titular, entradeta, URL, data i mitjà (regla d'or 5). Mai el cos sencer;
  mai es salten murs de pagament; sempre enllaç a l'original.
- **Retenció configurable amb purga** (`compliance/retention.py`, diària 03:30 UTC): `RETENTION_DAYS` (titulars, 90),
  `SEGMENT_RETENTION_DAYS` (segments/afirmacions/veredictes, 30), `AI_LOG_RETENTION_DAYS` (registre d'IA, 365).
  Declaracions i votacions d'actors públics no es purguen; s'esborren a mà (`scripts/delete_actor.py SLUG --yes`).
  Una migració que reconstrueixi `statement` ha de recrear els triggers FTS5.
- Sense analítica de tercers; tot en local. Cap dada personal de lectors.
- Tota font o tractament nou (F2: URLs i vídeos; F3: àudio) → actualitza `docs/rgpd/registre-activitats-tractament.md`
  i `docs/rgpd/dpia-lleugera.md`. L'àudio en temps real és un tractament nou: cal DPIA abans d'implementar-lo.

## AI Act (risc limitat, transparència art. 50)
- Etiqueta **«assistit per IA»** a la UI per a tot el que n'hagi passat; `ai_assisted` només és `true` quan hi ha intervingut
  un LLM en aquella sortida concreta (el RulesProvider no compta).
- Cada sortida d'IA es registra a `ai_decision_log` (proveïdor, model, versió del prompt, entrada, sortida, data),
  exportable a CSV/JSON (`compliance/api.py`).
- **Supervisió humana:** contradiccions de l'Hemeroteca → sempre «possible contradicció — pendent de revisió humana».
- **Classificació de mitjans (ADR 0016, 2026-11-29):** el producte fa servir la classificació **automàtica** quan ≥ 2 fonts coincideixen
  (audiència CEO, IA local sobre titulars, Wikidata, lèxic); canvis ≥ 1 punt es retenen fins a confirmació humana; etiqueta «classificació
  automàtica» i fonts visibles. El YAML humà és referència i reserva. Abans (ADR 0014):
- **Proposta per regles** amb proves (`modules/press/proposals.py`,
  sempre «proposta automàtica — pendent de revisió humana», mai escrita al YAML ni a l'estat). Valors justificats (`justificacio`, `fonts[]`), estat `provisional` →
  `revisat` només amb `revisat_el` + `revisor` humans; canvis a `outlet_classification_history`
  (`docs/methodology-spectrum.md`, ADR 0005). Una IA mai no marca un mitjà com a `revisat`.
- Proveïdors remots (`openai_compatible`, `anthropic`) són opt-in i la pàgina Transparència n'avisa.
- **IA local (ADR 0017):** feines a l'ordinador (Ollama); només rebaixa «Verdader» → «Falta context» amb cita literal; registre
  d'IA amb `provider=ollama-local` i entrada redactada; context ≤ 24 h.
- Nou proveïdor, font o funcionalitat → revisa `docs/ai-act/registre-de-riscos.md` i `docs/ai-act/model-card.md`.

## Comprovació
`backend\.venv\Scripts\python -m pytest backend/tests/test_compliance.py -q`
