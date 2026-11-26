"""Creuament d'una afirmació amb l'Hemeroteca (Track Record) d'un actor.

Només es proposen CANDIDATES de «possible contradicció — pendent de revisió humana». Mai s'afirma res automàticament i no es crea
cap `Contradiction`: una persona les revisa i, si ho decideix, afegeix l'afirmació com a declaració a l'Hemeroteca.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text as sql
from sqlmodel import Session, col, select

from dada.ai.base import AIProvider
from dada.domain.models import Actor, Statement
from dada.modules.trackrecord.service import MIN_OVERLAP, _fts_query, _fts_terms, _is_sqlite

CONTRADICTION_LABEL = "possible contradicció — pendent de revisió humana"
MAX_CANDIDATES_PER_CLAIM = 5
FTS_LIMIT = 12


@dataclass(frozen=True)
class CrossrefCandidate:
    statement_id: int
    topic_overlap: float
    confidence: float
    engine: str


def _candidate_statements(session: Session, actor: Actor, claim_text: str) -> list[Statement]:
    terms = _fts_terms(claim_text)
    if terms and _is_sqlite(session):
        rows = session.execute(
            sql(
                "SELECT s.id AS id FROM statement_fts JOIN statement s ON s.id = statement_fts.rowid "
                "WHERE statement_fts MATCH :q AND s.actor_id = :aid ORDER BY rank LIMIT :lim"
            ),
            {"q": _fts_query(terms, "OR", False), "aid": actor.id, "lim": FTS_LIMIT},
        ).all()
        return [st for r in rows if (st := session.get(Statement, r.id))]
    return list(session.exec(select(Statement).where(Statement.actor_id == actor.id).limit(FTS_LIMIT * 3)).all())


def crossref_claim(session: Session, provider: AIProvider, actor: Actor, claim_text: str) -> list[CrossrefCandidate]:
    out: list[CrossrefCandidate] = []
    for st in _candidate_statements(session, actor, claim_text):
        res = provider.stance(claim_text, st.text)
        if res.relation == "contradictory" and res.topic_overlap >= MIN_OVERLAP:
            out.append(CrossrefCandidate(st.id, res.topic_overlap, res.confidence, res.engine))
    out.sort(key=lambda c: (-c.confidence, -c.topic_overlap, c.statement_id))
    return out[:MAX_CANDIDATES_PER_CLAIM]


def describe_candidate(session: Session, c: dict) -> dict | None:
    """Candidate desada -> dades per mostrar (la declaració pot haver-se esborrat: aleshores None)."""
    st = session.get(Statement, c.get("statement_id"))
    if st is None:
        return None
    actor = session.get(Actor, st.actor_id)
    said_at: datetime = st.said_at
    return {
        "label": CONTRADICTION_LABEL, "statement_id": st.id, "statement_text": st.text, "said_at": said_at,
        "source_url": st.source_url, "kind": st.kind, "vote": st.vote, "actor_slug": actor.slug if actor else None,
        "actor_name": actor.name if actor else None, "topic_overlap": c.get("topic_overlap", 0.0),
        "confidence": c.get("confidence", 0.0), "engine": c.get("engine", "rules"), "needs_review": True,
    }


def all_actors(session: Session) -> list[Actor]:
    return list(session.exec(select(Actor).order_by(col(Actor.id))).all())
