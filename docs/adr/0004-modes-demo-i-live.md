# ADR 0004 — Modes `demo` i `live` amb fixtures

**Estat:** acceptat · **Data:** 2026-11-26

**Decisió.** `DADA_MODE=demo` (per defecte) fa servir fixtures locals (`data/fixtures/`): 60 titulars sintètics, 5 actors i votacions sintètics, dades
oficials **simulades** i dos registres reals de normativa. Totes les pantalles funcionen fora de línia. `DADA_MODE=live` fa servir RSS i APIs reals.

**Garanties d'honestedat.** Tot el que és sintètic es marca a la UI («sintètic», «simulada», banner «DEMO»); els titulars sintètics no s'atribueixen
mai com a reals. A cada arrencada de la demo es reajusten les dates sintètiques perquè la finestra de 72 h no les deixi enrere.
Els indicadors sense endpoint real verificat (`live: false`) només funcionen en demo.

**Conseqüències.** (+) Proves i demostracions sense dependre d'APIs. (−) Els resultats de la demo no són dades reals ni tenen valor informatiu.
