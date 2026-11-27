from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from dada.core.db import get_session
from dada.core.guards import require_admin
from dada.domain.models import Actor, Contradiction, Statement
from dada.modules.trackrecord.service import detect_contradictions, review_contradiction, search_statements

router = APIRouter(prefix="/api", tags=["hemeroteca"])

NOTICE = "Possible contradicció detectada per regles heurístiques: pendent de revisió humana. No és una conclusió."


class StatementOut(BaseModel):
    id: int
    kind: str
    text: str
    topic: str | None
    said_at: datetime
    vote: str | None
    source: str | None
    source_url: str | None
    is_synthetic: bool


class ActorSummary(BaseModel):
    slug: str
    name: str
    role: str | None
    party: str | None
    is_synthetic: bool
    statements: int
    votes: int
    pending: int
    confirmed: int


class ContradictionOut(BaseModel):
    id: int
    actor_slug: str
    actor_name: str
    status: str
    confidence: float
    topic_overlap: float
    engine: str
    earlier: StatementOut
    later: StatementOut
    reviewer: str | None
    reviewed_at: datetime | None
    note: str | None
    notice: str = NOTICE


class ActorDetail(BaseModel):
    actor: ActorSummary
    timeline: list[StatementOut]
    contradictions: list[ContradictionOut]


class SearchHit(BaseModel):
    actor_slug: str
    actor_name: str
    snippet: str  # amb [[marcadors]] al voltant dels termes trobats (el frontend els ressalta sense HTML)
    statement: StatementOut


class ReviewBody(BaseModel):
    status: Literal["pendent_revisio", "confirmada", "descartada"]
    reviewer: str | None = Field(None, max_length=80)
    note: str | None = Field(None, max_length=500)


def _st(s: Statement) -> StatementOut:
    return StatementOut(**s.model_dump(include=set(StatementOut.model_fields)))


def _contradiction(session: Session, c: Contradiction) -> ContradictionOut:
    actor = session.get(Actor, c.actor_id)
    return ContradictionOut(
        id=c.id, actor_slug=actor.slug, actor_name=actor.name, status=c.status, confidence=c.confidence,
        topic_overlap=c.topic_overlap, engine=c.engine, earlier=_st(session.get(Statement, c.statement_a_id)),
        later=_st(session.get(Statement, c.statement_b_id)), reviewer=c.reviewer, reviewed_at=c.reviewed_at, note=c.note,
    )


def _summary(session: Session, a: Actor) -> ActorSummary:
    sts = session.exec(select(Statement).where(Statement.actor_id == a.id)).all()
    cons = session.exec(select(Contradiction).where(Contradiction.actor_id == a.id)).all()
    return ActorSummary(
        slug=a.slug, name=a.name, role=a.role, party=a.party, is_synthetic=a.is_synthetic,
        statements=sum(1 for s in sts if s.kind == "statement"), votes=sum(1 for s in sts if s.kind == "vote"),
        pending=sum(1 for c in cons if c.status == "pendent_revisio"), confirmed=sum(1 for c in cons if c.status == "confirmada"),
    )


@router.get("/actors", response_model=list[ActorSummary])
def list_actors(session: Session = Depends(get_session)) -> list[ActorSummary]:
    return [_summary(session, a) for a in session.exec(select(Actor).order_by(Actor.name)).all()]


@router.get("/actors/{slug}", response_model=ActorDetail)
def get_actor(slug: str, session: Session = Depends(get_session)) -> ActorDetail:
    actor = session.exec(select(Actor).where(Actor.slug == slug)).first()
    if actor is None:
        raise HTTPException(404, "Actor no trobat")
    timeline = session.exec(
        select(Statement).where(Statement.actor_id == actor.id).order_by(col(Statement.said_at).desc())
    ).all()
    cons = session.exec(select(Contradiction).where(Contradiction.actor_id == actor.id).order_by(col(Contradiction.id))).all()
    return ActorDetail(
        actor=_summary(session, actor), timeline=[_st(s) for s in timeline], contradictions=[_contradiction(session, c) for c in cons]
    )


@router.get("/statements/search", response_model=list[SearchHit])
def search(
    q: str = Query(..., min_length=2, max_length=100), actor: str | None = None, limit: int = Query(20, ge=1, le=50),
    session: Session = Depends(get_session),
) -> list[SearchHit]:
    """Cerca full-text (FTS5) a les declaracions i votacions."""
    return [
        SearchHit(actor_slug=h["actor"].slug, actor_name=h["actor"].name, snippet=h["snippet"], statement=_st(h["statement"]))
        for h in search_statements(session, q, actor_slug=actor, limit=limit)
    ]


@router.get("/contradictions", response_model=list[ContradictionOut])
def list_contradictions(status: str | None = None, session: Session = Depends(get_session)) -> list[ContradictionOut]:
    stmt = select(Contradiction).order_by(col(Contradiction.id))
    if status:
        stmt = stmt.where(Contradiction.status == status)
    return [_contradiction(session, c) for c in session.exec(stmt).all()]


@router.post("/trackrecord/detect", dependencies=[Depends(require_admin)])
def detect(actor: str | None = None, session: Session = Depends(get_session)) -> dict:
    """Torna a buscar possibles contradiccions (els parells ja revisats no es toquen)."""
    return detect_contradictions(session, actor_slug=actor)


@router.patch("/contradictions/{cid}", response_model=ContradictionOut, dependencies=[Depends(require_admin)])
def review(cid: int, body: ReviewBody, session: Session = Depends(get_session)) -> ContradictionOut:
    """Decisió HUMANA sobre una possible contradicció."""
    try:
        c = review_contradiction(session, cid, body.status, body.reviewer, body.note)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _contradiction(session, c)
