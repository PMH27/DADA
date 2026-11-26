"""Descàrrega segura del validador: SSRF, robots.txt, bloquejos, límits i User-Agent honest (cap xarxa real: respx)."""

import httpx
import pytest
import respx

from dada.modules.validator.safe_fetch import (
    AccessOutcome,
    FetchRefused,
    FixtureFetcher,
    PageFetcher,
    check_url,
    is_public_address,
)

PUBLIC = "93.184.216.34"
HOSTS = {"www.exemple.cat": [PUBLIC], "altre.cat": ["151.101.1.1"], "intern.exemple.cat": ["10.0.0.5"], "dual.exemple.cat": [PUBLIC, "192.168.1.9"]}


def resolver(host: str, port: int) -> list[str]:
    if host in HOSTS:
        return HOSTS[host]
    raise FetchRefused(f"No s'ha pogut resoldre el domini «{host}».")


HTML = "<html><head><title>x</title></head><body><article><p>" + "text " * 100 + "</p></article></body></html>"


def make(settings, sleeps=None) -> PageFetcher:
    sleeps = sleeps if sleeps is not None else []
    return PageFetcher(settings, client=httpx.Client(), resolver=resolver, sleep=sleeps.append, clock=lambda: 1000.0)


# ----------------------------------------------------------------------------- comprovació de la URL (SSRF)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/x", "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://10.0.0.1/",
    "http://192.168.1.1/", "http://172.16.0.1/", "http://169.254.169.254/latest/meta-data/", "http://0.0.0.0/",
    "http://2130706433/", "http://servidor/", "http://pc.local/", "http://x.internal/", "http://intern.exemple.cat/",
    "http://dual.exemple.cat/",                                         # un sol registre privat ja el descarta
    "file:///etc/passwd", "ftp://www.exemple.cat/", "gopher://www.exemple.cat/", "javascript:alert(1)",
    "https://usuari:clau@www.exemple.cat/", "https://www.exemple.cat:8080/", "https://www.exemple.cat:22/",
    "https://www.exemple.cat/ amb espais", "", "   ", "https://", "https://www.exemple.cat/" + "a" * 2100,
])
def test_check_url_refuses_unsafe(url):
    with pytest.raises(FetchRefused):
        check_url(url, resolver)


def test_check_url_accepts_public():
    assert check_url("https://www.exemple.cat/a?b=1", resolver).hostname == "www.exemple.cat"
    assert check_url("http://8.8.8.8/", resolver).hostname == "8.8.8.8"


def test_is_public_address():
    assert is_public_address("8.8.8.8") and not is_public_address("127.0.0.1") and not is_public_address("::ffff:10.0.0.1")
    assert not is_public_address("no-es-ip") and not is_public_address("224.0.0.1") and not is_public_address("fe80::1%eth0")


def test_unresolvable_domain_is_refused(settings_env):
    r = make(settings_env).fetch("https://no-existeix.cat/x")
    assert r.outcome == AccessOutcome.URL_NOT_ALLOWED


# ----------------------------------------------------------------------------- robots.txt, UA i espera


@respx.mock
def test_ok_fetch_uses_honest_ua_and_waits_between_requests(settings_env):
    robots = respx.get("https://www.exemple.cat/robots.txt").respond(200, text="User-agent: *\nCrawl-delay: 10\nDisallow: /privat")
    page = respx.get("https://www.exemple.cat/article").respond(200, html=HTML)
    sleeps: list[float] = []
    r = make(settings_env, sleeps).fetch("https://www.exemple.cat/article")
    assert r.ok and "text text" in r.html
    for route in (robots, page):
        ua = route.calls.last.request.headers["user-agent"]
        assert ua == settings_env.validator_user_agent and "Mozilla" not in ua
        assert "cookie" not in route.calls.last.request.headers
    assert any(s >= 10 for s in sleeps), "ha d'esperar el Crawl-delay entre robots.txt i la pàgina"


