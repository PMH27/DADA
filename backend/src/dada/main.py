"""App factory de FastAPI."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session

from dada import __version__
from dada.api.router import api_router
from dada.core.bootstrap import bootstrap
from dada.core.config import get_settings
from dada.core.db import get_engine
from dada.core.event_bus import event_bus
from dada.core.logging import setup_logging
from dada.core.scheduler import scheduler
from dada.modules.press.analysis import process_articles
from dada.modules.press.ingestion import get_source, ingest_all

log = logging.getLogger(__name__)


def _scheduled_ingest() -> None:
    with Session(get_engine()) as session:
        ingest_all(session, get_source())


def _process_after_ingest(_topic: str, _payload: object) -> None:
    with Session(get_engine()) as session:
        process_articles(session)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    setup_logging()
    event_bus.bind_loop(asyncio.get_running_loop())
    bootstrap()
    event_bus.subscribe("articles.ingested", _process_after_ingest)
    if not settings.is_demo:  # només en live: en demo les fixtures ja són al seed
        scheduler.add_job(
            _scheduled_ingest, "interval", minutes=settings.ingest_interval_minutes,
            id="rss-ingest", max_instances=1, coalesce=True,
        )
        scheduler.start()
        log.info("Ingesta RSS programada cada %s min", settings.ingest_interval_minutes)
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="DADA", version=__version__, lifespan=lifespan,
        description="Detector d'Afirmacions, Debats i Actualitat",
    )
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"]
    )
    app.include_router(api_router)
    return app


app = create_app()
