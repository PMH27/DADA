import json

import httpx
import pytest
import respx

from dada.connectors.official.base import ConnectorError, IndicatorDef, OfficialCache
from dada.connectors.official.bde import BdeConnector, parse_bde
from dada.connectors.official.eurostat import EurostatConnector, parse_jsonstat
from dada.connectors.official.idescat import IdescatConnector
from dada.connectors.official.ine import IneConnector
from dada.connectors.official.norms import BoeConnector, DogcConnector, _check
from dada.connectors.official.registry import OfficialGateway, load_indicators
from dada.core.config import Settings

INE_PAYLOAD = {
    "Nombre": "Total Nacional. Tasa de paro de la población. Ambos sexos. Total.",
    "Data": [  # «Fecha» és el dia 1 del trimestre a mitjanit hora de Madrid (aquí en ms UTC)
        {"Fecha": 1680300000000, "Anyo": 2023, "FK_Periodo": 20, "Valor": 11.6},
        {"Fecha": 1688162400000, "Anyo": 2023, "FK_Periodo": 21, "Valor": 11.84},
        {"Fecha": 1696111200000, "Anyo": 2023, "FK_Periodo": 22, "Valor": 11.76},
        {"Fecha": 1704000000000, "Anyo": 2023, "FK_Periodo": 23, "Valor": None},
    ],
}
EUROSTAT_PAYLOAD = {
    "version": "2.0", "class": "dataset", "id": ["time"], "size": [3], "value": {"0": 6.2, "2": 6.1},
    "dimension": {"time": {"category": {"index": {"2026-08": 0, "2026-09": 1, "2026-10": 2}}}},
}
BDE_PAYLOAD = [{
    "serie": "DTNPDE2010_P0000P_PS_APU", "codFrecuencia": "Q", "decimales": 1, "simbolo": "%",
    "fechas": ["2026-04-01T08:15:00Z", "2026-01-01T09:15:00Z", "2025-10-01T08:15:00Z"], "valores": [101.4, 101.4, 100.5],
}]
EMEX_PAYLOAD = {"fitxes": {
    "cols": {"col": [{"content": "Baix Ebre", "id": "09", "scheme": "com"}, {"content": "Catalunya", "id": "09", "scheme": "ca"}]},
    "indicadors": {"i": [{"id": "f171", "c": "Població", "v": "84077,8124126", "r": "2025"}]},
}}
BOE_PAYLOAD = {"status": {"code": "200", "text": "ok"}, "data": [
    {"identificador": "BOE-A-2023-12203", "rango": {"codigo": "1300", "texto": "Ley"}, "fecha_disposicion": "20230524",
     "numero_oficial": "12/2023", "titulo": "Ley 12/2023, de 24 de mayo, por el derecho a la vivienda.",
     "fecha_publicacion": "20230525", "estatus_derogacion": "N", "url_html_consolidada": "https://www.boe.es/buscar/act.php?id=BOE-A-2023-12203"},
    {"identificador": "BOE-A-2000-1", "rango": {"texto": "Ley"}, "fecha_disposicion": "20000101", "numero_oficial": "1/2000", "titulo": "altra"},
]}
DOGC_PAYLOAD = [{
    "n_mero_de_control": "22063018", "rang_de_norma": "Llei", "t_tol_de_la_norma": "LLEI 1/2022, del 3 de març, de modificació de la Llei 18/2007",
    "data_del_document": "2022-03-03T00:00:00.000", "data_de_publicaci_del_diari": "2022-03-07T00:00:00.000",
    "vig_ncia_de_la_norma": "Vigent", "format_html": {"url": "https://portaljuridic.gencat.cat/eli/es-ct/l/2022/03/03/1/dof/cat/html"},
}]


@pytest.fixture
def live(tmp_path):
    return Settings(_env_file=None, dada_mode="live", cache_dir=tmp_path / "cache")


def ind(id_):
    return next(i for i in load_indicators() if i.id == id_)


