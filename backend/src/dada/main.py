"""App factory de FastAPI."""

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session, select
from starlette.middleware.trustedhost import TrustedHostMiddleware

from dada import __version__
from dada.ai import local_jobs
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
from dada.domain.models import OutletAutoClassification
from dada.modules.press.analysis import process_articles
from dada.modules.press.auto_classification import weekly as weekly_classification
from dada.modules.press.ingestion import get_source, ingest_all
from dada.modules.search.ai_engine import GroqEngine
from dada.modules.search.scheduler import run_angle_pass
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


def _scheduled_outlet_classification() -> None:
    """Setmanal (ADR 0016): audiència del CEO (mensual), feines d'enfocament per a la IA local i recàlcul amb avisos."""
    try:
        with Session(get_engine()) as session:
            weekly_classification(session)
    except Exception:
        log.exception("No s'ha pogut recalcular la classificació automàtica de mitjans")


def _scheduled_angle_pass() -> None:
    try:
        with Session(get_engine()) as session:
            run_angle_pass(session)
    except Exception:  # noqa: BLE001 — una passada fallida no ha d'aturar el planificador
        log.exception("No s'ha pogut fer la passada d'IA del Cercador")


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
    with Session(get_engine()) as session:
        first_time = session.exec(select(OutletAutoClassification).limit(1)).first() is None
    scheduler.add_job(
        _scheduled_outlet_classification, "cron", day_of_week="mon", hour=4, minute=15, id="outlet-classification",
        max_instances=1, coalesce=True, replace_existing=True,
        # la primera vegada no s'espera al dilluns (en live, al cap de 2 min per no frenar l'arrencada)
        **({"next_run_time": datetime.now(UTC) + timedelta(seconds=120)} if first_time and not settings.is_demo else {}),
    )
    if first_time and settings.is_demo:  # demo: càlcul local i ràpid (fixtures), perquè les pantalles el tinguin de seguida
        _scheduled_outlet_classification()
    if not settings.is_demo:
        scheduler.add_job(
            _scheduled_ingest, "interval", minutes=settings.ingest_interval_minutes,
            id="rss-ingest", max_instances=1, coalesce=True, replace_existing=True,
            # primera passada en arrencar, no al cap de l'interval
            **({"next_run_time": datetime.now(UTC)} if settings.ingest_on_startup else {}),
        )
        log.info("Ingesta RSS programada cada %s min", settings.ingest_interval_minutes)
        if GroqEngine(settings).available or local_jobs.enabled(settings):  # IA del Cercador (ADR 0018); mai en demo
            scheduler.add_job(
                _scheduled_angle_pass, "interval", minutes=settings.angle_ai_interval_minutes, id="angle-ai",
                max_instances=1, coalesce=True, replace_existing=True, next_run_time=datetime.now(UTC) + timedelta(seconds=90),
            )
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
