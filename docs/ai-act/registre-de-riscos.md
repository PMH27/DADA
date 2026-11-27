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

| 13 | Validador: una URL maliciosa fa que DADA connecti amb la xarxa interna (SSRF) o desobeeixi el mitjà | Baixa | Alt | Només http/https als ports 80/443; totes les IP resoltes han de ser públiques; redireccions només al mateix host i amb `robots.txt`; sense reintents davant 401/403/406/429/503; Crawl-delay ≥ 3 s; 2 MB màxim; UA honest (ADR 0010). Risc residual: DNS rebinding entre resolució i connexió | Mitigat/parcial |
| 14 | Validador: el text de tercers (drets d'autor) queda desat o surt a un proveïdor remot | Mitjana | Alt | `_scrub` buida el cos després de cada tros (també si falla); registre d'IA amb longitud + sha256; només `rules`/`ollama` tret que `VALIDATOR_ALLOW_REMOTE_LLM=true`; exportació sense el cos. Risc residual: si el procés mor enmig d'una petició, el cos d'un tros pot quedar a la BD fins a la purga diària | Mitigat/parcial |
| 15 | Validador: atribuir una frase a la persona equivocada o presentar una candidata com a contradicció provada | Mitjana | Alt | Heurística de nom complet + verb de citació, etiquetada «atribuït pel text»; l'orador es pot indicar a mà; candidates sempre «possible contradicció — pendent de revisió humana», sense crear cap `Contradiction`; avís a la UI i a l'exportació | Mitigat/parcial |
| 16 | Validador: l'endpoint local el dispara un altre web (CSRF / DNS rebinding) i fa peticions de xarxa en nom de la persona | Baixa | Mitjà | `Host` local + `X-DADA-Client: validator` (no «simple», cal preflight CORS que no es concedeix) + `Origin` validat + esquemes `extra="forbid"`. Risc residual: els GET (informes, exportació) no passen per la guarda, com la resta de l'API | Mitigat/parcial |
| 17 | El resum extractiu o el veredicte es prenen per una opinió/valoració d'un model | Mitjana | Mitjà | Resum TextRank (frases literals, ≤ 3, etiquetat «sense IA»); veredicte del motor de regles amb font oficial; «assistit per IA» només si hi ha intervingut un LLM | Mitigat |

| 18 | Etiqueta «assistit per IA» incompleta: un LLM classifica frases que després es descarten i l'informe diu «sense IA» | Baixa | Mitjà | `ai_assisted` de l'informe és cert si qualsevol frase ha estat classificada per un LLM o si un LLM ha triat una candidata de l'Hemeroteca; test `test_report_is_ai_assisted_when_an_llm_classified_even_discarded_sentences` | Mitigat |
| 19 | Exposició pública sense autenticació ni rate limiting (proxy obert, enumeració d'informes) | Alta (si es desplega) | Alt | La beta és d'ús local; `docs/beta-tancament.md` llista els bloquejants (auth, guarda, SSRF des del núvol, rate limiting, backend persistent) | Obert (no desplegar) |

Revisió: cada vegada que s'afegeixi un proveïdor, una font o una funcionalitat (en especial F3).
