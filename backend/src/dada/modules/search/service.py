"""Cercador de posicionament (ADR 0018): cerca un tema entre titulars i entradetes (FTS5 + sinònims ca/es + ampliació per IA
amb cau) i resumeix, per mitjà, des de quin angle en parla i on cau als dos eixos, amb els titulars com a prova.

Dues capes separades: la classificació general del mitjà (`auto_classification.effective_value`) i la mitjana dels titulars
trobats. Mai es presenta la segona com la línia editorial del mitjà (docs/ai-act/com-s-explica.md).
"""

from __future__ import annotations

import logging
import re
import time
from collections import Counter
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import or_, text
from sqlmodel import Session, col, func, select

from dada.core.config import Settings, get_settings
from dada.core.synonyms import synonyms
from dada.core.text import STOPWORDS, normalize
from dada.domain.models import Article, ArticleAngle, Outlet, SearchExpansion
from dada.modules.press.auto_classification import effective_value, published_map
from dada.modules.search.ai_engine import EngineError, GroqEngine
from dada.modules.search.angles import ANGLE_LABELS
from dada.modules.search.scheduler import expansion_allowed, log_call

log = logging.getLogger(__name__)

NOTICE = ("Aproximat i assistit per IA: mostra com en parlen aquests titulars, no la línia editorial del mitjà. "
          "Cada posició porta el titular que la justifica.")
MAX_HEADLINES = 300
MAX_PER_OUTLET = 30
MIN_SCORED = 3
MAX_AI_TERMS = 8
EXPANSION_DAYS = 7
CACHE_S = 300
AI_ENGINES = ("groq", "ollama", "demo")
EXPANSION_PROMPT = "search-expansion-v2"
EXPANSION_SYSTEM = ('Ets un documentalista de premsa. Per a la consulta de l\'usuari, dona fins a 8 termes de cerca relacionats '
                    '(sinònims, conceptes i temes propers, i la traducció), en català i castellà, de 1 a 3 paraules cadascun, '
                    'sense parèntesis ni etiquetes d\'idioma i sense repetir la consulta. '
                    'Respon només amb JSON {"terms": [...]}')

_cache: dict[tuple, tuple[float, SearchOut]] = {}


class AxisOut(BaseModel):
    value: float | None
    n: int
    note: str | None = None


class HeadlineOut(BaseModel):
    article_id: int
    title: str
    url: str
    published_at: datetime
    angles: list[str]
    esquerra_dreta: int | None
    nacional: int | None
    evidence: str
    engine: str
    ai_assisted: bool


class AngleShare(BaseModel):
    angle: str
    label: str
    pct: float


class OutletResult(BaseModel):
    slug: str
    name: str
    n: int
    angles: list[AngleShare]
    indeterminate: int
    pending: int
    axes: dict[str, AxisOut]
    general: dict[str, int | None]
    headlines: list[HeadlineOut]


class MapPoint(BaseModel):
    slug: str
    name: str
    esquerra_dreta: float
    nacional: float
    n: int


class SearchOut(BaseModel):
    query: str
    terms: dict[str, list[str]]
    days: int
    total: int
    pending: int
    outlets: list[OutletResult]
    map: list[MapPoint]
    notice: str = NOTICE


def clear_cache() -> None:
    _cache.clear()


