"""Descobriment respectuós d'una portada pública (mitjans sense RSS, p. ex. Público).

Regles (no negociables, veure ADR 0009):
- User-Agent honest de la configuració; mai no se suplanta un navegador ni es reintenta amb un altre UA.
- S'obeeix robots.txt (incloent comodins com `/*_*.html`) i s'espera com a mínim `max(Crawl-delay, discovery_min_delay_s)`
  entre peticions al mateix host, també entre execucions (l'últim instant es persisteix al cau).
- Pressupost dur de peticions per passada (2 × `discovery_max_articles`). Davant 403/406/429/503 s'atura la passada i el mitjà queda
  en pausa 1 h: no s'insisteix mai contra un bloqueig. Si robots.txt o la portada no responen 200, no es fa res.
- Les redireccions només se segueixen dins el mateix host i si robots.txt permet la ruta final.
- Només s'extreuen metadades públiques (titular, entradeta, URL, data); el cos de l'article es descarta sobre la marxa i
  mai es desa. No es salta cap mur de pagament ni WAF.
"""

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from dada.core.config import Settings
from dada.modules.press.ingestion import RawItem, canonicalize_url, clean_text
from dada.modules.press.robots import RobotsRules, deny_all, from_status

log = logging.getLogger(__name__)

ROBOTS_TTL_S = 24 * 3600
ROBOTS_ERROR_TTL_S = 3600  # un 5xx transitori no inhabilita el descobriment tot un dia
SEEN_TTL_S = 7 * 24 * 3600  # una URL ja consultada no es torna a baixar durant aquest temps
COOLDOWN_S = 3600  # pausa després d'un bloqueig explícit (403/406/429/503)
BLOCKING_STATUSES = {403, 406, 429, 503}
MAX_PAGE_CHARS = 2_000_000
MAX_CONSECUTIVE_FAILURES = 3
MAX_REDIRECTS = 3
_ARTICLE_PATH_RE = re.compile(r"^/[^?#]+\.html$", re.IGNORECASE)
_RUN_LOCK = threading.Lock()  # una sola passada alhora (ingesta manual + programada no s'encavallen)
COOLDOWN_KEY = "__cooldown_until__"


