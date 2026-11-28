---
name: dada-official-connectors
description: Patró per afegir o modificar un connector de font oficial a DADA (INE, Idescat, Eurostat, BdE, BOE, DOGC o una de nova) i els indicadors de config/indicators.yaml. Usa-la abans de tocar backend/src/dada/connectors/official/, config/indicators.yaml, verdict_rules.yaml o els tests de connectors.
---

# Connectors de fonts oficials (DADA)

Principi anti-al·lucinació (regla d'or 2): **les xifres oficials surten sempre d'un connector públic, mai d'un LLM**.
El veredicte el calcula `pipeline/verdict_engine.py` amb les toleràncies de `config/verdict_rules.yaml`.

## Passos per afegir un connector o un indicador

1. **Verifica l'endpoint actual amb una petició real** (i/o la documentació oficial) abans d'escriure codi.
   Registra'l a `docs/adr/0006-connectors-oficials.md` (endpoint, ús, notes de format, data de verificació).
   Si l'endpoint no respon o no és fiable → l'indicador queda `live: false` (només fixtures) i es documenta.
2. **Connector** a `connectors/official/<font>.py`, subclasse d'`HttpConnector` (`base.py`):
   - `fetch_series(ind, last_n)` → `SeriesResult` via `SeriesBuilder`; un `parse_<font>(payload, ind)` pur i testable.
   - `get_json` ja aporta timeout, memòria cau en disc amb TTL i servei de còpia caducada (`stale`).
   - Errors → `ConnectorError` amb motiu (el veredicte serà «No verificable» amb aquest motiu).
   - Capçaleres honestes: `settings.http_user_agent`; mai no se suplanta un navegador.
3. **Indicador** a `config/indicators.yaml` (`IndicatorDef`): `metric` (clau canònica de `METRIC_KEYWORDS`),
   `territory`, `source`, `series_id`, `unit`, `kind` (`rate` = diferència en punts · `level` = diferència relativa),
   `frequency`, `human_url` (pàgina oficial que es cita al veredicte), `live`, `note`.
4. **Registre:** afegeix-lo a `registry.py` (`OfficialGateway`): mode `demo` llegeix `data/fixtures/` i marca la sèrie
   `simulated=True`; mode `live` crida el connector.
5. **Fixtures** de demo versionades a `data/fixtures/` (amb `_nota` que digui que són simulades).
6. **Tests** (`backend/tests/test_connectors.py`, amb `respx`): parser amb una resposta real retallada, cau, còpia
   caducada, error de xarxa. Cap test no pot fer xarxa real.
7. Tot veredicte ha de portar: cita, URL oficial, valor oficial, període i data de consulta (regla d'or 3).

## Límits ja coneguts (no els repeteixis)
- API d'indicadors d'Idescat → 503; l'atur de Catalunya es llegeix de l'INE (`EPA452504`, taula 14506).
- L'INE **congela sèries sense avisar** (`EPA815` al 2023T4; `IPC251856` al 2025-12 pel canvi de base). El gateway refusa en live una sèrie
  amb l'última dada massa antiga (`registry.check_fresh`, `MAX_AGE`): el veredicte passa a «No verificable». Per trobar la sèrie nova:
  `TABLAS_OPERACION/{EPA|IPC}` → `SERIES_TABLA/{taula}?page=N` → `DATOS_SERIE/{codi}?nult=3`.
- Votacions del Congrés: només imatges; `JsonFileVotesAdapter` és el contracte per a futures fonts.
- Sèries publicades en milers (EPA ocupats): `scale: 1000` a l'indicador (el connector de l'INE el multiplica; les fixtures ja van en persones).
- Unitat «€»: una xifra en euros només es compara amb sèries en euros (`verdict_engine.EURO_UNITS`).
- Pensions i afiliació: sense API verificada de la Seguretat Social (vegeu ADR 0006, 2a tanda del 2026-11-28).

## Comprovació
`backend\.venv\Scripts\python -m pytest backend/tests/test_connectors.py backend/tests/test_verdict_engine.py -q`
