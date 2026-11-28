"""App factory de FastAPI."""

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from dada import __version__
from dada.api.router import api_router
from dada.compliance.retention import run_retention
from dada.core.backup import create_backup
from dada.core.bodylimit import BodyLimitMiddleware
from dada.core.bootstrap import bootstrap
from dada.core.config import get_settings
from dada.core.db import checkpoint_wal, get_engine
from dada.core.event_bus import event_bus
from dada.core.logging import setup_logging
from dada.core.scheduler import make_scheduler
from dada.modules.press.analysis import process_articles
from dada.modules.press.ingestion import get_source, ingest_all
from dada.modules.validator.transcription_api import UPLOAD_PATH

log = logging.getLogger(__name__)


def _scheduled_ingest() -> None:
    with Session(get_engine()) as session:
        ingest_all(session, get_source())


def _scheduled_retention() -> None:
    with Session(get_engine()) as session:
        run_retention(session)
    checkpoint_wal()
    # La còpia es fa després de la purga: no conté res que la retenció ja hagi esborrat
    try:
        create_backup()
    except Exception:
        log.exception("No s'ha pogut fer la còpia de seguretat diària")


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
    scheduler = make_scheduler()
    # Retenció RGPD diària + còpia de seguretat (totes dues modalitats); la ingesta RSS periòdica només en live
    scheduler.add_job(_scheduled_retention, "cron", hour=3, minute=30, id="retention", replace_existing=True)
    if not settings.is_demo:
        scheduler.add_job(
            _scheduled_ingest, "interval", minutes=settings.ingest_interval_minutes,
            id="rss-ingest", max_instances=1, coalesce=True, replace_existing=True,
            # primera passada en arrencar, no al cap de l'interval
            **({"next_run_time": datetime.now(UTC)} if settings.ingest_on_startup else {}),
        )
        log.info("Ingesta RSS programada cada %s min", settings.ingest_interval_minutes)
    scheduler.start()
    _app.state.scheduler = scheduler
    yield
    scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    settings = get_settings()
    # En remot no s'exposa la documentació interactiva (ADR 0011); l'esquema segueix disponible en local.
    hidden = {"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.is_remote else {}
    app = FastAPI(
        title="DADA", version=__version__, lifespan=lifespan,
        description="Detector d'Afirmacions, Debats i Actualitat", **hidden,
    )
    # Ordre: l'últim afegit és el més extern. TrustedHost (Host) → CORS → límit de mida → rutes.
    if settings.is_remote:
        app.add_middleware(
            BodyLimitMiddleware, max_bytes=settings.max_body_bytes,
            overrides={UPLOAD_PATH: settings.transcription_max_upload_bytes},
        )
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", "Accept", "Authorization", "X-DADA-Client"],
        expose_headers=["Content-Disposition"], max_age=600,
    )
    if settings.is_remote:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
    app.include_router(api_router)
    return app


app = create_app()
