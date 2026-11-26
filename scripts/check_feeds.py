"""Comprova els RSS reals de cada mitjà del catàleg (només lectura; una petició GET per feed).

Ús:  backend\\.venv\\Scripts\\python scripts\\check_feeds.py [--discover] [slug ...]
  --discover   si un feed falla, intenta trobar-ne un a la portada (<link rel="alternate">)
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

import feedparser  # noqa: E402
import httpx  # noqa: E402

from dada.core.config import get_settings  # noqa: E402
from dada.modules.press.catalog import load_outlet_configs  # noqa: E402

# Capçaleres estàndard d'un lector RSS (UA honest de la configuració; mai no se suplanta un navegador)
FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"

LINK_RE = re.compile(
    r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*>', re.IGNORECASE
)
HREF_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)


def check(client: httpx.Client, url: str) -> tuple[bool, str]:
    try:
        r = client.get(url)
    except httpx.HTTPError as exc:
        return False, f"{type(exc).__name__}: {exc}"
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    parsed = feedparser.parse(r.content)
    if not parsed.entries:
        return False, "resposta sense entrades (no és un feed vàlid?)"
    return True, f"{len(parsed.entries)} entrades"


def check_portada(client: httpx.Client, url: str, user_agent: str) -> tuple[bool, str]:
    """Descobriment respectuós: robots.txt permet la portada, la portada respon 200 i hi ha enllaços d'article."""
    from dada.modules.press.discovery import _MetaParser
    from dada.modules.press.robots import from_status

    parts = httpx.URL(url)
    r = client.get(f"{parts.scheme}://{parts.host}/robots.txt")
    rules = from_status(r.status_code, r.text, user_agent.split("/", 1)[0].lower())
    if not rules.allowed(parts.path or "/"):
        return False, f"robots.txt ({r.status_code}) no permet la portada"
    page = client.get(url)
    if page.status_code != 200:
        return False, f"portada HTTP {page.status_code}"
    parser = _MetaParser()
    parser.feed(page.text)
    n = sum(1 for h in parser.links if h.endswith(".html") and not h.endswith(".amp.html"))
    return n > 0, f"{n} enllaços d'article; Crawl-delay {rules.crawl_delay or '-'}"


def discover(client: httpx.Client, homepage: str) -> list[str]:
    try:
        html = client.get(homepage).text
    except httpx.HTTPError:
        return []
    out = []
    for tag in LINK_RE.findall(html):
        m = HREF_RE.search(tag)
        if m:
            out.append(str(httpx.URL(homepage).join(m.group(1))))
    return out


def main(argv: list[str]) -> int:
    do_discover = "--discover" in argv
    only = {a for a in argv if not a.startswith("--")}
    settings = get_settings()
    configs = [c for c in load_outlet_configs(settings.config_dir) if not only or c.slug in only]
    failures = 0
    with httpx.Client(
        timeout=settings.http_timeout_s,
        headers={"User-Agent": settings.http_user_agent, "Accept": FEED_ACCEPT},
        follow_redirects=True,
    ) as client:
        for cfg in configs:
            if not cfg.feeds:
                print(f"SENSE {cfg.slug:<18} (sense RSS públic documentat) -> {cfg.sense_rss or 'cap motiu documentat!'}")
                if not cfg.sense_rss:
                    failures += 1
            for feed in cfg.feeds:
                if feed.tipus == "portada_html":
                    ok, msg = check_portada(client, feed.url, settings.http_user_agent)
                    print(f"{'OK  ' if ok else 'FAIL'} {cfg.slug:<18} {feed.url}  -> {msg} (portada_html)")
                    failures += 0 if ok else 1
                    continue
                ok, msg = check(client, feed.url)
                print(f"{'OK  ' if ok else 'FAIL'} {cfg.slug:<18} {feed.url}  -> {msg}")
                if not ok:
                    failures += 1
                    if do_discover and cfg.web:
                        for cand in discover(client, cfg.web)[:3]:
                            print(f"       candidat: {cand}")
    print(f"\n{len(configs)} mitjans revisats, {failures} feeds amb problemes")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
