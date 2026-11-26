# Metodologia de classificació dels mitjans

Els mitjans es classifiquen a `config/outlets/*.yaml` segons els eixos definits a `config/spectrum_axes.yaml`:
**esquerra–dreta**, **centralisme–sobiranisme** (−3..+3) i **fiabilitat factual** (0..5, només amb font externa verificable).

## Principis (transparència, AI Act)

1. **Cap classificació automàtica.** La IA no assigna valors als mitjans; només persones, amb revisió.
2. **Tot valor és justificat** (`justificacio`) i hauria de portar `fonts[]` verificables (línia editorial, propietat, fonts citades).
3. **Estat:** `provisional` (sense fonts verificades ni revisor) o `revisat` (amb `revisat_el` i `revisor`).
4. **Historial:** cada canvi de classificació es desa a `outlet_classification_history` (data, valor, estat, revisor).
5. **Fiabilitat:** queda *no avaluada* fins que hi hagi una font externa (p. ex. auditories IFCN/EFCSN).

## Estat actual

Els 20 mitjans inicials són **provisionals**: les valoracions són una primera aproximació basada en la línia editorial pública
i **no tenen encara fonts verificades**. La propietat marcada amb `verificat: false` s'ha de comprovar abans de tractar-la com a certa.
Cal revisar-los abans de fer servir els resultats (Blindspot, comparatives) per a qualsevol conclusió pública.
