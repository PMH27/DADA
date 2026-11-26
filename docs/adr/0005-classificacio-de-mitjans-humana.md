# ADR 0005 — La classificació dels mitjans és humana, justificada i provisional

**Estat:** acceptat · **Data:** 2026-11-26

**Decisió.** L'espectre (esquerra–dreta, centralisme–sobiranisme, fiabilitat) es defineix a `config/outlets/*.yaml` amb justificació i fonts per valor,
estat (`provisional`/`revisat`), revisor i data. Cap IA classifica mitjans. Cada canvi queda a `outlet_classification_history`.
La fiabilitat queda «no avaluada» fins que hi hagi una font externa verificable. Els 20 mitjans inicials són **provisionals** i es revisaran a mà
un cop tancada la Fase 1.

**Motiu.** Transparència i auditabilitat (AI Act) i evitar donar un aspecte objectiu a valoracions que són editorials.
**Conseqüència.** Els resultats que en depenen (Blindspot, comparatives) s'han de llegir com a pistes, no com a conclusions; la UI ho diu.
