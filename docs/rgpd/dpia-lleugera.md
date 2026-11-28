# Avaluació d'impacte lleugera (DPIA) — DADA

> Cribratge tècnic previ. Si el tractament canvia (F3: àudio en directe; F2: contingut de tercers), s'ha de repetir. No és assessorament jurídic.

## 1. Descripció
Eina local que ingereix titulars públics, verifica afirmacions amb fonts oficials i manté una hemeroteca de declaracions públiques d'actors polítics.

## 2. Necessitat i proporcionalitat
- **Minimització:** dels mitjans només es desa titular, entradeta (màx. 400 car.), URL i data; mai el cos de la notícia.
- **Actors:** només persones amb rellevància pública i només declaracions/votacions públiques amb font.
- **Textos de l'usuari:** es desen 30 dies per poder mostrar el detall d'evidència i s'esborren automàticament.
- **Sense seguiment:** no hi ha comptes, cookies de tercers ni analítica.

## 3. Riscos per als drets i llibertats
| Risc | Mesura |
|---|---|
| Atribuir contradiccions incorrectes a una persona | Revisió humana obligatòria; avís a la UI; no s'afirma automàticament |
| Perfilatge | No es combinen fonts per inferir dades sensibles; sense dades de lectors |
| Dades personals en textos enganxats | Avís a la UI, retenció de 30 dies, execució local |
| Enviament a proveïdors remots | Opt-in; avís a Transparència; preferència per `rules`/`ollama` locals |
| Exactitud | Fonts primàries, cites, data de consulta, confiança i revisió humana |
| Contingut de tercers al Validador (F2) | No es desa el cos de la notícia/transcripció; només afirmacions verificables, veredictes i un resum de ≤ 3 frases; retenció de 30 dies; descàrrega segura (SSRF, `robots.txt`); proveïdors remots bloquejats per defecte (`VALIDATOR_ALLOW_REMOTE_LLM`) |
| Atribuir una frase a una persona pel nom (orador) | Heurística visible com a «atribuït pel text»; es pot indicar o corregir a mà; les contradiccions són candidates «pendent de revisió humana» i no s'afegeixen soles a l'Hemeroteca |

## 4. Conclusió
Risc residual **baix** amb la configuració per defecte (tot local, `rules`). Amb proveïdors remots o contingut de tercers (F2/F3) cal revisar contractes de
encarregat, bases jurídiques i, si escau, ampliar aquesta avaluació.

## Addenda (2026-11-29): transcripció automàtica (ADR 0015)
| Risc | Mesura |
|---|---|
| L'àudio conté veus de persones sense rellevància pública (públic, entrevistats anònims) | Ús previst: debats i declaracions públiques; avís a la UI; no es desa l'àudio; text 24 h |
| Transferència a un encarregat (Speechmatics) | Regió EU1, Regne Unit amb decisió d'adequació, DPA del proveïdor, esborrat de la feina en acabar |
| Algú aliè fa servir el servidor per transcriure (cost, abús) | En remot, token d'administració per crear i consultar feines; límit de peticions; mida màxima de pujada |
| Robatori del token del treballador | Token separat de l'admin (no dona permisos d'administració); només pot agafar feines d'enllaç i retornar-ne el text |
