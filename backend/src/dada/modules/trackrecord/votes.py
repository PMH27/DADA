"""Importador de votacions. Adaptadors: fixtures (demo) i fitxer JSON genèric.

Estat de les dades obertes (verificat el 2026-11-26): la pàgina de votacions del Congrés només exposa fitxers
ZIP amb imatges per sessió (cap JSON/XML estructurat amb el vot per diputat), de manera que NO s'ha pogut
implementar un adaptador fiable. El format JSON de `JsonFileVotesAdapter` és el contracte per a futurs
adaptadors (Congrés, Parlament de Catalunya...): n'hi ha prou amb convertir la font a aquest format.
"""

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from dada.domain.models import Actor, Statement

log = logging.getLogger(__name__)

VOTE_TEXT = {
    "a_favor": "Ha votat a favor: {title}",
    "en_contra": "Ha votat en contra: {title}",
    "abstencio": "S'ha abstingut en la votació: {title}",
}


class VoteRecord(BaseModel):
    actor: str  # slug de l'actor
    title: str = Field(min_length=3)  # objecte de la votació
    vote: Literal["a_favor", "en_contra", "abstencio"]
    topic: str | None = None
    date: datetime | None = None  # o bé days_ago (fixtures)
    days_ago: int | None = None
    source_url: str | None = None
    session_ref: str | None = None


class VotesAdapter(Protocol):
    name: str

    def records(self) -> list[VoteRecord]: ...


class FixtureVotesAdapter:
    name = "fixture"

    def __init__(self, fixtures_dir: Path):
        self._path = fixtures_dir / "votes.json"

    def records(self) -> list[VoteRecord]:
        return [VoteRecord.model_validate(v) for v in json.loads(self._path.read_text(encoding="utf-8"))["votes"]]


class JsonFileVotesAdapter:
    """Fitxer `{"votes": [ {actor, title, vote, topic, date|days_ago, source_url, session_ref}, ... ]}`."""

    name = "json_import"

    def __init__(self, path: Path):
        self._path = path

    def records(self) -> list[VoteRecord]:
        data = json.loads(self._path.read_text(encoding="utf-8"))
        return [VoteRecord.model_validate(v) for v in data["votes"]]


def import_votes(session: Session, adapter: VotesAdapter, *, synthetic: bool = False) -> dict[str, int]:
    stats = {"imported": 0, "duplicates": 0, "unknown_actor": 0}
    now = datetime.now(UTC).replace(microsecond=0)
    actors = {a.slug: a for a in session.exec(select(Actor)).all()}
    for rec in adapter.records():
        actor = actors.get(rec.actor)
        if actor is None:
            stats["unknown_actor"] += 1
            continue
        when = rec.date or (now - timedelta(days=rec.days_ago or 0))
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        text = VOTE_TEXT[rec.vote].format(title=rec.title)
        dup = session.exec(
            select(Statement.id).where(
                Statement.actor_id == actor.id, Statement.kind == "vote", Statement.text == text, Statement.topic == rec.topic
            )
        ).first()
        if dup:
            stats["duplicates"] += 1
            continue
        session.add(
            Statement(
                actor_id=actor.id, kind="vote", text=text, topic=rec.topic, said_at=when, source_url=rec.source_url,
                vote=rec.vote, source=adapter.name, is_synthetic=synthetic,
            )
        )
        stats["imported"] += 1
    session.commit()
    return stats
