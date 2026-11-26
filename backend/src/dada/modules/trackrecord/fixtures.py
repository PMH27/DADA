"""Càrrega d'actors i declaracions sintètiques (mode demo). La lògica de contradiccions és del Bloc 3."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlmodel import Session, select

from dada.domain.models import Actor, Statement
from dada.modules.trackrecord.votes import FixtureVotesAdapter, import_votes


def load_actor_fixtures(session: Session, fixtures_dir: Path) -> dict[str, int]:
    data = json.loads((fixtures_dir / "actors.json").read_text(encoding="utf-8"))
    now = datetime.now(UTC).replace(microsecond=0)
    stats = {"actors": 0, "statements": 0, "votes": 0}
    for a in data["actors"]:
        actor = session.exec(select(Actor).where(Actor.slug == a["slug"])).first()
        if actor is None:
            actor = Actor(
                slug=a["slug"], name=a["name"], role=a.get("role"), party=a.get("party"),
                is_synthetic=True,
            )
            session.add(actor)
            session.flush()
            stats["actors"] += 1
        existing = {s.text for s in session.exec(select(Statement).where(Statement.actor_id == actor.id))}
        for s in a["statements"]:
            if s["text"] in existing:
                continue
            session.add(
                Statement(
                    actor_id=actor.id, kind=s["kind"], text=s["text"], topic=s.get("topic"),
                    said_at=now - timedelta(days=s["days_ago"]), source="fixture", is_synthetic=True,
                )
            )
            stats["statements"] += 1
    session.commit()
    votes = import_votes(session, FixtureVotesAdapter(fixtures_dir), synthetic=True)
    stats["votes"] = votes["imported"]
    return stats
