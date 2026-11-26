# ADR 0002 — Veredictes deterministes i principi anti-al·lucinació

**Estat:** acceptat · **Data:** 2026-11-26

**Context.** Un LLM pot inventar xifres o justificar qualsevol veredicte amb seguretat aparent. En un verificador, això és inacceptable.

**Decisió.**
1. La IA només **classifica** frases (factual/opinió) i **extreu camps** (mètrica, territori, període, valor, unitat).
2. Les xifres oficials surten **sempre** dels connectors (INE, Idescat, Eurostat, Banc d'Espanya, BOE, DOGC).
3. El veredicte el calcula `pipeline/verdict_engine.py` amb regles i toleràncies de `config/verdict_rules.yaml` (taxes en punts percentuals;
   nivells en % relatiu; normes per data de disposició i vigència). Cap LLM hi intervé.
4. Els camps que extreu un LLM es validen contra el text (les afirmacions han de ser frases literals i els valors han d'aparèixer al text).
5. Si falta el període o el territori, una xifra certa es degrada a «Falta context»; si no hi ha sèrie o font, és «No verificable».
6. Cada veredicte duu confiança, comprovacions, regla aplicada i fonts; per sota de `review_below` es marca «cal revisió humana».

**Conseqüències.** (+) Reproduïble i auditable; fàcil de provar (tests de frontera). (−) Només cobreix els indicadors del catàleg;
la resta són «No verificables» (preferim callar a endevinar).
