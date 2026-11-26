# Fitxa del sistema d'IA (model card) — DADA

> Orientació tècnica de transparència (Reglament (UE) 2024/1689, AI Act, art. 50). No és assessorament jurídic.

## Resum
DADA és una eina local d'anàlisi mediàtica i verificació factual. Usa IA només per **classificar frases** (factual/opinió), **extreure camps estructurats**
d'una afirmació i, opcionalment, valorar la relació entre dues declaracions. No genera contingut informatiu, xifres oficials ni veredictes.

## Components
| Component | Tècnica | Entrada | Sortida | Model |
|---|---|---|---|---|
| Classificació d'afirmacions | regles ca/es (per defecte) o LLM | frase | factual/opinió/indeterminat + confiança | `dada-rules` o el configurat |
| Extracció de camps | regles o LLM (validat contra el text) | afirmació | mètrica, territori, període, valor, unitat | idem |
| Termòmetre de framing | **sempre regles** | titular | puntuació 0–100 amb desglossament | `dada-rules` |
| Clustering | TF-IDF (scikit-learn) | titulars | temes | no és IA generativa |
| Relació entre declaracions | regles heurístiques (o LLM) | dues declaracions | contradictòria/consistent/no relacionada | idem |
| Veredicte | **motor de regles** | camps + dada oficial | etiqueta + justificació | no usa IA |
| Resum del Validador | **extractiu** (TextRank: TF-IDF + PageRank) | paràgrafs o transcripció | ≤ 3 frases literals | no és IA generativa |
| Atribució d'orador (Validador) | regles: nom complet + verb de citació | frase | actor de l'Hemeroteca o cap | no usa IA |

## Proveïdors configurables (`AI_PROVIDER`)
`rules` (per defecte, sense xarxa) · `ollama` (local) · `openai_compatible` (tercer) · `anthropic` (tercer). Amb proveïdors remots, el text enviat surt de la màquina.

## Ús previst i limitacions
Ús previst: suport a periodistes i ciutadania per contrastar afirmacions amb fonts oficials. **No** és un sistema d'alt risc (no avalua persones per accedir a
drets, feina, crèdit, etc.). Limitacions: lèxics finits; ironia i context poden confondre'l; només cobreix els indicadors del catàleg; la detecció de
contradiccions és heurística. Tota la sortida amb poca confiança o assistida per IA es marca «cal revisió humana».

## Transparència a la interfície
Etiqueta «regles · sense IA generativa» o «assistit per IA · {proveïdor}» a framing, veredicts, contradiccions i informes del Validador (el resum hi porta «resum extractiu per regles (TextRank) — sense IA»); pàgina **Transparència** amb proveïdor,
model, versió del prompt, metodologia i límits; registre `ai_decision_log` exportable (CSV/JSON).

## Registre i traçabilitat
Cada sortida d'IA es desa amb data, proveïdor, model, versió del prompt, entrada i sortida (`/api/compliance/ai-decisions`). Retenció: 365 dies (configurable).
