"""Ingesta de notícies per RSS (live) o fixtures (demo).

Drets d'autor: només es desen titular, entradeta (truncada), URL, data i mitjà. Mai el cos de
l'article; mai es toquen murs de pagament; sempre s'enllaça a l'original.
"""

import calendar
import hashlib
import html
import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import httpx
from sqlmodel import Session, select

from dada.core.config import Settings, get_settings
from dada.core.event_bus import event_bus
from dada.domain.models import Article, Outlet, SourceHealth, utcnow

log = logging.getLogger(__name__)

SUMMARY_MAX_CHARS = 400
# Capçaleres estàndard d'un lector RSS; l'User-Agent és el honest de la configuració (mai se suplanta un navegador)
FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "ref_src", "cmpid", "ocid"}
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


@dataclass(slots=True)
class RawItem:
    title: str
    url: str
    summary: str
    published_at: datetime  # UTC (tz-aware)
    synthetic: bool = False


class FeedSource(Protocol):
    def fetch(self, outlet: Outlet) -> list[RawItem]: ...


# Una font es dona per caiguda a partir d'aquests errors seguits (amb ingesta cada 15 min, ~45 min sense dades)
FAILING_AFTER = 3
# Mentre segueixi caiguda, es torna a avisar als logs cada N passades (~6 h)
REWARN_EVERY = 24


def _error_code(exc: Exception) -> str:
    """Codi curt de l'error, sense URL ni text de la resposta (no es desa res de tercers)."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return type(exc).__name__


# --- Normalització ----------------------------------------------------------------------------


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def clean_text(text: str, max_chars: int | None = None) -> str:
    text = html.unescape(_TAG_RE.sub(" ", text or ""))
    text = _WS_RE.sub(" ", text).strip()
    if max_chars and len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def title_hash(title: str) -> str:
    norm = unicodedata.normalize("NFKD", title.lower())
    norm = "".join(c for c in norm if not unicodedata.combining(c))
    norm = re.sub(r"[^a-z0-9]+", " ", norm).strip()
    return hashlib.sha1(norm.encode()).hexdigest()[:20]


# --- Fonts ------------------------------------------------------------------------------------


class FixtureSource:
    """Mode demo: titulars sintètics de `data/fixtures/headlines.json` (sense xarxa)."""

    def __init__(self, fixtures_dir: Path):
        self._path = fixtures_dir / "headlines.json"
        self._items: dict[str, list[dict]] | None = None

    def _load(self) -> dict[str, list[dict]]:
        if self._items is None:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            grouped: dict[str, list[dict]] = {}
            for it in data["items"]:
                grouped.setdefault(it["outlet"], []).append(it)
            self._items = grouped
        return self._items

    def fetch(self, outlet: Outlet) -> list[RawItem]:
        now = datetime.now(UTC).replace(microsecond=0)
        items = []
        for it in self._load().get(outlet.slug, []):
            title = it["title"]
            items.append(
                RawItem(
                    title=title,
                    # URL sintètica estable: el mateix titular no es duplica en reingerir.
                    url=f"https://demo.dada.invalid/{outlet.slug}/{title_hash(title)}",
                    summary=it.get("summary", ""),
                    published_at=now - timedelta(hours=it["hours_ago"]),
                    synthetic=True,
                )
            )
        return items


class LiveRssSource:
    """Mode live: RSS públic amb httpx + feedparser, amb ETag/Last-Modified per respectar els servidors."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._cache_dir = settings.cache_dir / "feeds"
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self.errors: dict[str, list[str]] = {}  # errors de l'última passada per mitjà (codis curts)

    def _discovery(self):
        from dada.modules.press.discovery import (
            PortadaDiscovery,  # import tardà: discovery depèn d'aquest mòdul
        )

        if getattr(self, "_portada", None) is None:
            self._portada = PortadaDiscovery(self._settings)
        return self._portada

    def _cache_file(self, url: str) -> Path:
        return self._cache_dir / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".json")

    def _fetch_feed(self, client: httpx.Client, url: str) -> bytes | None:
        cache_file = self._cache_file(url)
        meta: dict = {}
        if cache_file.exists():
            meta = json.loads(cache_file.read_text(encoding="utf-8"))
        headers = {}
        if meta.get("etag"):
            headers["If-None-Match"] = meta["etag"]
        if meta.get("last_modified"):
            headers["If-Modified-Since"] = meta["last_modified"]
        resp = client.get(url, headers=headers)
        if resp.status_code == 304:
            return None
        resp.raise_for_status()
        cache_file.write_text(
            json.dumps(
                {"etag": resp.headers.get("etag"), "last_modified": resp.headers.get("last-modified")}
            ),
            encoding="utf-8",
        )
        return resp.content

    def fetch(self, outlet: Outlet) -> list[RawItem]:
        items: list[RawItem] = []
        with httpx.Client(
            timeout=self._settings.http_timeout_s,
            headers={"User-Agent": self._settings.http_user_agent, "Accept": FEED_ACCEPT},
            follow_redirects=True,
        ) as client:
            errors: list[str] = []
            for feed in outlet.feeds:
                if feed.get("tipus") == "portada_html":
                    items.extend(self._discovery().discover(outlet.slug, feed["url"], outlet.language))
                    continue
                try:
                    content = self._fetch_feed(client, feed["url"])
                except httpx.HTTPError as exc:
                    log.warning("RSS %s (%s): %s", outlet.slug, feed["url"], _error_code(exc))
                    errors.append(_error_code(exc))
                    continue
                if content is None:  # 304: no hi ha res de nou, però la font respon
                    continue
                parsed = parse_feed(content)
                if not parsed:
                    errors.append("feed sense entrades")
                items.extend(parsed)
        # Si cap feed del mitjà ha respost bé, la passada compta com a error (ho llegeix `ingest_outlet`)
        self.errors[outlet.slug] = errors if errors and not items and len(errors) == len(outlet.feeds) else []
        return items


