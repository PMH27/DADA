"""Esborra un actor i totes les seves declaracions, votacions i possibles contradiccions (dret de supressió, RGPD).

Ús (des de l'arrel, amb l'app aturada o no):
    backend\\.venv\\Scripts\\python scripts\\delete_actor.py SLUG [--yes]
Sense `--yes` només mostra què s'esborraria.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from sqlmodel import Session, select  # noqa: E402

from dada.core.db import get_engine, run_migrations  # noqa: E402
from dada.domain.models import Actor, Contradiction, Statement  # noqa: E402


def delete_actor(session: Session, slug: str, *, apply: bool) -> dict[str, int] | None:
    actor = session.exec(select(Actor).where(Actor.slug == slug)).first()
    if actor is None:
        return None
    cons = session.exec(select(Contradiction).where(Contradiction.actor_id == actor.id)).all()
    sts = session.exec(select(Statement).where(Statement.actor_id == actor.id)).all()
    counts = {"contradiccions": len(cons), "declaracions_i_votacions": len(sts), "actors": 1}
    if apply:
        for c in cons:
            session.delete(c)
        session.flush()
        for s in sts:
            session.delete(s)  # els triggers mantenen l'índex FTS5
        session.flush()
        session.delete(actor)
        session.commit()
    return counts


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    run_migrations()
    with Session(get_engine()) as s:
        res = delete_actor(s, args[0], apply="--yes" in sys.argv)
    if res is None:
        sys.exit(f"No existeix cap actor amb slug «{args[0]}».")
    print(("Esborrat: " if "--yes" in sys.argv else "Simulació (afegeix --yes per esborrar): ") + str(res))
