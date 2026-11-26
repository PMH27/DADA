# Registre de riscos — AI Act (orientatiu)

Classificació provisional: **risc limitat** (obligacions de transparència, art. 50); no es troba entre els usos d'alt risc de l'annex III. Es revisarà si l'ús canvia
(p. ex. si s'usés per avaluar persones concretes o per decisions amb efectes jurídics).

| # | Risc | Probabilitat | Impacte | Mesura | Estat |
|---|---|---|---|---|---|
| 1 | Veredicte fals per xifra inventada | Mitjana (LLM) | Alt | Les xifres venen de connectors; motor de regles; validació dels camps contra el text | Mitigat |
| 2 | Falsa seguretat en classificar mitjans | Alta | Alt | Classificació humana, justificada i `provisional`; avisos a la UI; historial | Mitigat/parcial |
| 3 | Acusar algú de contradir-se sense fonament | Mitjana | Alt | Sempre «pendent de revisió humana»; no s'afirma automàticament; revisió registrada | Mitigat |
| 4 | Biaix dels lèxics de framing/opinió | Mitjana | Mitjà | Lèxics oberts i editables; desglossament visible; avís de limitacions | Parcial |
| 5 | Falsos «punts cecs» per feeds incomplets | Alta | Mitjà | Els mitjans sense dades no compten; avís explícit a la pàgina | Mitigat |
| 6 | Fuga de dades a un proveïdor remot | Baixa | Alt | Per defecte tot és local; proveïdors remots són opt-in; avís a Transparència | Mitigat |
| 7 | Dades de demo preses per reals | Mitjana | Alt | Etiquetes «sintètic/simulada», banner DEMO, fixtures amb `_nota` | Mitigat |
| 8 | Disponibilitat de fonts oficials | Mitjana | Baix | Memòria cau, còpia caducada marcada, «No verificable» amb motiu | Mitigat |
| 9 | Ús indegut per perfilar persones | Baixa | Alt | Només persones amb rellevància pública i declaracions públiques; sense dades personals de lectors | Parcial |

Revisió: cada vegada que s'afegeixi un proveïdor, una font o una funcionalitat (en especial F2 i F3).
