# Registre d'activitats de tractament (art. 30 RGPD) — DADA

> Plantilla tècnica. El responsable del tractament és qui executa DADA; adapteu-la a la vostra organització. No és assessorament jurídic.

| Camp | Valor |
|---|---|
| Finalitat | Anàlisi mediàtica i verificació factual (finalitat periodística i d'interès públic) |
| Base jurídica | Interès legítim (art. 6.1.f) i exercici de la llibertat d'expressió i d'informació (art. 85 RGPD / LOPDGDD) |
| Categories d'interessats | Persones amb rellevància pública (actors polítics); autors de textos que l'usuari enganxi |
| Categories de dades | Declaracions i votacions **públiques** amb data i font; textos enganxats (poden contenir dades personals accidentals) |
| Destinataris | Cap. Tot és local. Només amb `ollama` remot, `openai_compatible` o `anthropic` el text s'envia a aquest tercer |
| Transferències internacionals | Cap per defecte; possibles amb proveïdors remots (cal contracte i garanties) |
| Retenció | Titulars 90 d · textos enganxats i verificacions 30 d · registre d'IA 365 d · declaracions públiques fins a retirada (veure `retencio.md`) |
| Mesures de seguretat | Execució local; sense comptes ni analítica de tercers; BD amb permisos del sistema operatiu; xifratge de disc recomanat; `.env` fora del repositori |
| Drets | Accés, rectificació, supressió i oposició: esborrat manual d'actors/declaracions (veure `retencio.md`) |

## Addenda (2026-11-26): captura i descobriment de titulars

- **Captura des del navegador** (`POST /api/segments`) i **descobriment de portada** (només Público): només metadades públiques (titular, entradeta, URL, data
  i mitjà). No es desa el cos dels articles ni cap dada del lector; la captura la dispara la persona des de la pàgina que ja està veient.
- Els `TextSegment` de captura (`browser_capture`) segueixen la retenció de segments (30 d); els titulars, la dels titulars (90 d).
- Cap transferència a tercers: tot és local; les peticions de descobriment van només al mitjà i amb User-Agent identificable.
