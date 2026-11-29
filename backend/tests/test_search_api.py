"""Cercador (ADR 0018), tasca 3: cerca per tema (sinònims, FTS5, ampliació per IA amb cau) i posició per mitjà."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from dada.core import config as config_mod
from dada.core.db import get_engine
from dada.domain.models import AIDecisionLog, Article, ArticleAngle, Outlet, SearchExpansion
from dada.modules.press import auto_classification as auto
from dada.modules.search import service as SV

URL = "https://api.groq.com/openai/v1/chat/completions"
NOTICE = ("Aproximat i assistit per IA: mostra com en parlen aquests titulars, no la línia editorial del mitjà. "
          "Cada posició porta el titular que la justifica.")


@pytest.fixture(autouse=True)
def _fresh_cache():
    SV.clear_cache()
    yield
    SV.clear_cache()


def search(client, **params):
    return client.get("/api/search", params=params)


def titles(body) -> list[str]:
    return [h["title"] for o in body["outlets"] for h in o["headlines"]]


def test_synonyms_find_other_language(client):
    body = search(client, q="lloguer").json()
    assert body["notice"] == NOTICE and "alquiler" in body["terms"]["synonyms"]
    assert any("alquiler" in t.lower() for t in titles(body))  # «lloguer» troba també els titulars en castellà
    assert body["total"] == sum(o["n"] for o in body["outlets"])


def test_topic_terms_widen_the_search(client):
    body = search(client, q="habitatge").json()
    assert any("lloguer" in t.lower() and "habitatge" not in t.lower() for t in titles(body))


def test_outlet_rows_have_angles_axes_and_general_layer(client):
    body = search(client, q="habitatge").json()
    row = next(o for o in body["outlets"] if o["slug"] == "ara")
    assert abs(sum(a["pct"] for a in row["angles"]) - 100) < 0.6 or row["indeterminate"] == row["n"]
    assert set(row["axes"]) == {"esquerra_dreta", "nacional"} and set(row["general"]) == {"esquerra_dreta", "nacional"}
    with Session(get_engine()) as s:
        outlet = s.exec(select(Outlet).where(Outlet.slug == "ara")).one()
        assert row["general"]["esquerra_dreta"] == auto.effective_value(outlet, "esquerra_dreta", auto.published_map(s))
    h = row["headlines"][0]
    assert {"title", "url", "published_at", "angles", "esquerra_dreta", "nacional", "evidence", "engine", "ai_assisted"} <= set(h)


def test_few_scored_headlines_show_no_position(client):
    body = search(client, q="habitatge").json()
    for o in body["outlets"]:
        n_ai = sum(1 for h in o["headlines"] if h["esquerra_dreta"] is not None)
        if n_ai < 3:
            assert o["axes"]["esquerra_dreta"]["value"] is None and o["axes"]["esquerra_dreta"]["note"] == "pocs titulars"
    assert all(p["n"] >= 3 for p in body["map"])


def test_mean_is_rounded_to_half_points(client):
    with Session(get_engine()) as s:
        outlet = s.exec(select(Outlet).where(Outlet.slug == "ara")).one()
        now = datetime.now(UTC)
        for n, v in enumerate([-1, -1, 0]):
            art = Article(outlet_id=outlet.id, url=f"https://ara.cat/zz{n}", title=f"Zeppelins sobrevolen Girona {n}", summary="",
                          published_at=now - timedelta(hours=n), title_hash=f"zz{n}")
            s.add(art)
            s.flush()
            s.add(ArticleAngle(article_id=art.id, angles=["economic"], esquerra_dreta=v, nacional=1, evidence="Zeppelins", engine="groq"))
        s.commit()
    body = search(client, q="zeppelins").json()
    row = next(o for o in body["outlets"] if o["slug"] == "ara")
    assert body["map"] == [{"slug": "ara", "name": row["name"], "esquerra_dreta": -0.5, "nacional": 1.0, "n": 3}]
    assert row["axes"]["esquerra_dreta"] == {"value": -0.5, "n": 3, "note": None} and row["axes"]["nacional"]["value"] == 1.0


def test_days_filter_and_validation(client):
    assert search(client, q="x").status_code == 422 and search(client, q="x" * 101).status_code == 422
    assert search(client, q="habitatge", days=0).status_code == 422 and search(client, q="habitatge", days=91).status_code == 422
    assert search(client, q="habitatge", days=1).json()["total"] <= search(client, q="habitatge", days=90).json()["total"]


@pytest.mark.parametrize("q", ['"habitatge OR * NEAR(', "lloguer -preu", "AND OR NOT", "habitatge:*"])
def test_fts_syntax_is_treated_as_text(client, q):
    assert search(client, q=q).status_code == 200


def test_no_results_gives_empty_outlets(client):
    body = search(client, q="xilofonistes").json()
    assert body["outlets"] == [] and body["total"] == 0 and body["map"] == []


def test_caps_at_300_headlines(client, monkeypatch):
    monkeypatch.setattr(SV, "MAX_HEADLINES", 5)
    body = search(client, q="habitatge").json()
    assert body["total"] > 5 and sum(o["n"] for o in body["outlets"]) == 5


@pytest.fixture
def groq_client(settings_env, monkeypatch):
    monkeypatch.setenv("ANGLE_AI_API_KEY", "gsk_" + "x" * 40)
    monkeypatch.setenv("ANGLE_AI_MODEL", "model-de-prova")
    config_mod.get_settings.cache_clear()
    from dada.main import create_app

    with TestClient(create_app()) as c:
        yield c


@respx.mock
def test_ai_expansion_is_cached_and_can_be_dropped(groq_client):
    reply = {"terms": ["lloguer", "desnonaments", "Habitatge", "x", "y" * 50, "hipoteca", "inquilins", "pisos turístics", "okupes",
                       "preus", "massa"]}
    route = respx.post(URL).mock(return_value=httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]}))
    body = search(groq_client, q="habitatge").json()
    ai = body["terms"]["ai"]
    assert route.call_count == 1 and 1 <= len(ai) <= 8 and "x" not in ai and "y" * 50 not in ai
    assert "habitatge" not in [t.lower() for t in ai]
    SV.clear_cache()
    again = search(groq_client, q="Habitatge").json()
    assert route.call_count == 1 and again["terms"]["ai"] == ai  # cau de 7 dies a la BD
    dropped = search(groq_client, q="habitatge", drop=[ai[0]]).json()
    assert ai[0] not in dropped["terms"]["ai"]
    with Session(get_engine()) as s:
        assert s.exec(select(SearchExpansion)).one().model == "model-de-prova"
        assert s.exec(select(AIDecisionLog).where(AIDecisionLog.task == "search_expansion")).one().provider == "groq"


@respx.mock
def test_ai_expansion_failure_falls_back_to_synonyms(groq_client):
    respx.post(URL).mock(return_value=httpx.Response(500))
    body = search(groq_client, q="lloguer").json()
    assert body["terms"]["ai"] == [] and body["outlets"]


@respx.mock
def test_query_expansion_cannot_eat_the_headline_budget(groq_client, monkeypatch):
    """Les cerques del públic només poden gastar una quarta part del pressupost diari; la resta és per analitzar titulars."""
    monkeypatch.setenv("ANGLE_AI_DAILY_REQUESTS", "8")
    config_mod.get_settings.cache_clear()
    route = respx.post(URL).mock(return_value=httpx.Response(200, json={"choices": [{"message": {"content": '{"terms": ["pisos"]}'}}]}))
    for word in ["habitatge", "lloguer", "rodalies", "atur", "energia", "sanitat"]:
        search(groq_client, q=word)
    assert route.call_count == 2  # 8 // 4


def test_expansion_terms_drop_language_tags_and_repeats():
    raw = {"terms": ["Donald Trump (Català)", "Trump (EEUU)", "Donald Trump", "aranzels", "aranceles", "Casa Blanca"]}
    assert SV._clean_terms(raw, "Trump") == ["Donald Trump", "aranzels", "aranceles", "Casa Blanca"]
