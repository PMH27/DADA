"""INE · API Tempus (wstempus). Doc: https://www.ine.es/dyngs/DAB/index.htm?cid=1100

GET https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/{codi}?nult=N  (verificat el 2026-11-26)
Resposta: {"Nombre": ..., "Data": [{"Fecha": ms_epoch, "Anyo": 2026, "FK_Periodo": 21, "Valor": 10.9}, ...]}
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from dada.connectors.official.base import (
    ConnectorError,
    DataPoint,
    HttpConnector,
    IndicatorDef,
    SeriesBuilder,
    SeriesResult,
    period_label,
)

BASE = "https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE"
_MADRID = ZoneInfo("Europe/Madrid")


def parse_ine(payload: dict, ind: IndicatorDef) -> list[DataPoint]:
    points = []
    for row in payload.get("Data", []):
        value, fecha = row.get("Valor"), row.get("Fecha")
        if value is None or fecha is None:
            continue
        # «Fecha» és mitjanit local del primer dia del període; en UTC cauria al dia anterior
        d = datetime.fromtimestamp(fecha / 1000, _MADRID)
        points.append(DataPoint(period=period_label(d.year, d.month, ind.frequency), value=float(value) * ind.scale))
    return points


class IneConnector(HttpConnector):
    source = "ine"

    def fetch_series(self, ind: IndicatorDef, last_n: int = 8) -> SeriesResult:
        data, cached, stale, url = self.get_json(f"{BASE}/{ind.series_id}", {"nult": last_n})
        if not isinstance(data, dict):
            raise ConnectorError(f"ine: resposta inesperada per a {ind.series_id}: {str(data)[:120]}")
        return SeriesBuilder(ind=ind, api_url=url, points=parse_ine(data, ind), from_cache=cached, stale=stale).build(last_n)
