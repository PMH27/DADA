"""robots.txt amb comodins i descobriment respectuós d'una portada (Opció B, ADR 0009): UA honest, Crawl-delay, cap cos desat."""

import httpx
import respx

from dada.core.config import Settings
from dada.modules.press.discovery import PortadaDiscovery, extract_metadata
from dada.modules.press.robots import from_status, parse_robots

ROBOTS = """
User-agent: *
Crawl-delay: 5
Disallow: /login
Disallow: /*_*.html
Disallow: /column/
Allow: /column/publica.html
Sitemap: https://www.publico.es/cupons/sitemap.xml
"""


def test_wildcard_rule_blocks_underscore_pages_only():
    r = parse_robots(ROBOTS, "dada")
    assert r.allowed("/politica/tema-del-dia.html")
    assert not r.allowed("/politica/tema_del_dia.html")  # Disallow: /*_*.html
    assert not r.allowed("/login")
    assert r.crawl_delay == 5.0


def test_longest_match_wins_and_allow_beats_disallow_on_ties():
    r = parse_robots(ROBOTS, "dada")
    assert not r.allowed("/column/altra.html")
    assert r.allowed("/column/publica.html")  # Allow més específic que Disallow: /column/
    assert parse_robots("User-agent: *\nDisallow: /a$\nAllow: /a$", "dada").allowed("/a")
    assert parse_robots("User-agent: *\nDisallow: /a$", "dada").allowed("/ab")  # `$` ancora el final


def test_specific_group_overrides_wildcard_group_and_empty_disallow_allows_all():
    txt = "User-agent: *\nDisallow: /\n\nUser-agent: dada\nDisallow:\n"
    assert parse_robots(txt, "dada").allowed("/qualsevol")
    assert not parse_robots(txt, "altre").allowed("/qualsevol")


def test_unavailable_robots_is_conservative():
    assert from_status(404, "", "dada").allowed("/x")  # sense robots.txt: permès
    for status in (403, 406, 429, 500, 503):
        assert not from_status(status, "", "dada").allowed("/")  # WAF o error: no es toca res


# ------------------------------------------------------------------ descobriment

PORTADA = """<html><head><title>Portada</title></head><body>
<a href="/politica/primer-article.html">A</a>
<a href="https://www.publico.es/economia/segon-article.html?utm=x">B</a>
<a href="/politica/primer-article.html">duplicat</a>
<a href="/politica/amb_subratllat.html">bloquejat per robots</a>
<a href="/politica/versio.amp.html">AMP</a>
<a href="https://altre.example/fora.html">altre domini</a>
<a href="/seccio/">no és un article</a>
<p>CÓS DE LA PORTADA QUE NO S'HA DE DESAR</p></body></html>"""


def _article(title: str, date: str = "2026-11-25T21:56:10+0100") -> str:
    return f"""<html><head><title>{title} | Público</title>
<meta property="og:title" content="{title}"><meta property="og:description" content="Entradeta de {title}">
<link rel="canonical" href="https://www.publico.es/politica/canonic.html">
<script type="application/ld+json">{{"@type":"NewsArticle","headline":"{title}","datePublished":"{date}",
"description":"Biografia de l'autor, no és l'entradeta"}}</script></head>
<body><p>CÓS SENCER DE L'ARTICLE QUE MAI NO S'HA DE DESAR</p></body></html>"""


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.now += s


def _discovery(tmp_path, clock: FakeClock) -> PortadaDiscovery:
    settings = Settings(cache_dir=tmp_path, discovery_min_delay_s=5.0, discovery_max_articles=15)
    return PortadaDiscovery(
        settings, client=httpx.Client(headers={"User-Agent": "DADA/0.1 (prova)"}), sleep=clock.sleep, clock=clock.time
    )


def test_extract_metadata_prefers_article_jsonld_and_ignores_author_description():
    meta = extract_metadata(_article("Titular real"))
    assert meta["title"] == "Titular real"
    assert meta["summary"] == "Entradeta de Titular real"  # og:description, no la biografia de l'autor
    assert meta["published_at"].isoformat() == "2026-11-25T20:56:10+00:00"
    assert meta["canonical"] == "https://www.publico.es/politica/canonic.html"


@respx.mock
def test_discovery_respects_robots_delay_and_stores_only_metadata(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    portada = respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    a1 = respx.get("https://www.publico.es/politica/primer-article.html").respond(200, html=_article("Primer"))
    a2 = respx.get("https://www.publico.es/economia/segon-article.html").respond(200, html=_article("Segon"))
    blocked = respx.get("https://www.publico.es/politica/amb_subratllat.html").respond(200, html=_article("No"))
    amp = respx.get("https://www.publico.es/politica/versio.amp.html").respond(200, html=_article("AMP"))
    clock = FakeClock()

    items = _discovery(tmp_path, clock).discover("publico", "https://www.publico.es/", "es")

    assert [i.title for i in items] == ["Primer", "Segon"]
    assert portada.called and a1.called and a2.called
    assert not blocked.called and not amp.called  # robots.txt i AMP exclosos
    assert all(s >= 5.0 for s in clock.sleeps) and len(clock.sleeps) >= 3  # Crawl-delay entre CADA petició (portada + 2 articles)
    for req in [c.request for c in respx.calls]:
        assert req.headers["user-agent"].startswith("DADA/")  # UA honest, mai un navegador
    blob = repr(items) + "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("seen-*.json"))
    assert "CÓS" not in blob  # el cos no es desa enlloc


@respx.mock
def test_discovery_does_not_refetch_known_urls(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    art = respx.get("https://www.publico.es/politica/primer-article.html").respond(200, html=_article("Primer"))
    respx.get("https://www.publico.es/economia/segon-article.html").respond(200, html=_article("Segon"))
    clock = FakeClock()
    assert len(_discovery(tmp_path, clock).discover("publico", "https://www.publico.es/")) == 2
    again = _discovery(tmp_path, clock).discover("publico", "https://www.publico.es/")
    assert again == [] and art.call_count == 1


@respx.mock
def test_waf_or_forbidden_portada_stops_without_workarounds(tmp_path):
    respx.get("https://www.elperiodico.com/robots.txt").respond(406, text="WAF Forbidden")
    portada = respx.get("https://www.elperiodico.com/").respond(200, html=PORTADA)
    items = _discovery(tmp_path, FakeClock()).discover("el-periodico", "https://www.elperiodico.com/")
    assert items == [] and not portada.called  # robots 406 => tot prohibit: ni tan sols es demana la portada

    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(403, text="no")
    art = respx.get("https://www.publico.es/politica/primer-article.html").respond(200, html=_article("X"))
    assert _discovery(tmp_path, FakeClock()).discover("publico", "https://www.publico.es/") == [] and not art.called


@respx.mock
def test_robots_disallowing_the_front_page_skips_everything(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text="User-agent: *\nDisallow: /\n")
    portada = respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    assert _discovery(tmp_path, FakeClock()).discover("publico", "https://www.publico.es/") == [] and not portada.called


@respx.mock
def test_max_articles_cap(tmp_path):
    respx.get("https://www.publico.es/robots.txt").respond(200, text=ROBOTS)
    respx.get("https://www.publico.es/").respond(200, html=PORTADA)
    respx.get("https://www.publico.es/politica/primer-article.html").respond(200, html=_article("Primer"))
    respx.get("https://www.publico.es/economia/segon-article.html").respond(200, html=_article("Segon"))
    items = _discovery(tmp_path, FakeClock()).discover("publico", "https://www.publico.es/", max_articles=1)
    assert len(items) == 1