def parse_feed(content: bytes) -> list[RawItem]:
    parsed = feedparser.parse(content)
    items = []
    for entry in parsed.entries:
        title = clean_text(entry.get("title", ""))
        link = entry.get("link")
        if not title or not link:
            continue
        ts = entry.get("published_parsed") or entry.get("updated_parsed")
        published = datetime.fromtimestamp(calendar.timegm(ts), UTC) if ts else None
        items.append(
            RawItem(
                title=title,
                url=link,
                summary=clean_text(entry.get("summary", ""), SUMMARY_MAX_CHARS),
                published_at=published or datetime.now(UTC),
            )
        )
    return items


def get_source(settings: Settings | None = None) -> FeedSource:
    settings = settings or get_settings()
    return FixtureSource(settings.fixtures_dir) if settings.is_demo else LiveRssSource(settings)


# --- Ingesta ----------------------------------------------------------------------------------


def record_health(session: Session, outlet: Outlet, error: str | None, items: int) -> SourceHealth:
    """Desa el resultat de la passada. Avisa als logs (WARNING) quan una font acumula `FAILING_AFTER` errors seguits."""
    health = session.get(SourceHealth, outlet.id) or SourceHealth(outlet_id=outlet.id)
    now = utcnow()
    health.last_attempt_at = now
    if error is None:
        if health.consecutive_failures >= FAILING_AFTER:
            log.info("Font %s recuperada després de %d errors seguits", outlet.slug, health.consecutive_failures)
        health.last_success_at, health.last_error = now, None
        health.consecutive_failures, health.last_items = 0, items
    else:
        health.last_error = error[:120]
        health.consecutive_failures += 1
        n = health.consecutive_failures
        if n >= FAILING_AFTER and (n - FAILING_AFTER) % REWARN_EVERY == 0:
            log.warning("FONT CAIGUDA: %s porta %d passades sense dades (%s)", outlet.slug, n, health.last_error)
    session.add(health)
    return health


