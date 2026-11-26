"""Eurostat · API de difusió (JSON-stat 2.0). Doc: https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access

GET .../statistics/1.0/data/{dataset}?format=JSON&lang=EN&lastTimePeriod=N&<filtres>  (verificat el 2026-11-26)
Resposta JSON-stat: dimension.time.category.index {període: posició} i value {posició: valor} (dispers).
"""

import re

from dada.connectors.official.base import (
    ConnectorError,
    DataPoint,
    HttpConnector,
    IndicatorDef,
    SeriesBuilder,
    SeriesResult,
)

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_QUARTER = re.compile(r"^(\d{4})-Q([1-4])$")


def parse_jsonstat(payload: dict) -> list[DataPoint]:
    try:
        index = payload["dimension"]["time"]["category"]["index"]
        values = payload["value"]
    except KeyError as exc:
        raise ConnectorError(f"eurostat: JSON-stat sense {exc} (format inesperat)") from exc
    if isinstance(index, list):  # alternativa JSON-stat: llista ordenada
        index = {label: i for i, label in enumerate(index)}
    if isinstance(values, list):
        values = {str(i): v for i, v in enumerate(values)}
    points = []
    for label, pos in index.items():
        v = values.get(str(pos))
        if v is None:
            continue
        if m := _QUARTER.match(label):
            label = f"{m.group(1)}T{m.group(2)}"
        points.append(DataPoint(period=label, value=float(v)))
    return points


class EurostatConnector(HttpConnector):
    source = "eurostat"

    def fetch_series(self, ind: IndicatorDef, last_n: int = 8) -> SeriesResult:
        params = {"format": "JSON", "lang": "EN", "lastTimePeriod": last_n, **ind.params}
        data, cached, stale, url = self.get_json(f"{BASE}/{ind.series_id}", params)
        return SeriesBuilder(ind=ind, api_url=url, points=parse_jsonstat(data), from_cache=cached, stale=stale).build(last_n)
