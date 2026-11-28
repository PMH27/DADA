# ADR 0006 — Connectors de fonts oficials (endpoints verificats el 2026-11-26)

**Estat:** acceptat · **Data:** 2026-11-26

Cada endpoint s'ha provat amb una petició real abans d'implementar-lo; els tests fixen el format de resposta observat.

| Font | Endpoint | Ús | Notes |
|---|---|---|---|
| INE (Tempus) | `GET https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/{codi}?nult=N` | taxa d'atur EPA (`EPA423474`; Catalunya `EPA452504`), IPC variació anual (`IPC290750`, base 2025), població (`ECP320`) | `Fecha` és mitjanit de Madrid: s'ha de convertir de zona horària; algun cos no és UTF-8 |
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


## Actualització 2026-11-28 — sèries de l'INE congelades
Una prova amb dades reals va mostrar veredictes comparats amb dades antigues: `EPA815` acaba el **2023T4** i `IPC251856` el **2025-12**
(canvi de base de l'IPC a 2025, ECOICOP v2). Verificat amb peticions reals a `DATOS_SERIE` i `SERIES_TABLA`:

| Indicador | Sèrie nova | Taula | Última dada (28-11-2026) |
|---|---|---|---|
| Atur, Espanya | `EPA423474` (Total Nacional. Ambos sexos. Total) | 65219 | 2026T3 = 10,18 % |
| IPC anual, Espanya | `IPC290750` (Nacional. Índice general. Variación anual) | 76125 | 2026-10 = 4,9 % · 2026-11 = 4,1 % |
| Atur, Catalunya | `EPA452504` (Ambos sexos. Cataluña. Total) | 14506 | 2026T3 = 8,3 % (passa a `live`; abans `live: false` per l'Idescat) |

Lliçó: l'INE no avisa quan congela una sèrie. Cal un control periòdic de «frescor» (última dada vs. freqüència) que marqui un
indicador com a desactualitzat abans que generi veredictes enganyosos.

## Ampliació 2026-11-28 — indicadors que surten als debats
Verificats amb peticions reals (`SERIES_TABLA` + `DATOS_SERIE`):

| Indicador | Sèrie | Taula | Última dada |
|---|---|---|---|
| PIB, variació anual en volum (corregit), Espanya | `CNTR6654` | 67822 | 2026T3 = 2,66 % |
| Preu d'habitatge (IPV), variació anual, Espanya | `IPV1376` | 80270 | 2026T2 = 12,2 % |
| Preu d'habitatge (IPV), variació anual, Catalunya | `IPV1379` | 80270 | 2026T2 = 10,1 % |
| IPC anual, Catalunya | `IPC294107` | 76136 | 2026-10 = 4,8 % |

Sense localitzar de manera fiable (queden «No verificable»): població estrangera (taula 77019, >235.000 sèries), renda (ECV), pensions i
afiliació (Seguretat Social, fora de l'INE), lloguer (IPVA és anual i experimental). Per a sèries que ja són variacions, «creix **un** X %»
es compara com a valor (no com a tendència); «ha baixat **al** X %» continua comprovant la tendència.
