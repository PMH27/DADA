"""Motor SQLAlchemy (SQLite amb WAL per defecte) i migracions Alembic."""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, event
from sqlmodel import Session, create_engine

from dada.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[3]


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        db_path = url.removeprefix("sqlite:///")
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, hide_parameters=True, **kwargs)  # cap text de tercers als logs d'error de SQL
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA secure_delete=ON")  # el text esborrat (retenció, buidat del cos) es sobreescriu, no queda al fitxer
            cur.close()

    return engine


def get_session() -> Iterator[Session]:
    """Dependència de FastAPI."""
    with Session(get_engine()) as session:
        yield session


def checkpoint_wal() -> None:
    """Després d'una purga, buida el WAL perquè el text esborrat no quedi en un fitxer `-wal` (només SQLite)."""
    engine = get_engine()
    if engine.dialect.name != "sqlite":
        return
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")


def run_migrations() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["configure_logger"] = False  # no sobreescriguis el logging de l'app
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def reset_engine_cache() -> None:
    """Per als tests: força a tornar a llegir `DATABASE_URL`."""
    get_engine.cache_clear()