def ingest_outlet(session: Session, outlet: Outlet, source: FeedSource) -> dict[str, int]:
    stats = {"fetched": 0, "new": 0, "duplicates": 0}
    try:
        raw_items = source.fetch(outlet)
    except Exception as exc:
        log.exception("Ingesta fallida per a %s", outlet.slug)
        record_health(session, outlet, _error_code(exc), 0)
        session.commit()
        return {**stats, "error": 1}
    errors = getattr(source, "errors", {}).get(outlet.slug) or []
    record_health(session, outlet, "; ".join(dict.fromkeys(errors)) or None, len(raw_items))

    for raw in raw_items:
        stats["fetched"] += 1
        if store_item(session, outlet, raw) is None:
            stats["duplicates"] += 1
        else:
            stats["new"] += 1
    session.commit()
    return stats


def existing_article_id(session: Session, outlet_id: int, url: str, title: str) -> int | None:
    """Id de l'article que ja tenim (mateixa URL o mateix titular al mateix mitjà), si n'hi ha."""
    return session.exec(
        select(Article.id).where(
            (Article.url == canonicalize_url(url)) | ((Article.outlet_id == outlet_id) & (Article.title_hash == title_hash(title)))
        )
    ).first()


def store_item(session: Session, outlet: Outlet, raw: RawItem) -> Article | None:
    """Desa només metadades públiques (titular, entradeta, URL, data). None si ja existia (mateixa URL o titular)."""
    if existing_article_id(session, outlet.id, raw.url, raw.title) is not None:
        return None
    url = canonicalize_url(raw.url)
    thash = title_hash(raw.title)
    article = Article(
        outlet_id=outlet.id, url=url, title=clean_text(raw.title), summary=clean_text(raw.summary, SUMMARY_MAX_CHARS),
        language=outlet.language, published_at=raw.published_at, title_hash=thash, is_synthetic=raw.synthetic,
    )
    session.add(article)
    session.flush()
    return article


def ingest_all(session: Session, source: FeedSource | None = None) -> dict:
    source = source or get_source()
    outlets = list(session.exec(select(Outlet).where(Outlet.active)).all())
    # El descobriment de portades espera ≥ 5 s per petició: va al final perquè no endarrereixi els mitjans amb RSS
    outlets.sort(key=lambda o: any(f.get("tipus") == "portada_html" for f in (o.feeds or [])))
    per_outlet = {o.slug: ingest_outlet(session, o, source) for o in outlets}
    totals = {
        k: sum(s.get(k, 0) for s in per_outlet.values()) for k in ("fetched", "new", "duplicates")
    }
    log.info("Ingesta completada: %s", totals)
    if totals["new"]:
        event_bus.publish("articles.ingested", totals)
    return {"totals": totals, "outlets": per_outlet}


def rebase_demo_dates(session: Session, fixtures_dir: Path) -> int:
    """Mode demo: reajusta les dates dels titulars sintètics a «ara - hours_ago», perquè la
    finestra d'anàlisi (72 h) no els deixi enrere si l'app s'arrenca dies després del seed."""
    data = json.loads((fixtures_dir / "headlines.json").read_text(encoding="utf-8"))
    hours = {
        f"https://demo.dada.invalid/{it['outlet']}/{title_hash(it['title'])}": it["hours_ago"]
        for it in data["items"]
    }
    now = datetime.now(UTC).replace(microsecond=0)
    changed = 0
    for a in session.exec(select(Article).where(Article.is_synthetic)).all():
        h = hours.get(a.url)
        if h is not None:
            new = now - timedelta(hours=h)
            if abs((a.published_at - new).total_seconds()) > 60:
                a.published_at = new
                session.add(a)
                changed += 1
    session.commit()
    return changed
