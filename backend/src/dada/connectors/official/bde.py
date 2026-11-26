"""Banc d'Espanya · API de Estadísticas. Doc: https://www.bde.es/webbe/es/estadisticas/recursos/api-estadisticas-bde.html

GET https://app.bde.es/bierest/resources/srdatosapp/listaSeries?idioma=es&series={codi}&rango=60M  (verificat 2026-11-26)
Resposta: [{"serie", "codFrecuencia": "Q|M|A|D", "fechas": [ISO desc], "valores": [num desc], ...}]
Els errors vénen com {"errNum": 412, "errMsgDebug": ...} o com a llista [{"codigo", "errNum": 404}].
"""

from dada.connectors.official.base import (
    ConnectorError,
    DataPoint,
    HttpConnector,
    IndicatorDef,
    SeriesBuilder,
    SeriesResult,
    period_label,
)

BASE = "https://app.bde.es/bierest/resources/srdatosapp/listaSeries"
_FREQ = {"Q": "quarterly", "M": "monthly", "A": "annual"}


def parse_bde(payload, ind: IndicatorDef) -> list[DataPoint]:
    if isinstance(payload, dict) and "errNum" in payload:
        raise ConnectorError(f"bde: {payload.get('errMsgDebug') or payload.get('errMsgUsr')}")
    item = payload[0] if isinstance(payload, list) and payload else None
    if not isinstance(item, dict) or "errNum" in item or "fechas" not in item:
        raise ConnectorError(f"bde: la sèrie {ind.series_id} no existeix o no té dades ({str(item)[:100]})")
    if _FREQ.get(item.get("codFrecuencia")) != ind.frequency:
        raise ConnectorError(f"bde: freqüència {item.get('codFrecuencia')} no coincideix amb {ind.frequency}")
    points = []
    for fecha, valor in zip(item["fechas"], item["valores"], strict=False):
        if valor is None:
            continue
        year, month = int(fecha[0:4]), int(fecha[5:7])  # la data és el dia 1 del període
        points.append(DataPoint(period=period_label(year, month, ind.frequency), value=float(valor)))
    return points


class BdeConnector(HttpConnector):
    source = "bde"

    def fetch_series(self, ind: IndicatorDef, last_n: int = 8) -> SeriesResult:
        # Rangs vàlids de l'API: 3M, 12M, 30M, 60M, MAX
        data, cached, stale, url = self.get_json(BASE, {"idioma": "es", "series": ind.series_id, "rango": "60M"})
        return SeriesBuilder(ind=ind, api_url=url, points=parse_bde(data, ind), from_cache=cached, stale=stale).build(last_n)
