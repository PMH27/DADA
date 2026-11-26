"""Normativa: BOE (legislación consolidada) i DOGC (dades obertes de la Generalitat, Socrata).

BOE   GET https://www.boe.es/datosabiertos/api/legislacion-consolidada?query={json}&limit=N  (Accept: application/json)
      Doc: https://www.boe.es/datosabiertos/documentacion/    (verificat 2026-11-26)
DOGC  GET https://analisi.transparenciacatalunya.cat/resource/n6hn-rmy7.json?$where=...      (verificat 2026-11-26)
      Conjunt «Normativa del DOGC i del Portal Jurídic de Catalunya».
"""

import json
import re
from datetime import date

from dada.connectors.official.base import ConnectorError, HttpConnector, NormRecord, NormResult, now_utc

BOE_API = "https://www.boe.es/datosabiertos/api/legislacion-consolidada"
DOGC_API = "https://analisi.transparenciacatalunya.cat/resource/n6hn-rmy7.json"

# Rang tal com apareix al títol de cada font
_BOE_RANK = {
    "llei": "Ley", "ley": "Ley", "llei organica": "Ley Orgánica", "ley organica": "Ley Orgánica",
    "reial decret": "Real Decreto", "real decreto": "Real Decreto", "reial decret llei": "Real Decreto-ley",
    "real decreto ley": "Real Decreto-ley", "reial decret legislatiu": "Real Decreto Legislativo",
    "real decreto legislativo": "Real Decreto Legislativo",
}
_DOGC_RANK = {
    "llei": "LLEI", "ley": "LLEI", "decret": "DECRET", "decreto": "DECRET", "decret llei": "DECRET LLEI",
    "decret legislatiu": "DECRET LEGISLATIU",
}
_NUM = re.compile(r"^\d{1,4}/\d{4}$")


def _iso(d: str | None) -> str | None:
    """«20230524» o «2022-03-03T00:00:00.000» -> «2023-05-24»."""
    if not d:
        return None
    d = d.strip()
    if re.fullmatch(r"\d{8}", d):
        return f"{d[0:4]}-{d[4:6]}-{d[6:8]}"
    return d[:10]


def parse_boe(payload: dict) -> list[NormRecord]:
    if str(payload.get("status", {}).get("code")) not in {"200", "None"} and "data" not in payload:
        raise ConnectorError(f"boe: resposta d'error {payload.get('status')}")
    out = []
    for r in payload.get("data") or []:
        out.append(
            NormRecord(
                source="boe", identifier=r["identificador"], rank=r.get("rango", {}).get("texto", ""),
                number=r.get("numero_oficial", ""), title=r.get("titulo", ""), date=_iso(r.get("fecha_disposicion")) or "",
                published=_iso(r.get("fecha_publicacion")), in_force=r.get("estatus_derogacion") == "N",
                url=r.get("url_html_consolidada") or r.get("url_eli") or "https://www.boe.es/",
            )
        )
    return out


def parse_dogc(rows: list[dict]) -> list[NormRecord]:
    out = []
    for r in rows:
        title = r.get("t_tol_de_la_norma", "")
        m = re.search(r"(\d{1,4}/\d{4})", title)
        out.append(
            NormRecord(
                source="dogc", identifier=str(r.get("n_mero_de_control", "")), rank=str(r.get("rang_de_norma", "")),
                number=m.group(1) if m else "", title=title, date=_iso(r.get("data_del_document")) or "",
                published=_iso(r.get("data_de_publicaci_del_diari")),
                in_force=(r.get("vig_ncia_de_la_norma") == "Vigent") if r.get("vig_ncia_de_la_norma") else None,
                url=(r.get("format_html") or {}).get("url") or "https://portaljuridic.gencat.cat/",
            )
        )
    return out


def _check(rank: str, number: str, table: dict[str, str]) -> str:
    key = re.sub(r"[-\s]+", " ", rank.lower()).strip()
    key = key.replace("á", "a").replace("à", "a").replace("ó", "o").replace("ò", "o").replace("í", "i")
    if key not in table or not _NUM.match(number):
        raise ConnectorError(f"norma no cercable: {rank} {number}")
    return table[key]


class BoeConnector(HttpConnector):
    source = "boe"
    ttl_seconds = 7 * 24 * 3600

    def lookup(self, rank: str, number: str) -> NormResult:
        title_rank = _check(rank, number, _BOE_RANK)
        query = json.dumps({"query": {"query_string": {"query": f'titulo:"{title_rank} {number}"'}}})
        data, cached, stale, url = self.get_json(BOE_API, {"query": query, "limit": 5})
        recs = [r for r in parse_boe(data) if r.number == number]
        return NormResult(query=f"{title_rank} {number}", records=recs, api_urls=[url], queried_at=now_utc(),
                          from_cache=cached, stale=stale)


class DogcConnector(HttpConnector):
    source = "dogc"
    ttl_seconds = 7 * 24 * 3600

    def lookup(self, rank: str, number: str) -> NormResult:
        title_rank = _check(rank, number, _DOGC_RANK)
        where = f"upper(t_tol_de_la_norma) like '{title_rank} {number},%'"  # rang i número validats: sense injecció
        data, cached, stale, url = self.get_json(DOGC_API, {"$where": where, "$limit": 5})
        if not isinstance(data, list):
            raise ConnectorError(f"dogc: resposta inesperada {str(data)[:100]}")
        recs = [r for r in parse_dogc(data) if r.number == number]
        return NormResult(query=f"{title_rank} {number}", records=recs, api_urls=[url], queried_at=now_utc(),
                          from_cache=cached, stale=stale)


def parse_iso_date(s: str) -> date | None:
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None
