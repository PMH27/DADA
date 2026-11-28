# ADR 0014 — Proposta automàtica de classificació de mitjans (sempre pendent de revisió humana)

**Estat:** acceptat (2026-11-28) · amplia l'ADR 0005 (classificació humana), no la substitueix.

## Context
L'usuari vol un sistema automàtic que ajudi a classificar els mitjans, però la decisió ideològica ha de ser humana (ADR 0005,
AI Act art. 14: supervisió humana; i honestedat metodològica: una màquina que «diu» el biaix d'un mitjà seria una opinió disfressada).

## Decisió
DADA calcula una **proposta** per a cada mitjà i eix, que es mostra al costat del valor humà amb totes les proves i l'etiqueta
**«proposta automàtica — pendent de revisió humana»**. La proposta **mai** s'escriu a `config/outlets/*.yaml`, mai canvia `estat`,
`revisat_el` ni `revisor`, i no genera entrades a `outlet_classification_history` (un test ho vigila).

Dues famílies de senyals, independents (`modules/press/proposals.py`, `config/classification_signals.yaml`):

1. **Wikidata.** L'element de cada mitjà (camp `wikidata` del YAML; 18 de 20 trobats pel lloc web oficial P856 el 2026-11-28; Ara i
   Crónica Global no hi tenen element amb el web): P1387 (alineació política) i P1142 (ideologia) → valor per eix segons una taula de QID
   verificats; P127/P749 (propietaris) → es comparen amb `propietat.grup`. En live: 2 peticions per a tots els mitjans, memòria cau d'un
   dia i còpia caducada si Wikidata falla (429 inclòs); en demo, una instantània real versionada (`data/fixtures/wikidata/outlets.json`).
2. **Text de DADA.** Expressions marcades políticament (lèxic editable, cada terme amb el motiu) als **titulars i entradetes** desats
   dels darrers 90 dies (mai el cos). Cada terme compta un cop per article; puntuació `(pos − neg) / (pos + neg + 4)` × 3, arrodonida
   de manera simètrica; sense proposta per sota de 5 coincidències.

**Combinació:** mitjana ponderada (0,5/0,5). Confiança: la del text (5/20/50 coincidències), un nivell més si Wikidata hi coincideix
(±1), «baixa» si discrepen o si només hi ha Wikidata. **«Revisa-ho»** si la proposta s'allunya ≥ 2 punts del valor humà.

**Full de revisió:** `GET /api/outlet-proposals/export?format=md|csv` (i a la pantalla Mitjans): valor humà, proposta, confiança,
proves i propietat, perquè la persona decideixi i editi el YAML amb `justificacio`, `fonts`, `revisat_el` i `revisor`.

## Per què no un LLM
Un model generatiu donaria una «opinió» no reproduïble i difícil d'auditar. Aquí tot és determinista, explicable (cada coincidència
porta el titular i l'enllaç a l'original) i editable. No passa per `AIProvider` ni pel registre d'IA; la UI diu «per regles · sense IA generativa».

## Límits (es mostren a la UI i al full)
- Wikidata és col·laborativa i irregular: només 8 dels 18 mitjans hi tenen alineació o ideologia; «liberalisme» és ambigu a Espanya.
- El lèxic és curt i pot comptar una cita del costat contrari; un mitjà en català i un en castellà fan servir termes diferents
  (per això hi ha variants en les dues llengües). Amb les fixtures sintètiques de la demo gairebé no hi ha coincidències.
- No hi ha cap senyal per a la **fiabilitat** factual: continua «no avaluada».

## Conseqüències
- `OutletConfig.wikidata` (opcional, `^Q\d+$`), fora del `content_hash`: afegir-lo no crea historial.
- Endpoints de només lectura `/api/outlet-proposals[/{slug}|/export]`, amb límit de peticions propi en remot.