def _query_words(q: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", normalize(q)) if w not in STOPWORDS and len(w) >= 2] or \
        re.findall(r"[a-z0-9]+", normalize(q))


def synonym_terms(words: list[str]) -> list[str]:
    """Formes del mateix grup de sinònims i dels temes d'afinitat (config/synonyms.yaml), sense les paraules de la consulta."""
    syn = synonyms()
    by_canon: dict[str, set[str]] = {}
    for form, canon in syn.forms.items():
        by_canon.setdefault(canon, set()).add(form)
    by_topic: dict[str, set[str]] = {}
    for canon, topics in syn.topic_terms.items():
        for t in topics:
            by_topic.setdefault(t, set()).add(canon)
    out: list[str] = []
    for w in words:
        canon = syn.canonical(w)
        related = {canon} | {c for t, cs in by_topic.items() if canon in cs or t == w for c in cs}
        for c in sorted(related):
            out += sorted(by_canon.get(c, {c}))
    return [t for t in dict.fromkeys(out) if t not in words][:24]


def _clean_terms(raw: object, q: str) -> list[str]:
    if not isinstance(raw, dict) or not isinstance(raw.get("terms"), list):
        return []
    seen = {normalize(q)}
    out = []
    for t in raw["terms"]:
        if not isinstance(t, str):
            continue
        t = " ".join(t.split())
        if not 2 <= len(t) <= 40 or normalize(t) in seen or any(c in t for c in "()[]{}:"):  # sense etiquetes d'idioma
            continue
        seen.add(normalize(t))
        out.append(t)
    return out[:MAX_AI_TERMS]


def ai_terms(session: Session, q: str, settings: Settings, engine: GroqEngine | None = None, now: datetime | None = None) -> list[str]:
    """Termes relacionats proposats per la IA, de la cau (≤ 7 dies) o d'una crida nova si hi ha motor i pressupost."""
    now = now or datetime.now(UTC)
    key = " ".join(_query_words(q))[:100]
    row = session.get(SearchExpansion, key)
    if row is not None and (row.created_at.replace(tzinfo=row.created_at.tzinfo or UTC)) > now - timedelta(days=EXPANSION_DAYS):
        return _clean_terms({"terms": row.terms or []}, q)  # també filtra termes desats amb una versió anterior del prompt
    engine = engine or GroqEngine(settings)
    if not engine.available or not expansion_allowed(session, settings, now):
        return []
    try:
        raw = engine.complete_json(EXPANSION_SYSTEM, q.strip())
    except EngineError as exc:
        log.info("Ampliació de la consulta no disponible: %s", exc)
        return []
    terms = _clean_terms(raw, q)
    log_call(session, "search_expansion", engine.model, EXPANSION_PROMPT, q.strip(), raw if isinstance(raw, dict) else {})
    row = row or SearchExpansion(query=key)
    row.terms, row.model, row.created_at = terms, (engine.model or "")[:80], now
    session.add(row)
    session.commit()
    return terms


def _fts_phrase(term: str) -> str:
    return '"' + " ".join(re.findall(r"[a-z0-9]+", normalize(term))) + '"'


def _match_ids(session: Session, groups: list[list[str]], extra: list[str], since: datetime) -> list[int]:
    """Ids d'articles (els més recents primer) que contenen cada paraula de la consulta (o un sinònim) o algun terme de la IA."""
    groups = [[t for t in g if re.findall(r"[a-z0-9]+", normalize(t))] for g in groups]
    groups = [g for g in groups if g]
    extra = [t for t in extra if re.findall(r"[a-z0-9]+", normalize(t))]
    if not groups and not extra:
        return []
    if session.get_bind().dialect.name == "sqlite":
        parts = []
        if groups:
            parts.append(" AND ".join("(" + " OR ".join(_fts_phrase(t) for t in g) + ")" for g in groups))
        parts += [_fts_phrase(t) for t in extra]
        q = " OR ".join(f"({p})" for p in parts)
        rows = session.exec(text(
            "SELECT a.id FROM article_fts JOIN article a ON a.id = article_fts.rowid "
            "WHERE article_fts MATCH :q AND a.published_at >= :since ORDER BY a.published_at DESC"
        ), params={"q": q, "since": since}).all()
        return [r[0] for r in rows]
    conds = [or_(col(Article.title).ilike(f"%{t}%"), col(Article.summary).ilike(f"%{t}%")) for g in groups for t in g]
    conds += [or_(col(Article.title).ilike(f"%{t}%"), col(Article.summary).ilike(f"%{t}%")) for t in extra]
    return list(session.exec(select(Article.id).where(or_(*conds), col(Article.published_at) >= since)
                             .order_by(col(Article.published_at).desc())).all())


def _axis(values: list[int]) -> AxisOut:
    if len(values) < MIN_SCORED:
        return AxisOut(value=None, n=len(values), note="pocs titulars")
    return AxisOut(value=round(sum(values) / len(values) * 2) / 2, n=len(values))


def search(session: Session, q: str, *, days: int = 90, drop_terms: set[str] | frozenset[str] = frozenset(),
           settings: Settings | None = None, engine: GroqEngine | None = None, now: datetime | None = None) -> SearchOut:
    settings = settings or get_settings()
    now = now or datetime.now(UTC)
    dropped = {normalize(t) for t in drop_terms}
    key = (" ".join(_query_words(q)), days, tuple(sorted(dropped)))
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]

    words = _query_words(q)
    syn_terms = [t for t in synonym_terms(words) if normalize(t) not in dropped]
    ai = [t for t in ai_terms(session, q, settings, engine, now) if normalize(t) not in dropped]
    # cada paraula de la consulta (o un dels seus sinònims) ha d'aparèixer; els termes de la IA amplien la cerca
    groups = [[w, *[t for t in synonym_terms([w]) if normalize(t) not in dropped]] for w in words]
    ids = _match_ids(session, groups, ai, now - timedelta(days=days))
    total = len(ids)
    ids = ids[:MAX_HEADLINES]

    rows = session.exec(
        select(Article, Outlet, ArticleAngle).join(Outlet, Outlet.id == Article.outlet_id)
        .join(ArticleAngle, ArticleAngle.article_id == Article.id, isouter=True).where(col(Article.id).in_(ids))
        .order_by(col(Article.published_at).desc())
    ).all() if ids else []
    published = published_map(session)
    by_outlet: dict[int, list] = {}
    outlets: dict[int, Outlet] = {}
    for art, outlet, ang in rows:
        by_outlet.setdefault(outlet.id, []).append((art, ang))
        outlets[outlet.id] = outlet

    results: list[OutletResult] = []
    for oid, items in by_outlet.items():
        outlet = outlets[oid]
        primary = Counter((ang.angles or ["indeterminat"])[0] if ang else "indeterminat" for _a, ang in items)
        indeterminate = primary.pop("indeterminat", 0)
        determined = sum(primary.values())
        shares = [AngleShare(angle=k, label=ANGLE_LABELS.get(k, k), pct=round(v * 100 / determined, 1))
                  for k, v in primary.most_common()] if determined else []
        scored = [ang for _a, ang in items if ang and ang.engine in AI_ENGINES]
        axes = {axis: _axis([getattr(a, axis) for a in scored if getattr(a, axis) is not None]) for axis in ("esquerra_dreta", "nacional")}
        heads = [HeadlineOut(
            article_id=art.id, title=art.title, url=art.url, published_at=art.published_at,
            angles=(ang.angles if ang else ["indeterminat"]), esquerra_dreta=ang.esquerra_dreta if ang else None,
            nacional=ang.nacional if ang else None, evidence=ang.evidence if ang else "",
            engine=ang.engine if ang else "rules", ai_assisted=bool(ang and ang.engine in ("groq", "ollama")),
        ) for art, ang in items[:MAX_PER_OUTLET]]
        results.append(OutletResult(
            slug=outlet.slug, name=outlet.name, n=len(items), angles=shares, indeterminate=indeterminate,
            pending=sum(1 for _a, ang in items if not ang or ang.engine == "rules"), axes=axes,
            general={axis: effective_value(outlet, axis, published) for axis in ("esquerra_dreta", "nacional")}, headlines=heads,
        ))
    results.sort(key=lambda r: (-r.n, r.name))
    points = [MapPoint(slug=r.slug, name=r.name, esquerra_dreta=r.axes["esquerra_dreta"].value, nacional=r.axes["nacional"].value,
                       n=min(r.axes["esquerra_dreta"].n, r.axes["nacional"].n))
              for r in results if r.axes["esquerra_dreta"].value is not None and r.axes["nacional"].value is not None]
    out = SearchOut(query=q.strip(), terms={"synonyms": syn_terms, "ai": ai}, days=days, total=total,
                    pending=sum(r.pending for r in results), outlets=results, map=points)
    _cache[key] = (time.monotonic(), out)
    return out


def stats(session: Session) -> dict:
    """Quants titulars tenen ja l'anàlisi d'IA (per a la UI i la transparència)."""
    rows = dict(session.exec(select(ArticleAngle.engine, func.count()).group_by(ArticleAngle.engine)).all())
    return {"total": sum(rows.values()), "ai": sum(v for k, v in rows.items() if k in AI_ENGINES), "pending": rows.get("rules", 0)}
