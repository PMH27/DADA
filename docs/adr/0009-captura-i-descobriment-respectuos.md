# ADR 0009 — Captura des del navegador i descobriment respectuós (Público, El Periódico)

**Estat:** acceptat · **Data:** 2026-11-26

**Context.** Público no publica RSS; El Periódico té un WAF que respon 406 a tot client que no sigui un navegador (també a `/robots.txt`). No se suplanta
cap User-Agent, no se salta cap WAF ni mur de pagament i només es desen titular, entradeta, URL, data i mitjà (regla d'or 5).

**Opció A — captura des del navegador de la persona** (`POST /api/segments`, `modules/press/capture.py`; pàgina `/captura`).
Un bookmarklet llegeix `og:title`/`headline`, `og:description`, la URL canònica i la data **de la pàgina que la persona ja està veient** i obre DADA amb
aquestes dades al *fragment* de la URL; la persona les revisa i les desa. El titular passa pel pipeline (`Article` → clustering/framing; `TextSegment`
`browser_capture` → afirmacions). Decisions de seguretat:
- el bookmarklet no fa cap `fetch` (el CSP de les webs de premsa el bloquejaria i caldria obrir CORS a tothom); només `window.open` cap a DADA;
- l'endpoint exigeix `Host` local (DNS rebinding), la capçalera `X-DADA-Client: capture` (no és «simple»: un altre web necessita un preflight CORS que no li
  concedim) i, si hi ha `Origin`, que sigui un dels `CORS_ORIGINS`;
- l'esquema té `extra="forbid"`: no existeix cap camp per al cos de l'article (enviar-lo dona 422);
- només s'accepten URLs http(s) de dominis de mitjans del catàleg, sense usuari ni contrasenya a la URL; les dates futures o sense sentit es substitueixen per l'hora actual;
- **límit conegut:** qualsevol web pot obrir `/captura#…` amb dades inventades (una URL d'un mitjà del catàleg amb un titular fals). La persona ha de prémer
  «Desa» i la pàgina ho avisa, però DADA no consulta la URL per comprovar-la: el titular desat és el que la persona va veure.

**Opció B — descobriment respectuós d'una portada** (`modules/press/discovery.py` + `robots.py`; només Público, `tipus: portada_html` al YAML).
UA honest de la configuració; `robots.txt` amb parser propi (comodins `Disallow: /*_*.html`, `$`, BOM, token d'agent per igualtat, cost lineal) i
`Crawl-delay` només si és finit i ≤ 60 s; espera ≥ `max(Crawl-delay, 5 s)` entre CADA petició al host, **també entre passades** (l'últim instant es persisteix
al cau) i un sol descobriment alhora. Pressupost dur de 2 × 15 peticions d'article per passada; **403/406/429/503 aturen la passada i posen el mitjà en pausa 1 h**;
3 fallades seguides també l'aturen; les URLs ja vistes (200/404) no es tornen a demanar en 7 d, les fallades transitòries sí. Les redireccions només es
segueixen dins el mateix host i si `robots.txt` permet la ruta final. Si `robots.txt` o la portada no responen 200 no es fa res: l'error es tracta com
«tot prohibit». La URL canònica només es fa servir si és http(s) i del mateix host. La passada de portades va al final de la ingesta. Del HTML només s'extreuen metadades (el cos es descarta mentre es parseja i mai es desa). El Periódico no té ingesta
automàtica (WAF 406): només l'Opció A.

**Límits.** Els termes d'ús i la reserva de mineria de textos de cada web manen igual per a un script que per una persona: aquesta és orientació tècnica,
no assessorament jurídic. La portada sense JS no cobreix totes les seccions. Un navegador automatitzat (Playwright/MCP) es descarta com a ingesta: és
detectable pels WAF, amagar-ho seria el que hem decidit no fer i un model local de 2–4B no és fiable per navegar (no és reproduïble ni auditable).
