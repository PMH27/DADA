"""API de la classificació automàtica de mitjans (ADR 0016). Lectura pública; recalcular i confirmar, només administració."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from dada.core.db import get_session
from dada.core.guards import require_admin
from dada.domain.models import OutletAutoClassification
from dada.modules.press import auto_classification as A

router = APIRouter(tags=["premsa"])


class AutoList(BaseModel):
    notice: str
    items: list[A.AutoOut]
    alerts: int


@router.get("/api/outlet-classification", response_model=AutoList)
def list_auto(session: Session = Depends(get_session)) -> AutoList:
    rows = [A.as_out(r) for r in session.exec(select(OutletAutoClassification).order_by(OutletAutoClassification.outlet_slug))]
    return AutoList(notice=A.NOTICE, items=rows, alerts=sum(1 for r in rows if r.status == "retingut" and r.alert))


@router.post("/api/admin/outlet-classification/recompute", dependencies=[Depends(require_admin)])
def recompute(session: Session = Depends(get_session)) -> dict:
    return A.weekly(session)


@router.post("/api/admin/outlet-classification/{slug}/{axis}/accept", response_model=A.AutoOut, dependencies=[Depends(require_admin)])
def accept(slug: str, axis: Literal["esquerra_dreta", "nacional"], session: Session = Depends(get_session)) -> A.AutoOut:
    try:
        return A.as_out(A.accept(session, slug, axis))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
