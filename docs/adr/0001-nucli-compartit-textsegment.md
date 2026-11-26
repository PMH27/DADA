# ADR 0001 — Nucli compartit basat en `TextSegment`

**Estat:** acceptat · **Data:** 2026-11-26

**Context.** DADA ha de verificar afirmacions que arriben de fonts molt diferents (titulars RSS, text enganxat, notícies i vídeos
per URL, àudio en directe) i s'ha de construir en tres fases sense refer el nucli.

**Decisió.** Tota entrada es converteix en un `TextSegment` i passa pel mateix flux: segmentar → detectar afirmacions → extreure camps →
relacionar amb un indicador oficial → consultar la font → veredicte. Les fases noves només afegeixen *fonts de segments* (`SegmentSource`)
i vistes; `pipeline/` no es modifica.

**Conseqüències.** (+) Un sol lloc per a la lògica de verificació i per a l'auditoria. (+) F2/F3 reutilitzen tests i configuració.
(−) El `TextSegment` ha de servir per a casos molt diferents (un fragment d'àudio de 5 s i un article): per això es limita a 1.500 caràcters
i es parteix el text llarg.
