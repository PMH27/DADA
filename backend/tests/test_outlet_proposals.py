"""Proposta automàtica de classificació de mitjans (ADR 0014): càlcul, proves visibles i que MAI no toca la classificació humana."""

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx
from sqlmodel import Session, select

from dada.core.config import Settings
from dada.core.db import get_engine
from dada.domain.models import Outlet, OutletClassificationHistory
from dada.modules.press import proposals as P
from dada.modules.press.catalog import OutletConfig

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 28, tzinfo=UTC)


@pytest.fixture(scope="module")
def cfg():
    return P.load_signals(ROOT / "config")


def rows(*titles):
    return [(t, "", f"https://exemple.cat/{i}", NOW) for i, t in enumerate(titles)]


def test_text_signal_counts_each_term_once_per_article_and_normalizes(cfg):
    sig = P.text_signal(rows(
        "El Gobierno socialcomunista aprueba… el Gobierno socialcomunista",  # dues vegades al mateix article: compta 1
        "Los okupas vuelven", "Sanchismo y okupación", "La inmigración ilegal crece", "Podemitas en el Congreso",
        "Una notícia sense cap terme",
    ), "esquerra_dreta", cfg)
    assert sig.hits == 6 and sig.articles == 6 and sig.value is not None and sig.value > 0
    assert sig.evidence[0].articles >= 1 and all(e.side == 1 for e in sig.evidence)
    assert len(sig.examples) == 3 and sig.examples[0].url == "https://exemple.cat/0"
    assert {e.term for e in sig.evidence} >= {"socialcomunista", "okupa", "inmigracion ilegal"}


def test_text_signal_needs_enough_hits_and_balances_sides(cfg):
    few = P.text_signal(rows("La ultraderecha avanza", "Más okupas"), "esquerra_dreta", cfg)
    assert few.value is None and few.confidence == "sense prou dades"
    mixed = P.text_signal(rows(*(["La ultraderecha"] * 5 + ["Los okupas"] * 5)), "esquerra_dreta", cfg)
    assert mixed.value == 0 and mixed.confidence == "baixa"
    nac = P.text_signal(rows(*(["Els presos polítics"] * 12 + ["L'Estat espanyol"] * 10)), "nacional", cfg)
    assert nac.value == 3 and nac.confidence == "mitjana"   # accents i apòstrofs normalitzats


def test_wikidata_signal_uses_only_mapped_qids(cfg):
    snap = {"entities": {"Q1": {"P1387": ["Q204481"], "P1142": ["Q7169", "Q999"], "P127": [], "P749": []}}, "labels": {}}
    sig = P.wikidata_signal("Q1", snap, "esquerra_dreta", cfg, None)
    assert [m.qid for m in sig.matches] == ["Q204481", "Q7169"] and sig.value == 3  # (3 + 2) / 2 = 2,5 → 3; Q999 no compta
    assert sig.url == "https://www.wikidata.org/wiki/Q1"
    assert P.wikidata_signal(None, snap, "nacional", cfg, None).value is None


def test_combine_confidence_agreement_and_review_flag(cfg):
    text = P.text_signal(rows(*(["Gobierno socialcomunista"] * 25)), "esquerra_dreta", cfg)
    wiki = P.WikidataSignal(qid="Q1", url="u", value=2, matches=[])
    agree = P.combine(3, text, wiki, cfg)
    assert agree.proposed_value == 3 and agree.confidence == "alta" and not agree.differs  # mitjana + coincidència = alta
    clash = P.combine(-2, text, P.WikidataSignal(qid="Q1", url="u", value=-2, matches=[]), cfg)
    assert clash.confidence == "baixa" and "no coincideixen" in clash.note
    assert clash.proposed_value == 1 and clash.differs  # (3 + -2) / 2 = 0,5 → 1; a 3 punts del valor humà (-2): revisa-ho
    assert [P._clip(x) for x in (2.5, -2.5, 0.5, -0.5, 7, -0.4)] == [3, -3, 1, -1, 3, 0]  # simètric
    only_wiki = P.combine(-1, P.text_signal([], "esquerra_dreta", cfg), wiki, cfg)
    assert only_wiki.proposed_value == 2 and only_wiki.confidence == "baixa" and only_wiki.differs  # |2 - (-1)| ≥ 2


