from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from dada.connectors.official.registry import load_indicators
from dada.core.analysis_config import VerdictRules, verdict_rules
from dada.core.config import get_settings
from dada.core.db import get_session
from dada.domain.models import Claim, Evidence, TextSegment, Verdict
from dada.pipeline.service import DISCLAIMER, VerificationReport, verify_text

router = APIRouter(prefix="/api/factcheck", tags=["verificador"])

EXAMPLES = [
    {"title": "Dada correcta + opinió",
     "text": "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026. Crec que el Govern ho fa fatal."},
    {"title": "Xifra errònia", "text": "L'atur a Espanya és del 14% el tercer trimestre del 2026."},
    {"title": "Tendència contrària", "text": "L'atur a Espanya ha pujat al 10,9% el tercer trimestre del 2026."},
    {"title": "Falta context (sense període ni territori)", "text": "L'atur és del 10,9%."},
    {"title": "Deute públic (Banc d'Espanya)", "text": "El deute públic d'Espanya és del 101,2% del PIB el segon trimestre del 2026."},
    {"title": "Llei (BOE) en castellà", "text": "La Ley 12/2023, de 24 de mayo, por el derecho a la vivienda, es una norma estatal."},
    {"title": "Llei (DOGC) amb data incorrecta", "text": "La Llei 1/2022, del 5 d'abril, modifica la normativa d'habitatge de Catalunya."},
    {"title": "Sense font al catàleg", "text": "El preu de la gasolina a Girona és de 1,62 euros el litre."},
]


class VerifyRequest(BaseModel):
    text: str = Field(min_length=10, max_length=8000)


class ClaimSummary(BaseModel):
    claim_id: int
    text: str
    kind: str
    label: str | None
    confidence: float | None
    needs_review: bool | None
    official_period: str | None
    simulated: bool
    created_at: datetime


class EvidenceOut(BaseModel):
    source: str
    series_id: str
    value: float | None
    unit: str | None
    period: str | None
    url: str
    queried_at: datetime
    simulated: bool


class ClaimDetail(BaseModel):
    claim_id: int
    text: str
    kind: str
    check_worthy: bool
    slots: dict
    segment_text: str
    language: str | None
    source_type: str
    created_at: datetime
    label: str | None
    confidence: float | None
    needs_review: bool | None
    rationale: str | None
    details: dict
    evidence: list[EvidenceOut]
    rules: VerdictRules
    disclaimer: str = DISCLAIMER


@router.post("/verify", response_model=VerificationReport)
def verify(body: VerifyRequest, session: Session = Depends(get_session)) -> VerificationReport:
    """Aïlla afirmacions verificables d'un text i les contrasta amb fonts oficials."""
    return verify_text(session, body.text.strip())


@router.get("/examples")
def examples() -> list[dict]:
    return EXAMPLES


@router.get("/indicators")
def indicators() -> list[dict]:
    s = get_settings()
    return [{**i.model_dump(), "available": s.is_demo or i.live} for i in load_indicators(s)]


@router.get("/claims", response_model=list[ClaimSummary])
def recent_claims(
    limit: int = Query(30, ge=1, le=200), only_with_verdict: bool = True, session: Session = Depends(get_session)
) -> list[ClaimSummary]:
    rows = session.exec(
        select(Claim, Verdict)
        .join(Verdict, Verdict.claim_id == Claim.id, isouter=not only_with_verdict)
        .order_by(col(Claim.id).desc())
        .limit(limit)
    ).all()
    out = []
    for c, v in rows:
        d = (v.details if v else {}) or {}
        sims = [s.get("simulated", False) for s in d.get("sources", [])]
        out.append(
            ClaimSummary(
                claim_id=c.id, text=c.text, kind=c.kind, label=v.label if v else None, confidence=v.confidence if v else None,
                needs_review=v.needs_review if v else None, official_period=d.get("official_period"),
                simulated=any(sims), created_at=c.created_at,
            )
        )
    return out


@router.get("/claims/{claim_id}", response_model=ClaimDetail)
def claim_detail(claim_id: int, session: Session = Depends(get_session)) -> ClaimDetail:
    claim = session.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "Afirmació no trobada (potser s'ha purgat per retenció)")
    seg = session.get(TextSegment, claim.segment_id)
    verdict = session.exec(select(Verdict).where(Verdict.claim_id == claim_id)).first()
    evidence = session.exec(select(Evidence).where(Evidence.claim_id == claim_id)).all()
    return ClaimDetail(
        claim_id=claim.id, text=claim.text, kind=claim.kind, check_worthy=claim.check_worthy, slots=claim.slots or {},
        segment_text=seg.text if seg else "", language=seg.language if seg else None,
        source_type=seg.source_type if seg else "", created_at=claim.created_at,
        label=verdict.label if verdict else None, confidence=verdict.confidence if verdict else None,
        needs_review=verdict.needs_review if verdict else None, rationale=verdict.rationale if verdict else None,
        details=verdict.details if verdict else {},
        evidence=[EvidenceOut(**e.model_dump(include=set(EvidenceOut.model_fields))) for e in evidence],
        rules=verdict_rules(),
    )