class _MetaParser(HTMLParser):
    """Recull només <meta>, <title> (no el d'un <svg>), <link rel=canonical>, <a href> i JSON-LD; la resta s'ignora."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.links: list[str] = []
        self.canonical: str | None = None
        self.title = ""
        self.jsonld: list[str] = []
        self._in_title = False
        self._title_done = False
        self._svg_depth = 0
        self._in_ld = False
        self._ld_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "svg":
            self._svg_depth += 1
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key and "content" in a and key not in self.meta:
                self.meta[key] = a["content"]
        elif tag == "link" and a.get("rel", "").lower() == "canonical" and a.get("href"):
            self.canonical = a["href"]
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "title" and not self._svg_depth and not self._title_done:
            self._in_title = True
        elif tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._in_ld, self._ld_buf = True, []

    def handle_endtag(self, tag: str) -> None:
        if tag == "svg" and self._svg_depth:
            self._svg_depth -= 1
        elif tag == "title" and self._in_title:
            self._in_title, self._title_done = False, True
        elif tag == "script" and self._in_ld:
            self._in_ld = False
            self.jsonld.append("".join(self._ld_buf))

    def handle_data(self, data: str) -> None:
        if self._in_ld:
            self._ld_buf.append(data)
        elif self._in_title:
            self.title += data


def _walk(node, depth: int = 0):
    if depth > 20:  # JSON-LD molt niuat: no es baixa més
        return
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v, depth + 1)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v, depth + 1)


def _as_str(value) -> str | None:
    """Un valor de JSON-LD que pot ser text, una llista de textos o qualsevol cosa: només es fa servir si és text."""
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, str)), None)
    return value if isinstance(value, str) and value.strip() else None


def _parse_date(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        d = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)


def _bare_host(netloc: str) -> str:
    h = netloc.lower().rsplit("@", 1)[-1]
    return h[4:] if h.startswith("www.") else h


def safe_canonical(candidate: str | None, page_url: str) -> str:
    """URL canònica només si és http(s) i del mateix host que la pàgina demanada; sinó, la pàgina demanada."""
    if candidate:
        full = urlsplit(urljoin(page_url, candidate.strip()))
        if full.scheme in {"http", "https"} and not full.username and _bare_host(full.netloc) == _bare_host(urlsplit(page_url).netloc):
            return full.geturl()
    return page_url


def extract_metadata(html: str) -> dict:
    """Titular, entradeta, URL canònica (sense validar) i data d'una pàgina d'article. Només metadades públiques."""
    p = _MetaParser()
    p.feed(html[:MAX_PAGE_CHARS])
    ld_article: dict = {}
    for blob in p.jsonld:
        try:
            data = json.loads(blob)
        except (ValueError, RecursionError):
            continue
        for node in _walk(data):
            kind = node.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if _as_str(node.get("headline")) and any(isinstance(k, str) and k.endswith("Article") for k in kinds):
                ld_article = node
                break
        if ld_article:
            break
    title = _as_str(ld_article.get("headline")) or p.meta.get("og:title") or p.title
    summary = p.meta.get("og:description") or p.meta.get("description") or ""  # no el «description» d'autors del JSON-LD
    published = _parse_date(ld_article.get("datePublished")) or _parse_date(p.meta.get("article:published_time"))
    return {"title": clean_text(title or ""), "summary": clean_text(summary), "canonical": p.canonical, "published_at": published}


class PortadaDiscovery:
    def __init__(
        self, settings: Settings, client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time,
    ):
        self._s = settings
        self._client = client
        self._sleep = sleep
        self._clock = clock
        self._dir = settings.cache_dir / "portada"
        self._dir.mkdir(parents=True, exist_ok=True)
        self._last_file = self._dir / "last-request.json"

    # --- estat persistent (tolerant a fitxers corruptes) ------------------------------------------
    @staticmethod
    def _read_json(path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _last_request(self, host: str) -> float | None:
        v = self._read_json(self._last_file).get(host)
        return float(v) if isinstance(v, int | float) else None

    def _mark_request(self, host: str) -> None:
        data = self._read_json(self._last_file)
        data[host] = self._clock()
        self._last_file.write_text(json.dumps(data), encoding="utf-8")

    # --- HTTP -------------------------------------------------------------------------------------
    def _http(self) -> httpx.Client:
        return self._client or httpx.Client(
            timeout=self._s.http_timeout_s, headers={"User-Agent": self._s.http_user_agent, "Accept": "text/html"},
            follow_redirects=False,
        )

    def _get(
        self, client: httpx.Client, url: str, delay: float, allowed: Callable[[str], bool] | None = None
    ) -> httpx.Response | None:
        """GET amb espera entre peticions al host. Redireccions només al mateix host (i permeses per robots); sinó, None."""
        origin = urlsplit(url).netloc.lower()
        for _ in range(MAX_REDIRECTS + 1):
            host = urlsplit(url).netloc.lower()
            last = self._last_request(host)
            if last is not None:
                wait = last + delay - self._clock()
                if wait > 0:
                    self._sleep(wait)
            try:
                resp = client.get(url, headers={"Accept": "text/html"}, follow_redirects=False)
            except httpx.HTTPError as exc:
                log.warning("Descobriment %s: %s", url, exc)
                self._mark_request(host)
                return None
            self._mark_request(host)
            if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                nxt = urlsplit(urljoin(url, resp.headers["location"]))
                if nxt.scheme not in {"http", "https"} or nxt.netloc.lower() != origin:
                    log.warning("Descobriment %s: redirecció a un altre host (%s); no es segueix", url, nxt.netloc)
                    return None
                if allowed and not allowed(nxt.path + (f"?{nxt.query}" if nxt.query else "")):
                    log.warning("Descobriment %s: robots.txt no permet la ruta redirigida; no es segueix", url)
                    return None
                url = nxt.geturl()
                continue
            return resp
        return None

    def _robots(self, client: httpx.Client, origin: str) -> RobotsRules:
        cache = self._dir / ("robots-" + re.sub(r"[^A-Za-z0-9.-]", "_", urlsplit(origin).netloc) + ".json")
        agent = self._s.http_user_agent.split("/", 1)[0].lower()
        blob = self._read_json(cache)
        if {"at", "status", "text"} <= blob.keys():
            ttl = ROBOTS_TTL_S if blob["status"] in (200, 404, 410) else ROBOTS_ERROR_TTL_S
            if self._clock() - blob["at"] < ttl:
                return from_status(int(blob["status"]), str(blob["text"]), agent)
        resp = self._get(client, f"{origin}/robots.txt", self._s.discovery_min_delay_s)
        if resp is None:
            return deny_all()
        cache.write_text(json.dumps({"at": self._clock(), "status": resp.status_code, "text": resp.text}), encoding="utf-8")
        return from_status(resp.status_code, resp.text, agent)

    # --- API pública ------------------------------------------------------------------------------
    def discover(self, slug: str, portada_url: str, language: str | None = None, max_articles: int | None = None) -> list[RawItem]:
        if not _RUN_LOCK.acquire(blocking=False):
            log.info("Descobriment %s: ja hi ha una passada en curs; s'omet", slug)
            return []
        try:
            return self._discover(slug, portada_url, self._s.discovery_max_articles if max_articles is None else max_articles)
        finally:
            _RUN_LOCK.release()

    def _discover(self, slug: str, portada_url: str, max_articles: int) -> list[RawItem]:
        parts = urlsplit(portada_url)
        origin = f"{parts.scheme}://{parts.netloc}"
        seen_file = self._dir / f"seen-{slug}.json"
        raw_seen = self._read_json(seen_file)
        now = self._clock()
        cooldown = raw_seen.get(COOLDOWN_KEY)
        if isinstance(cooldown, int | float) and now < cooldown:
            log.info("Descobriment %s: en pausa per un bloqueig recent; s'omet", slug)
            return []
        seen: dict[str, float] = {
            u: t for u, t in raw_seen.items() if u != COOLDOWN_KEY and isinstance(t, int | float) and now - t < SEEN_TTL_S
        }
        if max_articles <= 0:
            return []

        def stop_blocked(status: int, url: str) -> None:
            log.warning("Descobriment %s: %s -> HTTP %s; s'atura la passada i el mitjà queda en pausa", slug, url, status)
            seen[COOLDOWN_KEY] = self._clock() + COOLDOWN_S

        client = self._http()
        try:
            robots = self._robots(client, origin)
            delay = max(robots.crawl_delay or 0.0, self._s.discovery_min_delay_s)
            if not robots.allowed(parts.path or "/"):
                log.warning("Descobriment %s: robots.txt no permet la portada; s'omet", slug)
                return []
            resp = self._get(client, portada_url, delay, robots.allowed)
            if resp is None or resp.status_code != 200:
                status = getattr(resp, "status_code", None)
                if status in BLOCKING_STATUSES:
                    stop_blocked(status, portada_url)
                else:
                    log.warning("Descobriment %s: la portada respon %s; s'omet (cap reintent ni solució alternativa)", slug, status)
                return []
            parser = _MetaParser()
            parser.feed(resp.text[:MAX_PAGE_CHARS])
            host = parts.netloc.lower()
            links: list[str] = []
            for href in parser.links:
                u = urlsplit(urljoin(portada_url, href))
                if u.scheme not in {"http", "https"} or u.netloc.lower() != host or u.username:
                    continue
                if not _ARTICLE_PATH_RE.match(u.path) or u.path.lower().endswith(".amp.html"):
                    continue
                full = f"{u.scheme}://{u.netloc}{u.path}"
                if full not in links and robots.allowed(u.path):
                    links.append(full)

            items: list[RawItem] = []
            budget = max_articles * 2  # pressupost dur de peticions d'article per passada
            failures = 0
            for url in links:
                if len(items) >= max_articles or budget <= 0 or failures >= MAX_CONSECUTIVE_FAILURES:
                    break
                if canonicalize_url(url) in seen:
                    continue
                budget -= 1
                r = self._get(client, url, delay, robots.allowed)
                if r is None or r.status_code in BLOCKING_STATUSES:
                    if r is not None:
                        stop_blocked(r.status_code, url)
                        break
                    failures += 1  # fallada transitòria (xarxa/redirecció): no es marca com a vista
                    continue
                if r.status_code != 200:
                    if r.status_code in (404, 410):
                        seen[canonicalize_url(url)] = self._clock()
                    else:
                        failures += 1
                    continue
                failures = 0
                seen[canonicalize_url(url)] = self._clock()
                ctype = r.headers.get("content-type", "text/html")
                if "html" not in ctype.lower():
                    continue
                try:
                    meta = extract_metadata(r.text)
                except Exception:  # una pàgina estranya no ha d'avortar la passada ni perdre la resta
                    log.exception("Descobriment %s: no s'ha pogut extreure %s", slug, url)
                    continue
                if not meta["title"]:
                    continue
                published = meta["published_at"] or datetime.now(UTC)
                items.append(
                    RawItem(
                        title=meta["title"], url=safe_canonical(meta["canonical"], url), summary=meta["summary"],
                        published_at=min(published, datetime.now(UTC)),
                    )
                )
            return items
        finally:
            seen_file.write_text(json.dumps(seen), encoding="utf-8")
            if self._client is None:
                client.close()