def test_catalog_is_valid_and_documents_live_status():
    cat = load_indicators()
    assert len({i.id for i in cat}) == len(cat) >= 7
    assert {i.source for i in cat} == {"ine", "idescat", "eurostat", "bde"}
    assert all(i.live for i in cat)  # 2026-11-28: l'atur de Catalunya ja es llegeix de l'INE (EPA452504)
    assert ind("atur_catalunya").source == "ine" and ind("atur_catalunya").series_id == "EPA452504"
    assert ind("atur_espanya").series_id == "EPA423474" and ind("ipc_espanya").series_id == "IPC290750"  # sèries vigents
    assert all(i.human_url.startswith("https://") for i in cat)


@respx.mock
def test_ine_parse_and_request(live):
    route = respx.get("https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/EPA423474").mock(
        return_value=httpx.Response(200, content=json.dumps(INE_PAYLOAD).encode())
    )
    res = IneConnector(live).fetch_series(ind("atur_espanya"), last_n=8)
    assert route.calls.last.request.url.params["nult"] == "8"
    assert [(p.period, p.value) for p in res.points] == [("2023T2", 11.6), ("2023T3", 11.84), ("2023T4", 11.76)]  # null descartat
    assert res.source == "ine" and not res.simulated and not res.from_cache and res.human_url.startswith("https://www.ine.es")


@respx.mock
def test_ine_scale_converts_thousands_to_persons(live):
    """L'EPA publica els ocupats en milers: `scale: 1000` els passa a persones (la unitat de l'indicador)."""
    payload = {"Nombre": "Ocupados", "Data": [{"Fecha": 1688162400000, "Anyo": 2023, "FK_Periodo": 21, "Valor": 22852.6}]}
    respx.get("https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/EPA387796").mock(
        return_value=httpx.Response(200, content=json.dumps(payload).encode())
    )
    occ = ind("ocupacio_espanya")
    assert occ.scale == 1000 and occ.unit == "persones"
    assert [(p.period, p.value) for p in IneConnector(live).fetch_series(occ).points] == [("2023T3", 22_852_600.0)]


def test_new_indicators_2026_11_28_second_batch():
    expected = {
        "renda_espanya": "ECV3943", "renda_catalunya": "ECV3907", "renda_llar_espanya": "ECV4275", "renda_llar_catalunya": "ECV4257",
        "lloguer_espanya": "IPC291806", "lloguer_catalunya": "IPC296459", "immigracio_espanya": "ECP701",
        "immigracio_catalunya": "ECP183197", "nascuts_estranger_espanya": "ECP239561", "ocupacio_espanya": "EPA387796",
    }
    for id_, series in expected.items():
        i = ind(id_)
        assert i.source == "ine" and i.series_id == series and i.live and series in i.human_url and i.note
    assert ind("renda_espanya").unit == "€" and ind("renda_espanya").frequency == "annual"
    assert {i.scale for i in load_indicators() if i.id != "ocupacio_espanya"} == {1.0}


@respx.mock
def test_ine_tolerates_non_utf8_body(live):
    body = json.dumps(INE_PAYLOAD, ensure_ascii=False).replace("Total", "Tótal").encode("latin-1")
    respx.get("https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/EPA423474").mock(return_value=httpx.Response(200, content=body))
    assert len(IneConnector(live).fetch_series(ind("atur_espanya")).points) == 3


@respx.mock
def test_eurostat_jsonstat_sparse_values(live):
    route = respx.get(url__startswith="https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/une_rt_m").mock(
        return_value=httpx.Response(200, json=EUROSTAT_PAYLOAD)
    )
    res = EurostatConnector(live).fetch_series(ind("atur_ue"))
    q = route.calls.last.request.url.params
    assert q["geo"] == "EU27_2020" and q["s_adj"] == "SA" and q["lastTimePeriod"] == "8" and q["format"] == "JSON"
    assert [(p.period, p.value) for p in res.points] == [("2026-08", 6.2), ("2026-10", 6.1)]  # posició 1 sense valor
    with pytest.raises(ConnectorError):
        parse_jsonstat({"nope": 1})


