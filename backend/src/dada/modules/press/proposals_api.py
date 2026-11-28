"""API de la proposta automàtica de classificació de mitjans (ADR 0014). Només lectura: no escriu cap classificació."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlmodel import Session

from dada.core.db import get_session
from dada.core.ratelimit import rate_limited
from dada.modules.press.proposals import OutletProposal, build_proposals, export_csv, export_markdown

router = APIRouter(prefix="/api/outlet-proposals", tags=["premsa"])
_limit = rate_limited("outlet-proposals", "rate_limit_per_minute")  # el càlcul recorre els titulars: comptador propi


@router.get("", response_model=list[OutletProposal], dependencies=[Depends(_limit)])
def list_proposals(session: Session = Depends(get_session)) -> list[OutletProposal]:
    """Proposta per a cada mitjà actiu, amb proves. Sempre «proposta automàtica — pendent de revisió humana»."""
    return build_proposals(session)


@router.get("/export", dependencies=[Depends(_limit)])
def export_proposals(format: Literal["md", "csv"] = Query("md"), session: Session = Depends(get_session)) -> Response:
    """Full de revisió (Markdown o CSV) per decidir a mà, mitjà per mitjà."""
    props = build_proposals(session)
    if format == "csv":
        body, media = export_csv(props), "text/csv; charset=utf-8"
    else:
        body, media = export_markdown(props), "text/markdown; charset=utf-8"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="revisio-mitjans.{format}"'})


@router.get("/{slug}", response_model=OutletProposal, dependencies=[Depends(_limit)])
def get_proposal(slug: str, session: Session = Depends(get_session)) -> OutletProposal:
    for p in build_proposals(session):
        if p.slug == slug:
            return p
    raise HTTPException(404, "Mitjà no trobat")