@respx.mock
def test_robots_disallow_blocks_without_requesting_page(settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(200, text="User-agent: *\nDisallow: /privat")
    page = respx.get("https://www.exemple.cat/privat/x").respond(200, html=HTML)
    r = make(settings_env).fetch("https://www.exemple.cat/privat/x")
    assert r.outcome == AccessOutcome.BLOCKED_ROBOTS and not page.called and "enganxar" in r.message


@pytest.mark.parametrize("status", [403, 500, 503])
@respx.mock
def test_robots_error_means_deny_all(settings_env, status):
    respx.get("https://www.exemple.cat/robots.txt").respond(status)
    page = respx.get("https://www.exemple.cat/article").respond(200, html=HTML)
    assert make(settings_env).fetch("https://www.exemple.cat/article").outcome == AccessOutcome.BLOCKED_ROBOTS
    assert not page.called


@respx.mock
def test_missing_robots_allows(settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    respx.get("https://www.exemple.cat/article").respond(200, html=HTML)
    assert make(settings_env).fetch("https://www.exemple.cat/article").ok


# ----------------------------------------------------------------------------- bloquejos: mai s'insisteix


@pytest.mark.parametrize(("status", "outcome"), [
    (401, AccessOutcome.BLOCKED), (403, AccessOutcome.BLOCKED), (406, AccessOutcome.BLOCKED), (429, AccessOutcome.BLOCKED),
    (503, AccessOutcome.BLOCKED), (402, AccessOutcome.PAYWALL), (404, AccessOutcome.NOT_FOUND), (410, AccessOutcome.NOT_FOUND),
    (500, AccessOutcome.HTTP_ERROR),
])
@respx.mock
def test_blocking_statuses_are_reported_and_never_retried(settings_env, status, outcome):
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    page = respx.get("https://www.exemple.cat/article").respond(status, html="<html></html>")
    r = make(settings_env).fetch("https://www.exemple.cat/article")
    assert r.outcome == outcome and r.html is None
    assert page.call_count == 1                                    # cap reintent, cap canvi d'UA
    if outcome in {AccessOutcome.BLOCKED, AccessOutcome.PAYWALL}:
        assert "No se suplanta" in r.message or "No se salta" in r.message


@respx.mock
def test_network_error(settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    respx.get("https://www.exemple.cat/article").mock(side_effect=httpx.ConnectError("boom"))
    assert make(settings_env).fetch("https://www.exemple.cat/article").outcome == AccessOutcome.NETWORK_ERROR


# ----------------------------------------------------------------------------- redireccions, tipus i mida


@respx.mock
def test_redirect_to_other_host_is_not_followed(settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    respx.get("https://www.exemple.cat/a").respond(301, headers={"location": "https://altre.cat/b"})
    other = respx.get("https://altre.cat/b").respond(200, html=HTML)
    r = make(settings_env).fetch("https://www.exemple.cat/a")
    assert r.outcome == AccessOutcome.URL_NOT_ALLOWED and "altre.cat" in r.message and not other.called


@pytest.mark.parametrize("target", ["http://127.0.0.1/admin", "http://169.254.169.254/latest/", "https://intern.exemple.cat/x"])
@respx.mock
def test_redirect_to_private_address_is_refused(settings_env, target):
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    respx.get("https://www.exemple.cat/a").respond(302, headers={"location": target})
    spy = respx.route(url__startswith=target.split("/")[0] + "//" + target.split("/")[2]).respond(200, html=HTML)
    r = make(settings_env).fetch("https://www.exemple.cat/a")
    assert r.outcome == AccessOutcome.URL_NOT_ALLOWED and not spy.called


@respx.mock
def test_same_host_redirect_is_followed_and_checked_against_robots(settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(200, text="User-agent: *\nDisallow: /tancat")
    respx.get("https://www.exemple.cat/a").respond(301, headers={"location": "/b"})
    respx.get("https://www.exemple.cat/b").respond(200, html=HTML)
    assert make(settings_env).fetch("https://www.exemple.cat/a").ok
    respx.get("https://www.exemple.cat/c").respond(301, headers={"location": "/tancat/x"})
    blocked = respx.get("https://www.exemple.cat/tancat/x").respond(200, html=HTML)
    assert make(settings_env).fetch("https://www.exemple.cat/c").outcome == AccessOutcome.BLOCKED_ROBOTS
    assert not blocked.called


@respx.mock
def test_redirect_loop_is_cut(settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    respx.get("https://www.exemple.cat/a").respond(301, headers={"location": "/a"})
    assert make(settings_env).fetch("https://www.exemple.cat/a").outcome == AccessOutcome.HTTP_ERROR


@respx.mock
def test_not_html_and_too_large(settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    respx.get("https://www.exemple.cat/f.pdf").respond(200, content=b"%PDF", headers={"content-type": "application/pdf"})
    assert make(settings_env).fetch("https://www.exemple.cat/f.pdf").outcome == AccessOutcome.NOT_HTML
    settings_env.validator_max_page_bytes = 200
    respx.get("https://www.exemple.cat/gran").respond(200, html="<p>" + "x" * 5000 + "</p>")
    assert make(settings_env).fetch("https://www.exemple.cat/gran").outcome == AccessOutcome.TOO_LARGE


@respx.mock
def test_charset_from_header(settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    respx.get("https://www.exemple.cat/l1").respond(
        200, content="<p>Això és català: ço que és</p>".encode("latin-1", errors="replace"), headers={"content-type": "text/html; charset=iso-8859-1"}
    )
    assert "català" in make(settings_env).fetch("https://www.exemple.cat/l1").html


# ----------------------------------------------------------------------------- mode demo: només fixtures


def test_fixture_fetcher_demo(settings_env):
    f = FixtureFetcher(settings_env)
    assert f.fetch("https://demo.dada.local/economia/atur-baixa").ok
    assert f.fetch("https://demo.dada.local/economia/atur-baixa/").ok                  # barra final
    assert f.fetch("https://demo.dada.local/economia/bloquejat").outcome == AccessOutcome.BLOCKED
    assert f.fetch("https://qualsevol.cat/x").outcome == AccessOutcome.DEMO_OFFLINE      # mai a Internet
    assert f.fetch("file:///etc/passwd").outcome == AccessOutcome.URL_NOT_ALLOWED
