"""Extractor de notícies per URL: metadades bàsiques (titular, autor, data, mitjà) i text, sense dependències de tercers.

Només stdlib (HTMLParser) més els ajudants de `press/discovery.py`. El cos és DADES NO FIABLES i només viu en memòria:
mai no es desa (regla 5 del projecte, ADR 0010). Si la pàgina és de pagament o no té text prou llarg, es diu clarament
i s'analitza només el que és públic (titular + entradeta + paràgrafs visibles); sempre es pot enganxar el text a mà.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime

from dada.modules.press.discovery import MAX_PAGE_CHARS, _as_str, _MetaParser, _parse_date, _walk
from dada.modules.press.ingestion import clean_text
from dada.modules.validator.safe_fetch import AccessOutcome, FetchResult

MIN_PARAGRAPH_CHARS = 40
MIN_BODY_CHARS = 400
MAX_PARAGRAPHS = 400
MAX_SUMMARY_CHARS = 400
_SKIP_TAGS = frozenset(
    {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "template", "iframe", "button",
     "select", "svg", "figcaption", "dialog"}
)
_BOILERPLATE_RE = re.compile(
    r"^(llegeix també|llegiu també|lee también|lea también|read more|subscriu|suscr[ií]be|més informació|"
    r"te pot interessar|et pot interessar|publicitat|publicidad|advertisement|comparteix|comparte)\b",
    re.IGNORECASE,
)
_PAYWALL_TIERS = {"locked", "premium", "subscriber", "subscribers"}


class _ArticleParser(_MetaParser):
    """Afegeix al parser de metadades la recollida de paràgrafs (<p>) de l'<article>, <main> o, si no, de tot el document."""

    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self._article_depth = 0
        self._main_depth = 0
        self._p: list[str] | None = None
        self.articles: list[list[str]] = []
        self.main: list[str] = []
        self.other: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        super().handle_starttag(tag, attrs)
        if tag in _SKIP_TAGS:
            self._flush()
            self._skip += 1
        elif tag == "article":
            if self._article_depth == 0:
                self.articles.append([])
            self._article_depth += 1
        elif tag == "main":
            self._main_depth += 1
        elif tag == "p" and not self._skip:
            self._flush()
            self._p = []
        elif tag == "br" and self._p is not None:
            self._p.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "br" and self._p is not None:  # <br/> no passa per handle_starttag + handle_endtag
            self._p.append(" ")
        elif tag not in _SKIP_TAGS and tag not in {"article", "main", "p"}:
            super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        super().handle_endtag(tag)
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag == "article":
            self._flush()
            self._article_depth = max(0, self._article_depth - 1)
        elif tag == "main":
            self._flush()
            self._main_depth = max(0, self._main_depth - 1)
        elif tag == "p":
            self._flush()

    def handle_data(self, data: str) -> None:
        super().handle_data(data)
        if self._p is not None and not self._skip and not self._in_ld:
            self._p.append(data)

    def _flush(self) -> None:
        if self._p is None:
            return
        text = clean_text("".join(self._p))
        self._p = None
        if len(text) < MIN_PARAGRAPH_CHARS or _BOILERPLATE_RE.match(text):
            return
        if self._article_depth and self.articles:
            self.articles[-1].append(text)
        elif self._main_depth:
            self.main.append(text)
        else:
            self.other.append(text)

    def paragraphs(self) -> list[str]:
        self._flush()
        candidates = [max(self.articles, key=lambda ps: sum(map(len, ps)), default=[]), self.main, self.other]
        for c in candidates:
            if sum(map(len, c)) >= MIN_BODY_CHARS:
                return c[:MAX_PARAGRAPHS]
        return max(candidates, key=lambda ps: sum(map(len, ps)))[:MAX_PARAGRAPHS]


@dataclass
class ExtractedArticle:
    url: str | None
    title: str
    summary: str = ""
    author: str | None = None
    published_at: datetime | None = None
    site_name: str | None = None
    paragraphs: list[str] = field(default_factory=list)  # cos: només en memòria, mai no es desa
    paywall: bool = False
    paywall_reason: str | None = None
    limited: bool = False  # només titular/entradeta (+ el text visible, si n'hi ha)

    @property
    def body(self) -> str:
        return "\n\n".join(self.paragraphs)

    @property
    def analysis_text(self) -> str:
        """El que passa pel pipeline: el cos si n'hi ha prou; sinó, titular + entradeta (el que és públic)."""
        if self.paragraphs:
            return self.body
        return ". ".join(p.rstrip(". ") for p in (self.title, self.summary) if p) + "." if (self.title or self.summary) else ""


