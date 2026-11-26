# ADR 0006 — Connectors de fonts oficials (endpoints verificats el 2026-11-26)

**Estat:** acceptat · **Data:** 2026-11-26

Cada endpoint s'ha provat amb una petició real abans d'implementar-lo; els tests fixen el format de resposta observat.

| Font | Endpoint | Ús | Notes |
|---|---|---|---|
| INE (Tempus) | `GET https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/{codi}?nult=N` | taxa d'atur EPA (`EPA815`), IPC variació anual (`IPC251856`), població (`ECP320`) | `Fecha` és mitjanit de Madrid: s'ha de convertir de zona horària; algun cos no és UTF-8 |
| Eurostat | `GET https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{dataset}?format=JSON&lastTimePeriod=N&…` | `une_rt_m` (atur UE-27) | JSON-stat dispers (valors absents) |
| Banc d'Espanya | `GET https://app.bde.es/bierest/resources/srdatosapp/listaSeries?idioma=es&series={codi}&rango=60M` | deute PDE (`DTNPDE2010_P0000P_PS_APU`) | Rangs vàlids: 3M/12M/30M/60M/MAX; errors com a JSON (`errNum`) |
| Idescat | `GET https://api.idescat.cat/emex/v1/dades.json?id=09&i=f171&lang=ca` | població de Catalunya | Un valor per columna (municipi/comarca/Catalunya): es tria l'àmbit `ca` |
| BOE | `GET https://www.boe.es/datosabiertos/api/legislacion-consolidada?query={json}` | normes estatals | `Accept: application/json`; un número pot tenir diverses normes (cal la data) |
| DOGC | `GET https://analisi.transparenciacatalunya.cat/resource/n6hn-rmy7.json?$where=…` | normes catalanes | Dataset Socrata «Normativa del DOGC i del Portal Jurídic» |

**No disponible / limitacions trobades.**
- API d'indicadors d'Idescat (`/indicadors/v1`): retorna `{"error":"503"}`; per això la taxa d'atur de Catalunya és `live: false` (només demo).
- Votacions del Congrés: la pàgina d'opendata només exposa ZIP amb imatges; no hi ha vot per diputat estructurat. L'importador queda amb fixtures i un
  adaptador JSON genèric (`JsonFileVotesAdapter`) com a contracte per a futures fonts.

**Disseny.** Memòria cau en disc amb TTL (`data/cache/official`); si la font cau es serveix la còpia caducada marcada `stale`; si no n'hi ha, el veredicte és
«No verificable» amb el motiu. En demo, `OfficialGateway` llegeix fixtures i marca les sèries com a `simulated`.