@respx.mock
def test_bde_parses_descending_series_and_errors(live):
    respx.get("https://app.bde.es/bierest/resources/srdatosapp/listaSeries").mock(return_value=httpx.Response(200, json=BDE_PAYLOAD))
    res = BdeConnector(live).fetch_series(ind("deute_public_espanya"))
    assert [(p.period, p.value) for p in res.points] == [("2025T4", 100.5), ("2026T1", 101.4), ("2026T2", 101.4)]
    for bad in ({"errNum": 412, "errMsgDebug": "El rango 24M no es correcto"}, [{"codigo": "X", "errNum": 404}]):
        with pytest.raises(ConnectorError):
            parse_bde(bad, ind("deute_public_espanya"))


@respx.mock
def test_idescat_picks_the_catalunya_column(live):
    route = respx.get("https://api.idescat.cat/emex/v1/dades.json").mock(return_value=httpx.Response(200, json=EMEX_PAYLOAD))
    res = IdescatConnector(live).fetch_series(ind("poblacio_catalunya"))
    p = route.calls.last.request.url.params
    assert p["id"] == "09" and p["i"] == "f171"
    assert [(x.period, x.value) for x in res.points] == [("2025", 8124126.0)]   # no 84077 (comarca)


@respx.mock
def test_idescat_error_payload_is_reported(live):
    respx.get("https://api.idescat.cat/emex/v1/dades.json").mock(
        return_value=httpx.Response(200, json={"fitxes": {"error": "404", "o": "dades"}})
    )
    with pytest.raises(ConnectorError, match="error=404"):
        IdescatConnector(live).fetch_series(ind("poblacio_catalunya"))


@respx.mock
def test_boe_and_dogc_norm_lookup(live):
    boe = respx.get("https://www.boe.es/datosabiertos/api/legislacion-consolidada").mock(return_value=httpx.Response(200, json=BOE_PAYLOAD))
    r = BoeConnector(live).lookup("Llei", "12/2023")          # «Llei» es cerca com a «Ley» al BOE
    assert 'titulo:\\"Ley 12/2023\\"' in boe.calls.last.request.url.params["query"]
    assert [x.identifier for x in r.records] == ["BOE-A-2023-12203"]   # filtra altres números
    assert r.records[0].in_force is True and r.records[0].date == "2023-05-24"

    dogc = respx.get("https://analisi.transparenciacatalunya.cat/resource/n6hn-rmy7.json").mock(return_value=httpx.Response(200, json=DOGC_PAYLOAD))
    r = DogcConnector(live).lookup("Ley", "1/2022")
    assert dogc.calls.last.request.url.params["$where"] == "upper(t_tol_de_la_norma) like 'LLEI 1/2022,%'"
    assert r.records[0].number == "1/2022" and r.records[0].in_force and r.records[0].date == "2022-03-03"


def test_norm_lookup_rejects_malformed_references():
    for rank, num in [("Llei", "1/2022'; DROP"), ("Constitució", "1/2022"), ("Llei", "12")]:
        with pytest.raises(ConnectorError):
            _check(rank, num, {"llei": "LLEI"})


@respx.mock
def test_cache_hits_ttl_and_stale_fallback(live):
    url = "https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/EPA423474"
    route = respx.get(url).mock(return_value=httpx.Response(200, json=INE_PAYLOAD))
    c = IneConnector(live)
    first = c.fetch_series(ind("atur_espanya"))
    second = c.fetch_series(ind("atur_espanya"))
    assert route.call_count == 1 and not first.from_cache and second.from_cache and not second.stale

    c.ttl_seconds = 0                                       # caducada: es torna a consultar
    c.fetch_series(ind("atur_espanya"))
    assert route.call_count == 2

    respx.get(url).mock(return_value=httpx.Response(503))   # la font cau: es serveix la còpia caducada
    stale = c.fetch_series(ind("atur_espanya"))
    assert stale.stale and stale.from_cache and len(stale.points) == 3


