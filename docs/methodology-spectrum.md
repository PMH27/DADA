# Metodologia de classificació dels mitjans

Els mitjans es classifiquen a `config/outlets/*.yaml` segons els eixos definits a `config/spectrum_axes.yaml`:
**esquerra–dreta**, **centralisme–sobiranisme** (−3..+3) i **fiabilitat factual** (0..5, només amb font externa verificable).

## Principis (transparència, AI Act)

1. **Cap classificació automàtica.** La IA no assigna valors als mitjans; només persones, amb revisió. Des del 2026-11-28 hi ha una
   **proposta automàtica** per regles (Wikidata + lèxic marcat als titulars, ADR 0014) que es mostra com a indici amb proves,
   «pendent de revisió humana», i que mai no canvia cap valor ni l'estat.
2. **Tot valor és justificat** (`justificacio`) i hauria de portar `fonts[]` verificables (línia editorial, propietat, fonts citades).
3. **Estat:** `provisional` (sense fonts verificades ni revisor) o `revisat` (amb `revisat_el` i `revisor`).
4. **Historial:** cada canvi de classificació es desa a `outlet_classification_history` (data, valor, estat, revisor).
5. **Fiabilitat:** queda *no avaluada* fins que hi hagi una font externa (p. ex. auditories IFCN/EFCSN).

## Estat actual

**2026-11-26:** els 20 mitjans han estat **revisats per Pol** (`estat: revisat`, `revisat_el`, `revisor`). Cada eix cita una font (`fonts[]`, majoritàriament
la fitxa de la Viquipèdia, que confirma identitat, propietat i, quan ho diu, la línia editorial). Els valors numèrics continuen sent **judicis editorials
revisables**: la font no els quantifica. La propietat només es marca `verificat: true` quan la font consultada l'afirma (8 de 20); la resta queda sense
contrastar. La fiabilitat factual continua **no avaluada**. Punt pendent: El Confidencial (la font el qualifica de «conservador», el valor és 0) i buscar
fonts primàries (pàgines «qui som», auditories OJD/EFCSN) per substituir la Viquipèdia.

*Estat anterior (referència històrica del Bloc 1):*

Els 20 mitjans inicials són **provisionals**: les valoracions són una primera aproximació basada en la línia editorial pública
i **no tenen encara fonts verificades**. La propietat marcada amb `verificat: false` s'ha de comprovar abans de tractar-la com a certa.
Cal revisar-los abans de fer servir els resultats (Blindspot, comparatives) per a qualsevol conclusió pública.