@dataclass
class ArticleExtraction:
    outcome: AccessOutcome
    message: str
    article: ExtractedArticle | None = None

    @property
    def needs_manual(self) -> bool:
        return self.outcome != AccessOutcome.OK


def _names(value) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() and not value.lower().startswith(("http://", "https://")) else []
    if isinstance(value, dict):
        return _names(value.get("name"))
    if isinstance(value, list):
        return [n for v in value[:4] for n in _names(v)]
    return []


def _is_false(value) -> bool:
    return value is False or (isinstance(value, str) and value.strip().lower() == "false")


def _article_node(parser: _MetaParser) -> tuple[dict, str | None]:
    """Primer node JSON-LD *Article amb titular; i el motiu de paywall si algun node declara contingut no gratuït."""
    article: dict = {}
    reason: str | None = None
    for blob in parser.jsonld:
        try:
            data = json.loads(blob)
        except (ValueError, RecursionError):
            continue
        for node in _walk(data):
            if "isAccessibleForFree" in node and _is_false(node["isAccessibleForFree"]):
                reason = "La pàgina declara que el contingut no és d'accés lliure (schema.org isAccessibleForFree=false)."
            kinds = node.get("@type")
            kinds = kinds if isinstance(kinds, list) else [kinds]
            if not article and _as_str(node.get("headline")) and any(isinstance(k, str) and k.endswith("Article") for k in kinds):
                article = node
    return article, reason


def extract_article(fetch: FetchResult) -> ArticleExtraction:
    """Converteix una descàrrega correcta en metadades i text. Si la descàrrega ha fallat, ho retorna tal qual (sense article)."""
    if not fetch.ok:
        return ArticleExtraction(fetch.outcome, fetch.message)
    html = fetch.html[:MAX_PAGE_CHARS]
    parser = _ArticleParser()
    parser.feed(html)
    parser.close()
    node, ld_paywall = _article_node(parser)
    meta = parser.meta

    title = clean_text(_as_str(node.get("headline")) or meta.get("og:title") or parser.title)
    summary = clean_text(meta.get("og:description") or meta.get("description") or "", MAX_SUMMARY_CHARS)
    authors = _names(node.get("author")) or _names(meta.get("author")) or _names(meta.get("article:author"))
    publisher = node.get("publisher")
    site = (_names(publisher)[:1] or [meta.get("og:site_name", "")])[0] or None
    published = _parse_date(node.get("datePublished")) or _parse_date(meta.get("article:published_time"))

    tier = (meta.get("article:content_tier") or "").strip().lower()
    reason = ld_paywall or ("La pàgina marca el contingut com a de pagament (article:content_tier)." if tier in _PAYWALL_TIERS else None)
    paragraphs = parser.paragraphs()
    art = ExtractedArticle(
        url=fetch.url, title=title, summary=summary, author=", ".join(authors[:3]) or None, published_at=published,
        site_name=clean_text(site) if site else None, paragraphs=paragraphs, paywall=reason is not None, paywall_reason=reason,
    )
    if reason:
        art.limited = True
        return ArticleExtraction(
            AccessOutcome.PAYWALL,
            f"{reason} No se salta cap mur de pagament: només s'analitza el text visible públicament i l'entradeta. "
            "Pots enganxar el text complet al qual tinguis accés legítim.",
            art,
        )
    if sum(map(len, paragraphs)) < MIN_BODY_CHARS:
        art.limited = True
        if not title and not paragraphs:
            return ArticleExtraction(AccessOutcome.INSUFFICIENT, "No s'ha trobat cap text a la pàgina.", None)
        return ArticleExtraction(
            AccessOutcome.INSUFFICIENT,
            "La pàgina no ofereix prou text (pot ser de pagament, carregar-se amb JavaScript o estar protegida). "
            "S'analitza només el que és públic; pots enganxar el text complet.",
            art,
        )
    return ArticleExtraction(AccessOutcome.OK, "", art)


def article_from_text(title: str, text: str, url: str | None = None) -> ExtractedArticle:
    """Mode manual: la persona facilita el titular i el text (p. ex. si el mitjà bloqueja o és de pagament)."""
    paragraphs = [clean_text(p) for p in re.split(r"\n\s*\n", text or "") if clean_text(p)]
    return ExtractedArticle(url=url, title=clean_text(title), paragraphs=paragraphs[:MAX_PARAGRAPHS])
