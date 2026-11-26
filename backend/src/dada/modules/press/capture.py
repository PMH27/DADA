"""Captura des del navegador de l'usuari (bookmarklet): només metadades públiques d'una pàgina que la persona ja està veient.

Cas d'ús: mitjans sense ingesta automàtica (El Periódico: WAF 406; Público fora del descobriment). La pàgina l'ha carregat la persona
al seu navegador, així que res no passa per un WAF ni un mur de pagament; DADA només rep titular, entradeta, URL, data i mitjà.

Seguretat (és un endpoint que escriu a la BD local):
- només s'atén si l'`Host` és local (defensa contra DNS rebinding) i porta la capçalera `X-DADA-Client: capture`
  (no és una capçalera «simple»: un altre web no la pot enviar sense preflight CORS, que no li concedim);
- si hi ha `Origin`, ha de ser un dels orígens de la configuració (`CORS_ORIGINS`);
- l'esquema no té cap camp per al cos de l'article (`extra="forbid"`): enviar-lo dona 422;
- la URL ha de ser http(s) i del domini d'un mitjà del catàleg (no s'accepten webs arbitraris).
Cada captura passa pel mateix pipeline que qualsevol titular: `Article` (clustering/framing) + `TextSegment`
(afirmacions verificables).
"""

import logging
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from dada.core.config import get_settings
from dada.core.db import get_session
from dada.domain.enums import SegmentSource
from dada.domain.models import Outlet
from dada.modules.press.analysis import process_articles
from dada.modules.press.ingestion import (
    RawItem,
    canonicalize_url,
    clean_text,
    existing_article_id,
    store_item,
)
from dada.pipeline.service import verify_text

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/segments", tags=["captura"])

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
CLIENT_HEADER = "x-dada-client"
CLIENT_VALUE = "capture"


class CaptureIn(BaseModel):
    """Només metadades públiques. No hi ha cap camp per al cos de l'article."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=300)
    summary: str = Field("", max_length=1200)
    url: str = Field(min_length=10, max_length=2000)
    published_at: datetime | None = None
    outlet_slug: str | None = Field(None, max_length=60)


class CaptureOut(BaseModel):
    status: Literal["new", "duplicate"]
    outlet_slug: str
    outlet_name: str
    article_id: int | None
    url: str
    segments: int
    claims: int
    check_worthy: int
    notice: str


def require_local_client(request: Request) -> None:
    if (request.url.hostname or "").lower() not in LOCAL_HOSTS:
        raise HTTPException(403, "Només s'accepta des de localhost")
    if request.headers.get(CLIENT_HEADER) != CLIENT_VALUE:
        raise HTTPException(403, "Falta la capçalera X-DADA-Client")
    origin = request.headers.get("origin")
    if origin and origin not in get_settings().cors_origins:
        raise HTTPException(403, "Origen no permès")


def _host(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def resolve_outlet(session: Session, url: str, slug: str | None) -> Outlet:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise HTTPException(422, "La URL ha de ser http(s)")
    if parts.username or parts.password:  # «https://usuari:clau@…» o «https://mitjà@altre»: mai es desa userinfo
        raise HTTPException(422, "La URL no pot portar usuari ni contrasenya")
    host = _host(url)
    for outlet in session.exec(select(Outlet).where(col(Outlet.active).is_(True))).all():
        base = _host(outlet.homepage or "")
        if base and (host == base or host.endswith("." + base)):
            if slug and slug != outlet.slug:
                raise HTTPException(422, f"La URL pertany a «{outlet.slug}», no a «{slug}»")
            return outlet
    raise HTTPException(422, "El domini no correspon a cap mitjà del catàleg")


@router.post("", response_model=CaptureOut, dependencies=[Depends(require_local_client)])
def capture(body: CaptureIn, session: Session = Depends(get_session)) -> CaptureOut:
    """Rep titular, entradeta, URL, data i mitjà d'una pàgina vista pel navegador de la persona i els passa pel pipeline."""
    outlet = resolve_outlet(session, body.url, body.outlet_slug)
    title, summary = clean_text(body.title), clean_text(body.summary, 400)
    if not title:
        raise HTTPException(422, "Titular buit")
    now = datetime.now(UTC)
    when = body.published_at
    if when is not None:
        when = when.astimezone(UTC) if when.tzinfo else when.replace(tzinfo=UTC)  # sense zona: es tracta com a UTC
    if when is None or when > now or when.year < 2000:  # absent, futura o absurda: hora actual
        when = now
    url = canonicalize_url(body.url)
    slug, name = outlet.slug, outlet.name

    def duplicate() -> CaptureOut:
        session.rollback()
        return CaptureOut(
            status="duplicate", outlet_slug=slug, outlet_name=name, article_id=existing_article_id(session, outlet.id, url, title),
            url=url, segments=0, claims=0, check_worthy=0, notice="Ja la teníem: no s'ha desat res de nou.",
        )

    article = store_item(session, outlet, RawItem(title=title, url=url, summary=summary, published_at=when))
    if article is None:  # ja la teníem (RSS, descobriment o una captura anterior; mateixa URL o mateix titular)
        return duplicate()
    try:
        session.commit()
    except IntegrityError:  # dues captures simultànies de la mateixa URL
        return duplicate()
    article_id = article.id
    notice = "Desat: només titular, entradeta, URL, data i mitjà. El cos de l'article no s'envia ni es desa."
    segments = claims = check_worthy = 0
    try:
        report = verify_text(
            session, f"{title}. {summary}" if summary else title, source_type=SegmentSource.BROWSER_CAPTURE, source_ref=url
        )
        segments, claims = report.segments, len(report.claims)
        check_worthy = sum(1 for c in report.claims if c.check_worthy)
    except Exception:  # el titular ja és desat; la detecció d'afirmacions es pot repetir des del Verificador
        session.rollback()
        log.exception("Detecció d'afirmacions fallida després de la captura")
        notice += " (No s'han pogut detectar afirmacions ara; pots enganxar el titular al Verificador.)"
    try:
        process_articles(session)  # clustering + framing de l'article nou
    except Exception:  # l'anàlisi es recuperarà a la propera passada
        session.rollback()
        log.exception("Anàlisi posterior a la captura fallida")
    return CaptureOut(
        status="new", outlet_slug=slug, outlet_name=name, article_id=article_id, url=url,
        segments=segments, claims=claims, check_worthy=check_worthy, notice=notice,
    )
