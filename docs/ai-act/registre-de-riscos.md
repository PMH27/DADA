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
| 10 | Etiquetes d'enfocament preses com a veritat o com a biaix del mitjà | Mitjana | Mitjà | Dues capes separades; avís «aproximades» i límits a la UI; termes activats visibles; docs/ai-act/com-s-explica.md | Mitigat/parcial |
| 11 | Captura des del navegador: un web maliciós envia dades a l'endpoint local | Baixa | Mitjà | Capçalera `X-DADA-Client` + `Host` local + `Origin` validat + només dominis del catàleg + sense credencials a la URL + esquema sense cos (ADR 0009). Risc residual: un fragment `/captura#…` forjat pot mostrar un titular fals (la persona ha de desar-lo i la pàgina l'avisa) | Mitigat/parcial |
| 12 | Descobriment de portada que sobrecarrega o desobeeix un mitjà | Baixa | Mitjà | `robots.txt` (comodins, cost lineal), Crawl-delay ≥ 5 s persistit entre passades, UA honest, pressupost de 30 peticions per passada, pausa d'1 h i aturada davant 403/406/429/503, redireccions només al mateix host | Mitigat |

Revisió: cada vegada que s'afegeixi un proveïdor, una font o una funcionalitat (en especial F2 i F3).
