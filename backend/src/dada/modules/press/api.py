from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session, col, func, select

from dada.core.config import get_settings
from dada.core.db import get_session
from dada.core.guards import require_admin
from dada.domain.models import Article, Outlet, OutletClassificationHistory, SourceHealth
from dada.modules.press.catalog import load_spectrum_axes
from dada.modules.press.ingestion import FAILING_AFTER, get_source, ingest_all

router = APIRouter(prefix="/api", tags=["premsa"])


class OutletOut(BaseModel):
    slug: str
    name: str
    country: str
    language: str
    homepage: str | None
    spectrum: dict
    ownership: dict
    status: str
    reviewer: str | None
    active: bool
    article_count: int = 0


class HistoryOut(BaseModel):
    changed_at: datetime
    status: str
    reviewer: str | None
    note: str | None
    spectrum: dict


class OutletDetail(OutletOut):
    feeds: list
    history: list[HistoryOut]


class ArticleOut(BaseModel):
    id: int
    outlet_slug: str
    outlet_name: str
    title: str
    summary: str
    url: str
    published_at: datetime
    is_synthetic: bool


class ArticlePage(BaseModel):
    total: int
    items: list[ArticleOut]


def _counts(session: Session) -> dict[int, int]:
    rows = session.exec(select(Article.outlet_id, func.count()).group_by(Article.outlet_id)).all()
    return {oid: n for oid, n in rows}


def _outlet_out(o: Outlet, count: int) -> OutletOut:
    return OutletOut(
        slug=o.slug, name=o.name, country=o.country, language=o.language, homepage=o.homepage,
        spectrum=o.spectrum, ownership=o.ownership, status=o.status, reviewer=o.reviewer,
        active=o.active, article_count=count,
    )


@router.get("/spectrum/axes")
def spectrum_axes() -> dict:
    """Metodologia pública dels eixos (criteris auditables)."""
    return load_spectrum_axes(get_settings().config_dir)


@router.get("/outlets", response_model=list[OutletOut])
def list_outlets(session: Session = Depends(get_session)) -> list[OutletOut]:
    counts = _counts(session)
    outlets = session.exec(select(Outlet).where(Outlet.active).order_by(Outlet.name)).all()
    return [_outlet_out(o, counts.get(o.id, 0)) for o in outlets]


@router.get("/outlets/{slug}", response_model=OutletDetail)
def get_outlet(slug: str, session: Session = Depends(get_session)) -> OutletDetail:
    o = session.exec(select(Outlet).where(Outlet.slug == slug)).first()
    if o is None:
        raise HTTPException(404, "Mitjà no trobat")
    history = session.exec(
        select(OutletClassificationHistory)
        .where(OutletClassificationHistory.outlet_id == o.id)
        .order_by(col(OutletClassificationHistory.changed_at).desc())
    ).all()
    count = _counts(session).get(o.id, 0)
    return OutletDetail(
        **_outlet_out(o, count).model_dump(),
        feeds=o.feeds,
        history=[HistoryOut(**h.model_dump(include=set(HistoryOut.model_fields))) for h in history],
    )


@router.get("/articles", response_model=ArticlePage)
def list_articles(
    outlet: str | None = None,
    q: str | None = Query(None, min_length=2, max_length=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
) -> ArticlePage:
    stmt = select(Article, Outlet).join(Outlet, Outlet.id == Article.outlet_id)
    count_stmt = select(func.count()).select_from(Article).join(Outlet, Outlet.id == Article.outlet_id)
    if outlet:
        stmt, count_stmt = stmt.where(Outlet.slug == outlet), count_stmt.where(Outlet.slug == outlet)
    if q:
        like = f"%{q}%"
        cond = col(Article.title).ilike(like) | col(Article.summary).ilike(like)
        stmt, count_stmt = stmt.where(cond), count_stmt.where(cond)
    total = session.exec(count_stmt).one()
    rows = session.exec(
        stmt.order_by(col(Article.published_at).desc()).offset(offset).limit(limit)
    ).all()
    return ArticlePage(
        total=total,
        items=[
            ArticleOut(
                id=a.id, outlet_slug=o.slug, outlet_name=o.name, title=a.title, summary=a.summary,
                url=a.url, published_at=a.published_at, is_synthetic=a.is_synthetic,
            )
            for a, o in rows
        ],
    )


@router.post("/press/ingest", dependencies=[Depends(require_admin)])
def run_ingest(session: Session = Depends(get_session)) -> dict:
    """Llança una ingesta ara (demo: fixtures; live: RSS reals)."""
    return ingest_all(session, get_source())


# --- Estat de les fonts (live) -------------------------------------------------------------------


class SourceHealthOut(BaseModel):
    outlet_slug: str
    outlet_name: str
    status: str  # pendent | ok | intermitent | caiguda | sense_feed
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    last_items: int


def source_status(health: SourceHealth | None, outlet: Outlet | None = None) -> str:
    if outlet is not None and not outlet.feeds:
        return "sense_feed"  # només per captura des del navegador (p. ex. El Periódico)
    if health is None or health.last_attempt_at is None:
        return "pendent"
    if health.consecutive_failures == 0:
        return "ok"
    return "caiguda" if health.consecutive_failures >= FAILING_AFTER else "intermitent"


@router.get("/sources/health", response_model=list[SourceHealthOut])
def sources_health(session: Session = Depends(get_session)) -> list[SourceHealthOut]:
    """Estat de la ingesta per mitjà (en demo, les fixtures sempre responen: «ok» després del primer arrencada)."""
    rows = session.exec(
        select(Outlet, SourceHealth).join(SourceHealth, SourceHealth.outlet_id == Outlet.id, isouter=True)
        .where(col(Outlet.active).is_(True)).order_by(Outlet.name)
    ).all()
    return [
        SourceHealthOut(
            outlet_slug=o.slug, outlet_name=o.name, status=source_status(h, o),
            last_attempt_at=h.last_attempt_at if h else None, last_success_at=h.last_success_at if h else None,
            last_error=h.last_error if h else None, consecutive_failures=h.consecutive_failures if h else 0,
            last_items=h.last_items if h else 0,
        )
        for o, h in rows
    ]
