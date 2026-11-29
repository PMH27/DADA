# Vista «Com s'explica» — límits i transparència (AI Act, art. 50 · orientatiu)

**Què és.** Dins de cada tema (clúster), una taula compara els titulars segons com exposen la informació. Hi ha **dues capes separades**, cadascuna amb
el seu origen visible a la UI:

| Capa | Origen | Columnes |
|---|---|---|
| Classificació del mitjà | **Valoració humana** revisada (`config/outlets/*.yaml`; revisor, data i fonts) | esquerra–dreta, nacional, estat |
| Anàlisi del text d'aquest titular | **Regles deterministes**, sense IA generativa (`ai_assisted = false`) | càrrega del llenguatge (framing), veus citades, enfocament |

L'anàlisi del text mai no modifica ni deriva la classificació del mitjà, i la classificació del mitjà no entra al càlcul del text. No es calcula cap «biaix
del mitjà» a partir dels seus titulars.

**Com es calcula.**
- *Càrrega del llenguatge*: el termòmetre de framing existent (`config/framing.yaml`), amb els termes que han puntuat.
- *Veus citades*: actors que el titular o l'entradeta atribueixen explícitament (`quoted_actors`).
- *Enfocament*: `config/focus.yaml` (dada/xifra, conflicte, conseqüència humana, declaració política, procediment). Puntuació = coincidències distintes al titular
  (pes 2) + a l'entradeta (pes 1); mínim 2; empat resolt per `prioritat`; si no arriba al mínim és «Sense enfocament clar». Es mostren sempre els termes activats
  i els enfocaments secundaris.
- Ordenació: **per defecte cronològica (neutra)**, perquè cap mitjà surti «dalt» només per l'ordre inicial; l'usuari pot triar càrrega, nombre de veus o enfocament (ascendent/descendent). Desempat estable per data i id.

**Límits (també visibles a la UI).**
1. Llistes de paraules: no entenen ironia, negacions ni context («no hi ha cap crisi» puntua com a conflicte).
2. Només s'analitza titular i entradeta (mai el cos): un enfocament pot ser fora del que es veu.
3. Un titular pot tenir diversos enfocaments; les etiquetes són **aproximades** i no mesuren veritat, qualitat ni intenció.
4. Les veus citades són només les atribuïdes explícitament; no hi ha resolució de noms ni de sinònims d'actors.
5. El lèxic es manté a mà: pot reflectir els biaixos de qui l'edita (és obert i auditable a `config/focus.yaml`). Amb pes 2 al titular i mínim 2, **una sola coincidència decideix**: per això s'han podat els termes ambigus (partit, recursos, bronze, atacant, assegurança, desplaçament…); en afegir-ne, cal revisar-ne els altres sentits.
6. La classificació del mitjà és un judici humà revisable (la majoria de les fonts són la Viquipèdia; propietat només verificada en 8 de 20), no una mesura.

**Supervisió humana.** Les etiquetes són orientatives: s'han de contrastar amb el titular original (enllaç a la font a cada fila). Si un dia hi intervé un
LLM, `ai_assisted` s'activa només en aquella sortida i es registra a `ai_decision_log`.

**Ús previst / no previst.** Previst: comparar l'estil de cobertura d'un mateix fet. No previst: puntuar o rankejar mitjans o persones per «manipulació», ni
decisions amb efectes sobre persones.

## Cercador de posicionament (ADR 0018)

El Cercador aplica el mateix principi de capes separades: per a un tema, mostra (1) la **classificació general** del mitjà, i (2) com en
parlen **els seus titulars** sobre aquest tema: angle (econòmic, social, polític/partidista, judicial, institucional, identitari/nacional,
seguretat, internacional, humà) i posició aproximada als dos eixos. La segona capa la fa la IA (Groq o Ollama) a partir de titulars i
entradetes, amb codis neutres en lloc dels noms dels mitjans i una cita literal obligatòria; si la cita no és literal, no hi ha posició.
Calen com a mínim 3 titulars analitzats per mostrar la posició d'un mitjà. **No és una mesura del biaix del mitjà.**
