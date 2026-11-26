"""Idescat · API EMEX (fitxes). Doc: https://www.idescat.cat/dev/api/emex/

GET https://api.idescat.cat/emex/v1/dades.json?id={territori}&i={indicador}&lang=ca  (verificat 2026-11-26)
Resposta: fitxes.cols.col [{id, scheme, content}] i fitxes.indicadors.i[0].v = "valor_col1,valor_col2,..."
(un valor per columna: municipi, comarca, Catalunya...) amb l'any de referència a `r`.

Nota: l'API d'indicadors (/indicadors/v1) retornava {"error":"503"} en la verificació; per això no s'usa.
"""

from dada.connectors.official.base import (
    ConnectorError,
    DataPoint,
    HttpConnector,
    IndicatorDef,
    SeriesBuilder,
    SeriesResult,
)

BASE = "https://api.idescat.cat/emex/v1/dades.json"


def parse_emex(payload: dict, ind: IndicatorDef) -> list[DataPoint]:
    try:
        fitxes = payload["fitxes"]
        cols = fitxes["cols"]["col"]
        item = fitxes["indicadors"]["i"]
    except (KeyError, TypeError) as exc:
        err = payload.get("fitxes", {}).get("error") if isinstance(payload, dict) else None
        raise ConnectorError(f"idescat: resposta sense dades (error={err}, falta {exc})") from exc
    item = item[0] if isinstance(item, list) else item
    scheme = ind.params.get("scheme", "ca")
    values = str(item.get("v", "")).split(",")
    for col, raw in zip(cols, values, strict=False):
        if col.get("scheme") == scheme and raw not in ("", None):
            return [DataPoint(period=str(item["r"]), value=float(raw))]
    raise ConnectorError(f"idescat: cap valor per a l'àmbit «{scheme}» a l'indicador {ind.series_id}")


class IdescatConnector(HttpConnector):
    source = "idescat"
    ttl_seconds = 24 * 3600

    def fetch_series(self, ind: IndicatorDef, last_n: int = 8) -> SeriesResult:
        params = {"id": ind.params["id"], "i": ind.series_id, "lang": "ca"}
        data, cached, stale, url = self.get_json(BASE, params)
        return SeriesBuilder(ind=ind, api_url=url, points=parse_emex(data, ind), from_cache=cached, stale=stale).build(last_n)
