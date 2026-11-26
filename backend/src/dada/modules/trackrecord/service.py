"""Hemeroteca (Track Record): cerca full-text, detecció de POSSIBLES contradiccions i revisió humana.

Principis: res es dona per bo automàticament. Cada parell sospitós queda com a `pendent_revisio` fins que una
persona el confirma o el descarta. La heurística (polaritat + solapament temàtic) és deliberadament prudent.
"""

import logging
import re
from datetime import UTC, datetime

from sqlalchemy import text
from sqlmodel import Session, col, select

from dada.ai.audit import AuditedProvider
from dada.ai.base import AIProvider
from dada.ai.factory import get_provider
from dada.core.text import STOPWORDS, normalize
from dada.domain.models import Actor, Contradiction, Statement

log = logging.getLogger(__name__)

MIN_OVERLAP = 0.15
FTS_CANDIDATES = 12
VALID_STATUS = ("pendent_revisio", "confirmada", "descartada")


def _is_sqlite(session: Session) -> bool:
    return session.get_bind().dialect.name == "sqlite"


def _fts_terms(raw: str, limit: int = 8) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", normalize(raw)) if w not in STOPWORDS and len(w) >= 4]
    return list(dict.fromkeys(words))[:limit]


def _fts_query(terms: list[str], op: str, prefix: bool) -> str:
    return f" {op} ".join(f'"{t}"' + ("*" if prefix else "") for t in terms)


# ----------------------------------------------------------------------------- cerca (FTS5)


def search_statements(session: Session, q: str, *, actor_slug: str | None = None, limit: int = 20) -> list[dict]:
    """Cerca full-text (FTS5, sense accents ni majúscules). Fallback `LIKE` si no hi ha FTS5."""
    terms = _fts_terms(q, limit=6) or re.findall(r"[a-z0-9]+", normalize(q))[:6]
    if not terms:
        return []
    if _is_sqlite(session):
        rows = session.execute(
            text(
                "SELECT s.id AS id, snippet(statement_fts, 0, '[[', ']]', '…', 14) AS snip "
                "FROM statement_fts JOIN statement s ON s.id = statement_fts.rowid "
                "JOIN actor a ON a.id = s.actor_id "
                "WHERE statement_fts MATCH :q AND (:slug IS NULL OR a.slug = :slug) "
                "ORDER BY rank LIMIT :lim"
            ),
            {"q": _fts_query(terms, "AND", True), "slug": actor_slug, "lim": limit},
        ).all()
        snippets = {r.id: r.snip for r in rows}
        order = [r.id for r in rows]
    else:  # pragma: no cover - PostgreSQL opcional
        cond = col(Statement.text).ilike(f"%{terms[0]}%")
        found = session.exec(select(Statement).where(cond).limit(limit)).all()
        snippets, order = {s.id: s.text for s in found}, [s.id for s in found]
    out = []
    for sid in order:
        st = session.get(Statement, sid)
        actor = session.get(Actor, st.actor_id)
        out.append({"statement": st, "actor": actor, "snippet": snippets[sid]})
    return out


def _candidates_for(session: Session, st: Statement, same_actor: list[Statement]) -> list[Statement]:
    """Declaracions de l'actor amb el mateix tema o amb paraules en comú (FTS5)."""
    by_id = {s.id: s for s in same_actor if s.id != st.id}
    picked: dict[int, Statement] = {s.id: s for s in by_id.values() if st.topic and s.topic == st.topic}
    terms = _fts_terms(st.text)
    if terms and _is_sqlite(session):
        rows = session.execute(
            text("SELECT rowid FROM statement_fts WHERE statement_fts MATCH :q ORDER BY rank LIMIT :lim"),
            {"q": _fts_query(terms, "OR", False), "lim": FTS_CANDIDATES * 4},
        ).all()
        for (rid,) in rows:
            if rid in by_id and len(picked) < FTS_CANDIDATES:
                picked[rid] = by_id[rid]
    return list(picked.values())


# ----------------------------------------------------------------------------- detecció


def detect_contradictions(
    session: Session, provider: AIProvider | None = None, actor_slug: str | None = None
) -> dict[str, int]:
    """Cerca parells sospitosos. Idempotent: no duplica parells ni toca els que ja s'han revisat."""
    provider = provider or get_provider()
    audited = AuditedProvider(provider, session)
    stats = {"actors": 0, "pairs_checked": 0, "new": 0, "existing": 0}
    q = select(Actor)
    if actor_slug:
        q = q.where(Actor.slug == actor_slug)
    for actor in session.exec(q).all():
        stats["actors"] += 1
        sts = session.exec(select(Statement).where(Statement.actor_id == actor.id).order_by(col(Statement.said_at))).all()
        seen: set[tuple[int, int]] = set()
        for st in sts:
            for other in _candidates_for(session, st, sts):
                a, b = sorted((st, other), key=lambda s: s.said_at)
                key = (a.id, b.id)
                if key in seen:
                    continue
                seen.add(key)
                stats["pairs_checked"] += 1
                if session.exec(select(Contradiction.id).where(Contradiction.statement_a_id == a.id,
                                                               Contradiction.statement_b_id == b.id)).first():
                    stats["existing"] += 1
                    continue
                res = audited.stance(a.text, b.text)
                if res.relation == "contradictory" and res.topic_overlap >= MIN_OVERLAP:
                    session.add(
                        Contradiction(
                            actor_id=actor.id, statement_a_id=a.id, statement_b_id=b.id, topic_overlap=res.topic_overlap,
                            confidence=res.confidence, engine=res.engine, status="pendent_revisio",
                        )
                    )
                    stats["new"] += 1
    session.commit()
    log.info("Detecció de contradiccions: %s", stats)
    return stats


def review_contradiction(session: Session, cid: int, status: str, reviewer: str | None, note: str | None) -> Contradiction:
    if status not in VALID_STATUS:
        raise ValueError(f"estat invàlid: {status}")
    c = session.get(Contradiction, cid)
    if c is None:
        raise LookupError("contradicció no trobada")
    c.status = status
    c.reviewer = (reviewer or "revisor local") if status != "pendent_revisio" else None
    c.reviewed_at = datetime.now(UTC) if status != "pendent_revisio" else None
    c.note = note
    session.add(c)
    session.commit()
    return c