def test_ownership_comparison():
    c = OutletConfig(slug="x", nom="X", wikidata="Q1", propietat={"grup": "Grupo PRISA", "verificat": False})
    snap = {"entities": {"Q1": {"P127": ["Q2"], "P749": ["Q2"]}}, "labels": {"Q2": "Grupo PRISA"}}
    o = P.ownership(c, snap)
    assert o.owners == ["Grupo PRISA"] and o.matches is True and o.source_url.endswith("/Q1") and not o.human_verified
    assert P.ownership(OutletConfig(slug="y", nom="Y"), snap).matches is None


def test_catalog_rejects_bad_wikidata_id():
    with pytest.raises(ValueError):
        OutletConfig(slug="x", nom="X", wikidata="https://www.wikidata.org/wiki/Q1")


def _yaml_digest() -> str:
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted((ROOT / "config" / "outlets").glob("*.yaml")))).hexdigest()


def test_api_proposals_never_change_the_human_classification(client):
    before_yaml = _yaml_digest()
    with Session(get_engine()) as s:
        before = {o.slug: (o.status, o.spectrum, o.reviewer) for o in s.exec(select(Outlet))}
        history = len(s.exec(select(OutletClassificationHistory)).all())
    data = client.get("/api/outlet-proposals").json()
    assert len(data) == 20 and all(p["notice"] == P.NOTICE for p in data)
    okd = next(p for p in data if p["slug"] == "okdiario")
    ed = next(a for a in okd["axes"] if a["axis"] == "esquerra_dreta")
    assert ed["wikidata"]["value"] == 3 and ed["proposed_value"] == 3 and ed["human_value"] == 3
    assert client.get("/api/outlet-proposals/el-pais").json()["ownership"]["owners"][0] == "Grupo PRISA"
    assert client.get("/api/outlet-proposals/no-existeix").status_code == 404
    md = client.get("/api/outlet-proposals/export?format=md")
    assert md.status_code == 200 and P.NOTICE in md.text and "attachment" in md.headers["content-disposition"]
    csv_text = client.get("/api/outlet-proposals/export?format=csv").text
    assert csv_text.splitlines()[0].startswith("slug,name,axis") and len(csv_text.splitlines()) == 41
    assert _yaml_digest() == before_yaml
    with Session(get_engine()) as s:
        assert {o.slug: (o.status, o.spectrum, o.reviewer) for o in s.exec(select(Outlet))} == before
        assert len(s.exec(select(OutletClassificationHistory)).all()) == history


@respx.mock
def test_live_wikidata_connector_parses_claims_and_labels(tmp_path):
    settings = Settings(_env_file=None, dada_mode="live", cache_dir=tmp_path / "cache")
    entity = {"claims": {"P1387": [{"mainsnak": {"datavalue": {"value": {"id": "Q164597"}}}}],
                         "P127": [{"mainsnak": {"datavalue": {"value": {"id": "Q9"}}}}, {"mainsnak": {"snaktype": "novalue"}}]}}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["props"] == "claims":
            return httpx.Response(200, json={"entities": {"Q1": entity}})
        return httpx.Response(200, json={"entities": {"Q164597": {"labels": {"ca": {"value": "esquerra"}}},
                                                      "Q9": {"labels": {"es": {"value": "Grupo X"}}}}})

    route = respx.get("https://www.wikidata.org/w/api.php").mock(side_effect=handler)
    snap, note = P.wikidata_snapshot(settings, ["Q1"])
    assert note is None and snap["entities"]["Q1"]["P1387"] == ["Q164597"] and snap["entities"]["Q1"]["P127"] == ["Q9"]
    assert snap["labels"] == {"Q164597": "esquerra", "Q9": "Grupo X"} and route.call_count == 2
    P.wikidata_snapshot(settings, ["Q1"])
    assert route.call_count == 2  # memòria cau d'un dia: cap petició més


@respx.mock
def test_live_wikidata_failure_degrades_to_text_only(tmp_path):
    settings = Settings(_env_file=None, dada_mode="live", cache_dir=tmp_path / "cache")
    respx.get("https://www.wikidata.org/w/api.php").mock(return_value=httpx.Response(429))
    snap, note = P.wikidata_snapshot(settings, ["Q1"])
    assert snap == {"entities": {}, "labels": {}} and "Wikidata" in note
