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

## 4. Conclusió
Risc residual **baix** amb la configuració per defecte (tot local, `rules`). Amb proveïdors remots o contingut de tercers (F2/F3) cal revisar contractes de
encarregat, bases jurídiques i, si escau, ampliar aquesta avaluació.