@respx.mock
def test_failure_without_cache_raises_clear_error(live):
    respx.get(url__startswith="https://servicios.ine.es").mock(side_effect=httpx.ConnectError("sense xarxa"))
    with pytest.raises(ConnectorError, match="ine: no s'ha pogut consultar"):
        IneConnector(live).fetch_series(ind("atur_espanya"))


def test_cache_survives_corrupt_files(tmp_path):
    cache = OfficialCache(tmp_path)
    cache.set("k", {"a": 1})
    assert cache.get("k")[0] == {"a": 1}
    cache._file("k").write_text("{no json", encoding="utf-8")
    assert cache.get("k") is None


def test_gateway_demo_uses_fixtures_and_is_marked_simulated(settings_env):
    gw = OfficialGateway(settings_env)
    res = gw.fetch_series(ind("atur_espanya"))
    assert res.simulated and res.points[-1].period == "2026T3" and res.points[-1].value == 10.9
    norms = gw.lookup_norm("Ley", "12/2023")
    assert len(norms.records) == 2 and not norms.simulated      # normes reals desades
    assert [r.source for r in gw.lookup_norm("Llei", "1/2022").records] == ["dogc"]
    assert gw.lookup_norm("Ley", "1/1900").records == []


def test_gateway_live_refuses_fixture_only_indicators(live):
    fixture_only = ind("atur_catalunya").model_copy(update={"live": False})
    with pytest.raises(ConnectorError, match="només disponible en mode demo"):
        OfficialGateway(live).fetch_series(fixture_only)


@respx.mock
def test_gateway_live_norm_lookup_tolerates_one_source_failing(live):
    respx.get("https://www.boe.es/datosabiertos/api/legislacion-consolidada").mock(return_value=httpx.Response(200, json=BOE_PAYLOAD))
    respx.get("https://analisi.transparenciacatalunya.cat/resource/n6hn-rmy7.json").mock(return_value=httpx.Response(500))
    res = OfficialGateway(live).lookup_norm("Ley", "12/2023")
    assert [r.source for r in res.records] == ["boe"]
    respx.get("https://www.boe.es/datosabiertos/api/legislacion-consolidada").mock(return_value=httpx.Response(500))
    with pytest.raises(ConnectorError):
        OfficialGateway(Settings(_env_file=None, dada_mode="live", cache_dir=live.cache_dir / "x")).lookup_norm("Ley", "12/2023")


def test_indicator_def_validation():
    with pytest.raises(ValueError):
        IndicatorDef(id="x", name="x", metric="x", territory="x", source="cnmc", series_id="1", unit="%",
                     kind="rate", frequency="monthly", human_url="https://x")


def test_period_end_and_frozen_series_are_refused():
    from datetime import UTC, date, datetime

    from dada.connectors.official.base import DataPoint, SeriesResult
    from dada.connectors.official.registry import check_fresh, period_end

    assert period_end("2026T3") == date(2026, 9, 30) and period_end("2026T4") == date(2026, 12, 31)
    assert period_end("2026-02") == date(2026, 2, 28) and period_end("2025-12") == date(2025, 12, 31)
    assert period_end("2025") == date(2025, 12, 31) and period_end("??") is None

    def series(period: str) -> SeriesResult:
        return SeriesResult(indicator_id="x", source="ine", series_id="EPA815", name="x", unit="%", frequency="quarterly",
                            points=[DataPoint(period=period, value=1.0)], api_url="https://x", human_url="https://x",
                            queried_at=datetime.now(UTC))

    today = date(2026, 11, 28)
    check_fresh(series("2026T3"), "quarterly", today)  # publicada fa 4 setmanes: bé
    with pytest.raises(ConnectorError, match="no s'actualitza des de 2023T4"):
        check_fresh(series("2023T4"), "quarterly", today)  # el cas real d'EPA815
    with pytest.raises(ConnectorError):
        check_fresh(series("2025-12"), "monthly", today)  # el cas real d'IPC251856
    check_fresh(series("2026-10"), "monthly", today)
    check_fresh(series("2025"), "annual", today)
