"""Transparència (AI Act): estat de la capa d'IA i exportació del registre de decisions."""

import csv
import io
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlmodel import Session, col, func, select

from dada.ai.factory import select_provider
from dada.compliance.overview import build_overview
from dada.compliance.retention import run_retention
from dada.core.db import get_session
from dada.core.guards import require_admin
from dada.domain.models import AIDecisionLog

router = APIRouter(prefix="/api/compliance", tags=["compliment"])

_FIELDS = ["id", "created_at", "provider", "model", "task", "prompt_version", "ai_assisted", "input_text", "output"]


class AIStatus(BaseModel):
    requested: str
    effective: str
    model: str | None
    prompt_version: str | None
    generative: bool
    warning: str | None
    decisions_logged: int
    ai_assisted_decisions: int


@router.get("/ai-status", response_model=AIStatus)
def ai_status(session: Session = Depends(get_session)) -> AIStatus:
    sel = select_provider()
    p = sel.provider
    total = session.exec(select(func.count()).select_from(AIDecisionLog)).one()
    assisted = session.exec(
        select(func.count()).select_from(AIDecisionLog).where(col(AIDecisionLog.ai_assisted).is_(True))
    ).one()
    return AIStatus(
        requested=sel.requested, effective=sel.effective, model=p.model, prompt_version=p.prompt_version,
        generative=p.generative, warning=sel.warning, decisions_logged=total, ai_assisted_decisions=assisted,
    )


@router.get("/ai-decisions", dependencies=[Depends(require_admin)])
def export_ai_decisions(
    format: Literal["json", "csv"] = "json",
    task: str | None = None,
    ai_assisted: bool | None = None,
    limit: int = Query(1000, ge=1, le=100_000),
    session: Session = Depends(get_session),
) -> Response:
    """Exporta el registre d'ordres de decisió d'IA (CSV o JSON)."""
    stmt = select(AIDecisionLog).order_by(col(AIDecisionLog.id).desc()).limit(limit)
    if task:
        stmt = stmt.where(AIDecisionLog.task == task)
    if ai_assisted is not None:
        stmt = stmt.where(col(AIDecisionLog.ai_assisted).is_(ai_assisted))
    rows = [
        {**r.model_dump(include=set(_FIELDS)), "created_at": r.created_at.isoformat()}
        for r in session.exec(stmt).all()
    ]
    if format == "json":
        return Response(
            json.dumps(rows, ensure_ascii=False, indent=2), media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="ai_decision_log.json"'},
        )
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_FIELDS)
    writer.writeheader()
    for r in rows:
        writer.writerow({**r, "output": json.dumps(r["output"], ensure_ascii=False)})
    return Response(
        "﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",  # BOM: Excel obre bé els accents
        headers={"Content-Disposition": 'attachment; filename="ai_decision_log.csv"'},
    )


@router.get("/overview")
def overview(session: Session = Depends(get_session)) -> dict:
    """Metodologia, models, polítiques de retenció i supervisió humana (pàgina «Transparència»)."""
    return build_overview(session)


@router.post("/retention/run", dependencies=[Depends(require_admin)])
def retention(dry_run: bool = True, session: Session = Depends(get_session)) -> dict:
    """Aplica la política de retenció. Per defecte és una simulació (`dry_run=true`): diu què s'esborraria."""
    return run_retention(session, dry_run=dry_run)
