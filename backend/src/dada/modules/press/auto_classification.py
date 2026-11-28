"""Classificació AUTOMÀTICA de mitjans (ADR 0016): el model de Ground News adaptat — diverses fonts independents, mitjana publicada
sola, i una persona només intervé quan salta un avís.

Fonts per eix (cadascuna −3..+3): audiència (CEO), enfocament dels titulars per la IA local, Wikidata i lèxic marcat.
Regles de publicació:
- calen **≥ 2 fonts** i que **coincideixin** (diferència màxima ≤ 1 punt); valor = mitjana ponderada, arrodonida;
- la **primera** vegada es publica sola; un **canvi ≥ 1 punt** respecte del valor publicat es reté fins que una persona l'accepta;
- si no hi ha prou fonts o no coincideixen, es manté el valor anterior (o el de la revisió humana) i surt un avís.
El valor publicat és el que fan servir la cobertura per bandes i el Blindspot; el YAML humà queda com a referència i com a reserva.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlmodel import Session, col, func, select

from dada.ai import local_jobs
from dada.core.config import Settings, get_settings
from dada.domain.models import Article, Outlet, OutletAutoClassification, OutletFramingScore
from dada.modules.press import audience
from dada.modules.press.proposals import AXES, build_proposals, load_signals

log = logging.getLogger(__name__)
WEIGHTS = {"audiencia": 0.4, "ia": 0.3, "wikidata": 0.15, "lexic": 0.15}
MAX_SPREAD = 1
AI_MIN_TOPICS = 10
AI_WINDOW_DAYS = 90
NOTICE = "classificació automàtica — fonts: audiència (CEO), IA local sobre titulars, Wikidata i lèxic"


class AutoOut(BaseModel):
    outlet_slug: str
    axis: str
    published_value: int | None
    computed_value: int | None
    status: str
    confidence: str
    alert: str | None
    sources: dict
    published_at: datetime | None
    computed_at: datetime


def _round(x: float) -> int:
    import math

    r = math.floor(abs(x) + 0.5)
    return max(-3, min(3, r if x >= 0 else -r))


def ai_signal(session: Session, slug: str, axis: str, *, now: datetime | None = None) -> dict | None:
    since = (now or datetime.now(UTC)) - timedelta(days=AI_WINDOW_DAYS)
    rows = session.exec(select(func.avg(OutletFramingScore.value), func.count(func.distinct(OutletFramingScore.cluster_id))).where(
        OutletFramingScore.outlet_slug == slug, OutletFramingScore.axis == axis, col(OutletFramingScore.created_at) >= since,
    )).one()
    mean, topics = rows
    if mean is None or topics < AI_MIN_TOPICS:
        return None
    # La IA puntua cada titular respecte als altres del mateix tema: la mitjana es dilueix cap a 0 → s'amplia ×2
    return {"value": _round(float(mean) * 2), "mean": round(float(mean), 3), "topics": int(topics)}


def _confidence(n_sources: int, spread: int) -> str:
    if n_sources >= 3 and spread <= 1:
        return "alta"
    if n_sources >= 2 and spread <= 1:
        return "mitjana"
    return "baixa" if n_sources else "sense dades"


def compute(session: Session, settings: Settings | None = None, *, now: datetime | None = None) -> list[OutletAutoClassification]:
    settings = settings or get_settings()
    now = now or datetime.now(UTC)
    cfg_aud = audience.load_audience_config(settings.config_dir)
    snap, aud_origin = audience.snapshot(settings)
    proposals = {p.slug: p for p in build_proposals(session, settings, use_cache=False)}
    existing = {(r.outlet_slug, r.axis): r for r in session.exec(select(OutletAutoClassification))}
    out: list[OutletAutoClassification] = []
    for slug, prop in proposals.items():
        for axis in AXES:
            axis_prop = next(a for a in prop.axes if a.axis == axis)
            sources: dict[str, dict] = {}
            if (aud := audience.axis_value(snap, slug, axis, cfg_aud)) is not None:
                sources["audiencia"] = {**aud, "origin": aud_origin}
            if (ai := ai_signal(session, slug, axis, now=now)) is not None:
                sources["ia"] = ai
            if axis_prop.wikidata.value is not None:
                sources["wikidata"] = {"value": axis_prop.wikidata.value, "url": axis_prop.wikidata.url,
                                       "labels": [m.label for m in axis_prop.wikidata.matches]}
            if axis_prop.text.value is not None:
                sources["lexic"] = {"value": axis_prop.text.value, "hits": axis_prop.text.hits}
            row = existing.get((slug, axis)) or OutletAutoClassification(outlet_slug=slug, axis=axis)
            values = [s["value"] for s in sources.values()]
            spread = (max(values) - min(values)) if values else 0
            row.sources, row.computed_at = sources, now
            row.confidence = _confidence(len(values), spread)
            if len(values) < 2:
                row.computed_value = values[0] if values else None
                row.status = "retingut" if row.published_value is not None else "sense_dades"
                row.alert = f"Només hi ha {len(values)} font{'s' if len(values) != 1 else ''}: cal com a mínim 2 per publicar."
            elif spread > MAX_SPREAD:
                total = sum(WEIGHTS[k] for k in sources)
                row.computed_value = _round(sum(WEIGHTS[k] * s["value"] for k, s in sources.items()) / total)
                row.status = "retingut" if row.published_value is not None else "sense_dades"
                row.alert = "Les fonts no coincideixen (" + ", ".join(f"{k} {s['value']:+d}" for k, s in sources.items()) + ")."
            else:
                total = sum(WEIGHTS[k] for k in sources)
                row.computed_value = _round(sum(WEIGHTS[k] * s["value"] for k, s in sources.items()) / total)
                if row.published_value is None or row.published_value == row.computed_value:
                    if row.published_value is None:
                        row.published_at = now
                    row.published_value, row.status, row.alert = row.computed_value, "publicat", None
                else:
                    row.status = "retingut"
                    row.alert = (f"Canvi proposat de {row.published_value:+d} a {row.computed_value:+d}: "
                                 "es manté l'anterior fins que el confirmis.")
            session.add(row)
            out.append(row)
    session.commit()
    return out


def accept(session: Session, slug: str, axis: str) -> OutletAutoClassification:
    """L'única intervenció humana: confirmar un valor retingut (el calculat) perquè es publiqui."""
    row = session.exec(select(OutletAutoClassification).where(
        OutletAutoClassification.outlet_slug == slug, OutletAutoClassification.axis == axis)).first()
    if row is None or row.computed_value is None:
        raise ValueError("No hi ha cap valor calculat per confirmar.")
    row.published_value, row.status, row.alert, row.published_at = row.computed_value, "publicat", None, datetime.now(UTC)
    session.add(row)
    session.commit()
    return row


