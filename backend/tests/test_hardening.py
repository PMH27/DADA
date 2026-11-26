"""Reforç dels casos límit i de seguretat detectats a la revisió (code-reviewer / tdd-guide): robots, descobriment, captura, focus."""

import json
import time
from datetime import UTC, datetime

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from dada.core.config import ROOT, Settings
from dada.core.db import get_engine
from dada.core.synonyms import load_synonyms
from dada.domain.models import Article
from dada.modules.press.discovery import PortadaDiscovery, extract_metadata, safe_canonical
from dada.modules.press.focus import build_focus_config, classify_focus
from dada.modules.press.robots import from_status, parse_robots

ROBOTS = "User-agent: *\nCrawl-delay: 5\nDisallow: /login\nDisallow: /*_*.html\n"
HEADERS = {"X-DADA-Client": "capture"}
PORTADA = "<html><body>" + "".join(f'<a href="/politica/a{i}.html">x</a>' for i in range(30)) + "</body></html>"


def _article(title="Titular", extra_head="", body="COS SECRET"):
    return (f'<html><head><meta property="og:title" content="{title}"><meta property="og:description" content="Entradeta">'
            f"{extra_head}</head><body>{body}</body></html>")


class Clock:
    def __init__(self):
        self.now, self.sleeps = 1000.0, []

    def time(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(s)
        self.now += s


def _disc(tmp_path, clock, **cfg):
    s = Settings(cache_dir=tmp_path, discovery_min_delay_s=5.0, discovery_max_articles=cfg.pop("max_articles", 15), **cfg)
    return PortadaDiscovery(s, client=httpx.Client(), sleep=clock.sleep, clock=clock.time)


# ------------------------------------------------------------------ robots.py


@pytest.mark.parametrize("value", ["nan", "inf", "-3", "abc", "9999", ""])
def test_invalid_crawl_delay_is_ignored_not_trusted(value):
    assert parse_robots(f"User-agent: *\nCrawl-delay: {value}\n", "dada").crawl_delay is None


def test_valid_crawl_delay_and_missing_one():
    assert parse_robots("User-agent: *\nCrawl-delay: 12\n", "dada").crawl_delay == 12.0
    assert parse_robots("User-agent: *\nDisallow: /x\n", "dada").crawl_delay is None


def test_bom_and_crlf_do_not_make_robots_fail_open():
    r = parse_robots("﻿User-agent: *\r\nDisallow: /\r\n", "dada")
    assert not r.allowed("/qualsevol")


def test_agent_match_is_by_token_not_substring_and_groups_can_be_shared():
    assert parse_robots("User-agent: da\nDisallow: /\n", "dada").allowed("/x")  # «da» no és «dada»: no s'hi aplica
    shared = "User-agent: dada\nUser-agent: altre\nDisallow: /privat\n"
    assert not parse_robots(shared, "dada").allowed("/privat") and parse_robots(shared, "dada").allowed("/public")
    assert not parse_robots("USER-AGENT: DADA\nDISALLOW: /x\n", "dada").allowed("/x")  # directives sense distinció de majúscules


def test_anchors_and_wildcards():
    r = parse_robots("User-agent: *\nDisallow: /*.pdf$\nDisallow: /a*b*c\n", "dada")
    assert not r.allowed("/x/y.pdf") and r.allowed("/x/y.pdf?v=1") and r.allowed("/y.pdfx")
    assert not r.allowed("/a1b2c") and r.allowed("/a1c2b")


def test_hostile_pattern_is_linear_not_redos():
    r = parse_robots("User-agent: *\nDisallow: /" + "*a" * 200 + "b\n", "dada")
    t0 = time.perf_counter()
    assert r.allowed("/" + "a" * 5000)
    assert time.perf_counter() - t0 < 1.0


def test_empty_200_allows_and_410_allows_and_other_statuses_deny():
    assert from_status(200, "", "dada").allowed("/x") and from_status(410, "", "dada").allowed("/x")
    for status in (401, 403, 451, 500):
        assert not from_status(status, "", "dada").allowed("/x")


# ------------------------------------------------------------------ discovery.py


@pytest.mark.parametrize(("robots_delay", "expected"), [(12, 12.0), (1, 5.0)])
def test_crawl_delay_larger_than_minimum_wins_and_smaller_loses(tmp_path, robots_delay, expected):
    with respx.mock:
        respx.get("https://www.publico.es/robots.txt").respond(200, text=f"User-agent: *\nCrawl-delay: {robots_delay}\n")
        respx.get("https://www.publico.es/").respond(200, html=PORTADA)
        respx.route(host="www.publico.es").respond(200, html=_article())
        clock = Clock()
        _disc(tmp_path, clock).discover("publico", "https://www.publico.es/", max_articles=2)
    assert clock.sleeps
    assert min(clock.sleeps) >= expected - 1e-6 and max(clock.sleeps) <= expected + 1e-6, clock.sleeps


@respx.mock
def test_delay_is_remembered_across_instances_and_robots_is_requested_once(tmp_path):
    robots = respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    respx.route(host="www.publico.es").respond(200, html=_article())
    clock = Clock()
    _disc(tmp_path, clock).discover("publico", "https://www.publico.es/", max_articles=1)
    first_sleeps = len(clock.sleeps)
    clock.now += 0.5  # una instància NOVA 0,5 s després: ha d'esperar igualment (estat persistit al cau)
    _disc(tmp_path, clock).discover("publico", "https://www.publico.es/", max_articles=1)
    assert len(clock.sleeps) > first_sleeps and clock.sleeps[first_sleeps] >= 4.4
    assert robots.call_count == 1  # robots.txt en cau (24 h)


@respx.mock
def test_production_client_sends_honest_user_agent(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    respx.route(host="www.publico.es").respond(200, html=_article())
    s = Settings(cache_dir=tmp_path, discovery_min_delay_s=0.0)
    PortadaDiscovery(s, sleep=lambda _: None).discover("publico", "https://www.publico.es/", max_articles=1)  # client=None: producció
    assert respx.calls and all(c.request.headers["user-agent"] == s.http_user_agent for c in respx.calls)


@respx.mock
def test_blocking_status_on_an_article_stops_the_run_and_pauses_the_outlet(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    art = respx.route(host="www.publico.es", path__regex=r"/politica/.*").respond(403)
    clock = Clock()
    assert _disc(tmp_path, clock).discover("publico", "https://www.publico.es/") == []
    assert art.call_count == 1  # no s'insisteix davant el 403
    again = _disc(tmp_path, clock).discover("publico", "https://www.publico.es/")  # en pausa: ni una petició més
    assert again == [] and art.call_count == 1


@respx.mock
def test_request_budget_caps_404_storms(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    art = respx.route(host="www.publico.es", path__regex=r"/politica/.*").respond(404)
    _disc(tmp_path, Clock()).discover("publico", "https://www.publico.es/", max_articles=2)
    assert art.call_count <= 4  # pressupost dur = 2 × max_articles


@respx.mock
def test_transient_failures_stop_after_three_and_are_not_marked_as_seen(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    art = respx.route(host="www.publico.es", path__regex=r"/politica/.*").mock(side_effect=httpx.ReadTimeout("lent"))
    _disc(tmp_path, Clock()).discover("publico", "https://www.publico.es/")
    seen = json.loads(next(tmp_path.rglob("seen-publico.json")).read_text(encoding="utf-8"))
    assert art.call_count == 3 and not [u for u in seen if "politica" in u]  # es podran tornar a provar


@respx.mock
def test_timeouts_on_robots_return_nothing(tmp_path):
    respx.get("https://www.publico.es/robots.txt").mock(side_effect=httpx.ConnectTimeout("no"))
    front = respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    assert _disc(tmp_path, Clock()).discover("publico", "https://www.publico.es/") == [] and not front.called


@respx.mock
def test_cross_host_redirect_is_not_followed(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(302, headers={"location": "https://altre.example/"})
    other = respx.get("https://altre.example/").respond(200, html=PORTADA)
    assert _disc(tmp_path, Clock()).discover("publico", "https://www.publico.es/") == [] and not other.called


@respx.mock
def test_same_host_redirect_to_a_forbidden_path_is_not_followed(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html='<a href="/politica/a1.html">x</a>')
    respx.get("https://www.publico.es/politica/a1.html").respond(302, headers={"location": "/politica/amb_subratllat.html"})
    target = respx.get("https://www.publico.es/politica/amb_subratllat.html").respond(200, html=_article())
    assert _disc(tmp_path, Clock()).discover("publico", "https://www.publico.es/") == [] and not target.called


@respx.mock
def test_corrupt_cache_files_do_not_break_the_run(tmp_path):
    cache = tmp_path / "portada"
    cache.mkdir()
    for name in ("seen-publico.json", "robots-www.publico.es.json", "last-request.json"):
        (cache / name).write_text("{trunca", encoding="utf-8")
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html='<a href="/politica/a1.html">x</a>')
    respx.get("https://www.publico.es/politica/a1.html").respond(200, html=_article("Bé"))
    assert [i.title for i in _disc(tmp_path, Clock()).discover("publico", "https://www.publico.es/")] == ["Bé"]


@respx.mock
def test_body_text_is_never_persisted_anywhere_in_the_cache(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html='<a href="/politica/a1.html">x</a>')
    respx.get("https://www.publico.es/politica/a1.html").respond(200, html=_article("Bé", body="TEXT-UNIC-DEL-COS"))
    _disc(tmp_path, Clock()).discover("publico", "https://www.publico.es/")
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files and not [p for p in files if "TEXT-UNIC-DEL-COS" in p.read_text(encoding="utf-8", errors="ignore")]


def test_metadata_extraction_survives_wrong_json_ld_types_and_svg_titles():
    ld = '<script type="application/ld+json">{"@type":"NewsArticle","headline":["a","b"],"datePublished":20261125}</script>'
    meta = extract_metadata(f'<html><head><title>Portada</title>{ld}<meta property="og:title" content="OG"></head>'
                            "<body><svg><title>Icona</title></svg></body></html>")
    assert meta["title"] == "a" and meta["published_at"] is None
    assert extract_metadata("<html><head><title>Només</title></head><body><svg><title>Icona</title></svg></body></html>")["title"] == "Només"
    deep = '<script type="application/ld+json">' + "[" * 5000 + "]" * 5000 + "</script>"
    assert extract_metadata(f"<html><head>{deep}<title>T</title></head></html>")["title"] == "T"  # sense RecursionError


def test_canonical_must_be_http_same_host_otherwise_requested_url_is_used():
    page = "https://www.publico.es/politica/a.html"
    assert safe_canonical("/politica/canonic.html", page) == "https://www.publico.es/politica/canonic.html"
    assert safe_canonical("https://evil.example/x.html", page) == page
    assert safe_canonical("javascript:alert(1)", page) == page
    assert safe_canonical("https://user:pw@www.publico.es/x.html", page) == page
    assert safe_canonical(None, page) == page


@respx.mock
def test_future_and_naive_dates_are_clamped_or_assumed_utc(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html='<a href="/politica/a1.html">x</a>')
    respx.get("https://www.publico.es/politica/a1.html").respond(
        200, html=_article(extra_head='<meta property="article:published_time" content="2099-01-01T00:00:00">'))
    (item,) = _disc(tmp_path, Clock()).discover("publico", "https://www.publico.es/")
    assert item.published_at <= datetime.now(UTC)


# ------------------------------------------------------------------ capture.py


@pytest.fixture
def local(settings_env):
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c:
        yield c


BASE = {"title": "El paro baja al 10,9 % en España", "summary": "Resum.", "url": "https://www.publico.es/economia/paro-baja.html"}


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pw@www.publico.es/a.html",  # credencials: mai es desen
        "https://www.publico.es@evil.example/a.html",  # el host real és evil.example
        "https://elperiodico.com.malicios.example/a.html",
        "https://malicioselperiodico.com/a.html",
        "https://www.publico.es.evil.example/a.html",
    ],
)
def test_capture_rejects_credentials_and_look_alike_domains(local, url):
    assert local.post("/api/segments", json={**BASE, "url": url}, headers=HEADERS).status_code == 422
    with Session(get_engine()) as s:
        assert not s.exec(select(Article).where(Article.title == BASE["title"])).all()


@pytest.mark.parametrize("base_url", ["http://127.0.0.1:8100", "http://[::1]:8100", "http://localhost"])
def test_capture_accepts_every_local_host_spelling(settings_env, base_url):
    from dada.main import create_app

    with TestClient(create_app(), base_url=base_url) as c:
        assert c.post("/api/segments", json=BASE, headers=HEADERS).status_code == 200


@pytest.mark.parametrize("host", ["http://localhost.attacker.test", "http://127.0.0.1.nip.io"])
def test_capture_rejects_local_looking_hosts(settings_env, host):
    from dada.main import create_app

    with TestClient(create_app(), base_url=host) as c:
        assert c.post("/api/segments", json=BASE, headers=HEADERS).status_code == 403


def test_capture_rejects_wrong_header_value_and_null_origin(local):
    assert local.post("/api/segments", json=BASE, headers={"X-DADA-Client": "altre"}).status_code == 403
    assert local.post("/api/segments", json=BASE, headers={**HEADERS, "Origin": "null"}).status_code == 403


def test_naive_and_future_dates_are_clamped_to_now(local):
    for i, when in enumerate(["2099-01-01T00:00:00", "2099-01-01T00:00:00+14:00", "0001-01-01T00:00:00Z"]):
        body = {**BASE, "title": f"El paro baixa {i} punts a Espanya", "url": f"https://www.publico.es/a{i}.html", "published_at": when}
        r = local.post("/api/segments", json=body, headers=HEADERS)
        assert r.status_code == 200, r.text
        with Session(get_engine()) as s:
            art = s.exec(select(Article).where(Article.id == r.json()["article_id"])).one()
            assert 2000 < art.published_at.year < 2099


def test_html_title_is_cleaned_and_html_only_title_is_rejected(local):
    r = local.post("/api/segments", json={**BASE, "title": "<b>El paro</b> &amp; més", "url": "https://www.publico.es/b.html"}, headers=HEADERS)
    assert r.status_code == 200
    with Session(get_engine()) as s:
        assert s.exec(select(Article).where(Article.id == r.json()["article_id"])).one().title == "El paro & més"
    assert local.post("/api/segments", json={**BASE, "title": "<b></b>", "url": "https://www.publico.es/c.html"}, headers=HEADERS).status_code == 422


def test_same_headline_with_another_url_is_a_duplicate_with_the_right_id(local):
    first = local.post("/api/segments", json=BASE, headers=HEADERS).json()
    again = local.post("/api/segments", json={**BASE, "url": "https://www.publico.es/economia/altra-url.html"}, headers=HEADERS).json()
    assert again["status"] == "duplicate" and again["article_id"] == first["article_id"]


def test_failure_after_saving_keeps_the_article_and_reports_it(local, monkeypatch):
    from dada.modules.press import capture

    def boom(*a, **k):
        raise RuntimeError("fallada simulada")

    monkeypatch.setattr(capture, "verify_text", boom)
    monkeypatch.setattr(capture, "process_articles", boom)
    r = local.post("/api/segments", json=BASE, headers=HEADERS)
    assert r.status_code == 200 and r.json()["status"] == "new" and "Verificador" in r.json()["notice"]
    with Session(get_engine()) as s:
        assert s.exec(select(Article).where(Article.id == r.json()["article_id"])).one()


def test_input_limits_and_invalid_dates(local):
    assert local.post("/api/segments", json={**BASE, "title": "t" * 301}, headers=HEADERS).status_code == 422
    assert local.post("/api/segments", json={**BASE, "url": "https://www.publico.es/" + "a" * 2000}, headers=HEADERS).status_code == 422
    assert local.post("/api/segments", json={**BASE, "published_at": "ahir"}, headers=HEADERS).status_code == 422
    assert local.post("/api/segments", json={**BASE, "outlet_slug": "no-existeix"}, headers=HEADERS).status_code == 422
    assert local.post("/api/segments", json={**BASE, "outlet_slug": "publico"}, headers=HEADERS).status_code == 200


def test_preflight_from_the_allowed_origin_is_granted(local):
    r = local.options(
        "/api/segments",
        headers={"Origin": "http://localhost:5180", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-dada-client"},
    )
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5180"  # control positiu del test de l'origen aliè


# ------------------------------------------------------------------ focus.py


SYN = load_synonyms(ROOT / "config" / "synonyms.yaml")


def test_focus_config_errors_are_explicit():
    with pytest.raises(ValueError, match="etiqueta"):
        build_focus_config({"enfocaments": {"a": {"termes": ["x"]}}}, SYN)
    with pytest.raises(ValueError, match="patró invàlid"):
        build_focus_config({"enfocaments": {"a": {"etiqueta": "A", "patrons": [{"etiqueta": "p", "regex": "("}]}}}, SYN)
    cfg = build_focus_config({"enfocaments": {"a": {"etiqueta": "A", "termes": None}}}, SYN)  # `termes:` buit al YAML
    assert classify_focus("qualsevol cosa", "", cfg, SYN).primary == "indeterminat"
    assert classify_focus("res", "", build_focus_config({}, SYN), SYN).primary == "indeterminat"


@pytest.mark.parametrize(
    "headline",
    [
        "El partit de futbol acaba amb empat",  # «partit» ja no és declaració política
        "Els recursos hídrics baixen als embassaments",
        "Medalla de bronze per a l'atacant del Barça",
        "L'assegurança del cotxe puja en renovar-la",
        "Anunci de Nadal d'una loteria",
    ],
)
def test_ambiguous_words_do_not_decide_the_focus_on_their_own(headline):
    assert classify_focus(headline).primary == "indeterminat"


def test_summary_that_repeats_the_title_term_does_not_count_twice():
    cfg = build_focus_config({"enfocaments": {"c": {"etiqueta": "C", "termes": ["huelga"]}}, "min_puntuacio": 1}, SYN)
    r = classify_focus("Huelga", "Una huelga", cfg, SYN)
    assert r.scores["c"] == 2.0  # només el titular (pes 2): l'entradeta no repeteix el mateix terme


def test_euro_amounts_are_detected():
    assert classify_focus("L'ajut puja a 400 € al mes").primary == "dada_xifra"
