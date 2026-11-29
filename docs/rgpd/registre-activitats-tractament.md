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

## Addenda (2026-11-27): desplegament remot (Railway + Vercel, ADR 0011) — PENDENT D'ACTUALITZAR PER LA PERSONA RESPONSABLE

El tractament deixa de ser «tot en local». Abans d'obrir el servei a altres persones cal completar aquest registre i la DPIA (`dpia-lleugera.md`): **responsable** i contacte; **encarregats**
(Railway per al backend i el volum, Vercel per al frontend; cada un amb la seva política i ubicació de dades); **transferències** fora de l'EEE possibles segons la regió del servei; **base jurídica** del text que
envien tercers; **informació als usuaris** (la UI ja avisa que el text surt cap al servidor i què es conserva); **drets** (l'esborrat manual encara és a `scripts/delete_actor.py`; per als informes, la purga de 30 d).
Mesures tècniques ja aplicades: només es conserven afirmacions verificables, veredictes i metadades públiques; el cos, les opinions i les frases > 300 caràcters no es desen; el registre d'IA conserva longitud + sha256;
registres d'accés desactivats; `secure_delete` i checkpoint del WAL després de la purga; accés als informes per clau; administració amb token. Aquest document no és assessorament jurídic.

## Addenda (2026-11-27): Validador de notícies (URL/text) i vídeos (transcripció)

- **Què entra:** una URL que indica la persona (DADA descarrega només aquella pàgina, respectant `robots.txt`, sense cookies ni compte), un text enganxat o una transcripció
  enganxada/pujada. És contingut de tercers amb drets d'autor i pot contenir dades personals accidentals.
- **Què es desa (retenció de segments, 30 d):** les afirmacions verificables (una frase literal cadascuna) amb veredicte, font oficial i segon; metadades públiques (títol, mitjà, URL o id de vídeo);
  un resum extractiu de ≤ 3 frases; l'orador (persona pública de l'Hemeroteca) si la persona l'indica o l'heurística el detecta. **No es desa** el cos de la notícia ni la transcripció
  (es buiden `TextSegment.text` i les frases no verificables després de cada tros, també si falla; el registre d'IA hi guarda només longitud + sha256).
- **Proveïdors remots:** amb `openai_compatible`/`anthropic` el text de tercers sortiria de la màquina; el validador usa `rules` tret que `VALIDATOR_ALLOW_REMOTE_LLM=true` (decisió explícita del responsable).
- **Destinataris / transferències:** cap per defecte. Els enllaços de temps obren YouTube en una pestanya nova a petició de la persona; DADA no carrega cap embed ni script de YouTube.
- **Drets:** una persona que trobi una afirmació seva a un informe pot demanar-ne l'esborrat (el termini de 30 d l'elimina igualment); les candidates de contradicció no són dades de l'Hemeroteca fins que una persona les afegeix.

## Addenda (2026-11-29): transcripció automàtica (ADR 0015) — PENDENT DE REVISAR PER LA PERSONA RESPONSABLE
- **Nou encarregat del tractament:** Speechmatics (Cantab Research Ltd, Regne Unit; país amb decisió d'adequació de la UE), processament a
  la regió **EU1**. Rep l'àudio o vídeo que la persona puja (normalment debats i declaracions públiques de persones amb rellevància pública).
  Cal acceptar-ne les condicions i l'acord d'encarregat (DPA) en crear el compte.
- **Minimització:** DADA no desa l'àudio (fitxer temporal esborrat en enviar-lo); la feina s'esborra a Speechmatics en acabar
  (`DELETE /v2/jobs/{id}`; si falla, Speechmatics l'esborra als 7 dies). El text de la transcripció es guarda **24 h** i després es buida;
  la feina, 7 dies. Només es desa el que és verificable (com a la resta del validador).
- **Ordinador de la persona (treballador):** els enllaços (YouTube…) els baixa i transcriu l'ordinador de la persona responsable; el servidor
  només hi envia l'enllaç i en rep el WebVTT. Token propi (`WORKER_TOKEN`), diferent del d'administració.
- **Accés:** en remot, crear i consultar feines exigeix el token d'administració.

## Addenda (2026-11-29): Cercador de posicionament (ADR 0018)

- **Dades tractades:** titulars i entradetes públics de mitjans (ja desats, regla 5) i les consultes del Cercador. Les consultes no
  es desen associades a cap persona: només la consulta normalitzada i els termes que n'ha proposat la IA (`SearchExpansion`, 7 dies),
  i el registre d'IA (365 dies) amb la consulta com a entrada.
- **Encarregat (opcional):** Groq, Inc. (EUA) si es configura `ANGLE_AI_API_KEY`: rep titulars i entradetes públics i el text de les
  consultes per ampliar-les. Cap dada de visitants (IP, identificadors). Abans de fer-lo servir en producció, revisar-ne les condicions
  (transferència internacional i ús comercial). Alternativa sense transferència: Ollama en un ordinador o servidor propi.
- **Retenció:** l'anàlisi de cada titular (`ArticleAngle`) s'esborra amb el titular (90 dies).