def published_map(session: Session) -> dict[tuple[str, str], int]:
    return {(r.outlet_slug, r.axis): r.published_value for r in session.exec(
        select(OutletAutoClassification).where(col(OutletAutoClassification.published_value).is_not(None)))}


def effective_value(outlet: Outlet, axis: str, published: dict[tuple[str, str], int]) -> int | None:
    """Valor que fa servir el producte: l'automàtic publicat; si no n'hi ha, el de la revisió humana (YAML)."""
    if (outlet.slug, axis) in published:
        return published[(outlet.slug, axis)]
    return ((outlet.spectrum or {}).get(axis) or {}).get("valor")


def schedule_framing(session: Session, settings: Settings | None = None, *, now: datetime | None = None,
                     max_topics: int = 40) -> int:
    """Encua per a la IA local els temes recents que cobreixen ≥ 3 mitjans i que encara no s'han puntuat."""
    settings = settings or get_settings()
    if not local_jobs.enabled(settings):
        return 0
    now = now or datetime.now(UTC)
    done = set(session.exec(select(OutletFramingScore.cluster_id).distinct()).all())
    rows = session.exec(
        select(Article, Outlet).join(Outlet, Outlet.id == Article.outlet_id)
        .where(col(Article.published_at) >= now - timedelta(days=7), col(Article.cluster_id).is_not(None), col(Outlet.active).is_(True))
        .order_by(col(Article.published_at).desc())
    ).all()
    by_cluster: dict[int, dict[str, Article]] = {}
    for art, outlet in rows:
        if art.cluster_id in done:
            continue
        by_cluster.setdefault(art.cluster_id, {}).setdefault(outlet.slug, art)  # el titular més recent de cada mitjà
    clusters = [
        {"cluster_id": cid, "headlines": [{"slug": slug, "title": a.title, "summary": (a.summary or "")[:300]} for slug, a in arts.items()]}
        for cid, arts in by_cluster.items() if len(arts) >= 3
    ][:max_topics]
    if clusters:
        local_jobs.enqueue_outlet_framing(session, clusters, ref=f"framing:{now:%Y-%m-%d}")
    return len(clusters)


def weekly(session: Session, settings: Settings | None = None) -> dict:
    """Tasca setmanal: actualitza l'audiència (mensual), encua la IA local i recalcula la classificació."""
    settings = settings or get_settings()
    audience.refresh(settings)
    queued = schedule_framing(session, settings)
    rows = compute(session, settings)
    alerts = sum(1 for r in rows if r.alert and r.status == "retingut")
    log.info("Classificació automàtica: %s valors, %s avisos, %s temes encuats per a la IA local", len(rows), alerts, queued)
    return {"values": len(rows), "alerts": alerts, "framing_topics_queued": queued}


def as_out(row: OutletAutoClassification) -> AutoOut:
    return AutoOut(**row.model_dump(include=set(AutoOut.model_fields)))


__all__ = ["NOTICE", "accept", "as_out", "compute", "effective_value", "load_signals", "published_map", "weekly"]
