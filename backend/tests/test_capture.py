"""Captura des del navegador (Opció A, ADR 0009): endpoint local segur que només accepta metadades públiques."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from dada.core.db import get_engine
from dada.domain.models import Article, TextSegment

HEADERS = {"X-DADA-Client": "capture"}
PAYLOAD = {
    "title": "El paro baja al 10,9 % en el tercer trimestre de 2026 en España",
    "summary": "Según el INE, la tasa de paro en España es del 10,9 % el tercer trimestre del 2026.",
    "url": "https://www.publico.es/economia/paro-baja-tercer-trimestre.html?utm_source=tw#x",
    "published_at": "2026-11-25T21:56:10+01:00",
}


@pytest.fixture
def local(settings_env):
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c:
        yield c


def test_capture_runs_the_headline_through_the_pipeline(local):
    r = local.post("/api/segments", json=PAYLOAD, headers=HEADERS)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "new" and out["outlet_slug"] == "publico"
    assert out["url"] == "https://www.publico.es/economia/paro-baja-tercer-trimestre.html"  # sense utm ni fragment
    assert out["segments"] >= 1 and out["claims"] >= 1 and out["check_worthy"] >= 1
    with Session(get_engine()) as s:
        art = s.exec(select(Article).where(Article.id == out["article_id"])).one()
        assert art.title == PAYLOAD["title"] and art.summary.startswith("Según el INE") and not art.is_synthetic
        segs = s.exec(select(TextSegment).where(TextSegment.source_type == "browser_capture")).all()
        assert segs and all(x.source_ref == out["url"] for x in segs)
        assert "".join(x.text for x in segs).startswith(PAYLOAD["title"])  # només titular + entradeta


def test_second_capture_is_a_duplicate_and_stores_nothing(local):
    first = local.post("/api/segments", json=PAYLOAD, headers=HEADERS).json()
    again = local.post("/api/segments", json=PAYLOAD, headers=HEADERS).json()
    assert again["status"] == "duplicate" and again["article_id"] == first["article_id"] and again["segments"] == 0


def test_requires_custom_header_local_host_and_allowed_origin(settings_env):
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c:
        assert c.post("/api/segments", json=PAYLOAD).status_code == 403  # sense X-DADA-Client (un formulari d'un altre web)
        bad = c.post("/api/segments", json=PAYLOAD, headers={**HEADERS, "Origin": "https://malicios.example"})
        assert bad.status_code == 403
        ok = c.post("/api/segments", json=PAYLOAD, headers={**HEADERS, "Origin": "http://localhost:5180"})
        assert ok.status_code == 200
    with TestClient(create_app(), base_url="http://exemple.attacker.test") as rebinding:  # DNS rebinding
        assert rebinding.post("/api/segments", json=PAYLOAD, headers=HEADERS).status_code == 403


def test_preflight_from_a_foreign_site_is_not_granted(local):
    r = local.options(
        "/api/segments",
        headers={"Origin": "https://malicios.example", "Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "x-dada-client,content-type"},
    )
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize(
    ("patch", "status"),
    [
        ({"url": "https://web-qualsevol.example/noticia.html"}, 422),  # no és d'un mitjà del catàleg
        ({"url": "javascript:alert(1)//www.publico.es"}, 422),
        ({"url": "file:///etc/passwd"}, 422),
        ({"outlet_slug": "el-pais"}, 422),  # la URL és de Público
        ({"body": "Text sencer de l'article"}, 422),  # el cos no és un camp acceptat
        ({"text": "Text sencer"}, 422),
        ({"title": " "}, 422),
        ({"summary": "x" * 1300}, 422),
    ],
)
def test_rejects_unknown_domains_schemes_and_article_bodies(local, patch, status):
    r = local.post("/api/segments", json={**PAYLOAD, **patch}, headers=HEADERS)
    assert r.status_code == status, r.text
    with Session(get_engine()) as s:
        assert not s.exec(select(TextSegment).where(TextSegment.source_type == "browser_capture")).all()


def test_el_periodico_can_be_captured_from_the_users_browser(local):
    r = local.post(
        "/api/segments",
        json={"title": "Los alquileres suben un 8 % en Barcelona durante 2026", "url": "https://www.elperiodico.com/es/barcelona/alquileres-suben.html"},
        headers=HEADERS,
    )
    assert r.status_code == 200 and r.json()["outlet_slug"] == "el-periodico"


def test_future_dates_are_clamped_to_now(local):
    r = local.post("/api/segments", json={**PAYLOAD, "published_at": "2099-01-01T00:00:00Z"}, headers=HEADERS)
    assert r.status_code == 200
    with Session(get_engine()) as s:
        art = s.exec(select(Article).where(Article.id == r.json()["article_id"])).one()
        assert art.published_at.year < 2099
