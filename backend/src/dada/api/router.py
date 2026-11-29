"""Agregació de routers. Les fases 2 i 3 hi registren els seus mòduls."""

from fastapi import APIRouter, Depends, Request
from sqlmodel import Session, func, select

from dada import __version__
from dada.ai.factory import select_provider
from dada.ai.local_api import router as local_ai_router
from dada.api.admin import router as admin_router
from dada.compliance.api import router as compliance_router
from dada.core.config import get_settings
from dada.core.db import get_session
from dada.core.guards import admin_presented
from dada.domain.models import Actor, Article, Outlet, SourceHealth
from dada.modules.factcheck.api import router as factcheck_router
from dada.modules.press.analysis_api import router as analysis_router
from dada.modules.press.api import router as press_router
from dada.modules.press.auto_classification_api import router as auto_classification_router
from dada.modules.press.capture import router as capture_router
from dada.modules.press.ingestion import FAILING_AFTER
from dada.modules.press.proposals_api import router as proposals_router
from dada.modules.search.api import router as search_router
from dada.modules.trackrecord.api import router as trackrecord_router
from dada.modules.validator.api import router as validator_router
from dada.modules.validator.transcription import worker_seen
from dada.modules.validator.transcription_api import router as transcription_router

api_router = APIRouter()


@api_router.get("/api/health", tags=["sistema"])
def health(session: Session = Depends(get_session)) -> dict:
    s = get_settings()
    count = lambda model: session.exec(select(func.count()).select_from(model)).one()  # noqa: E731
    return {
        "status": "ok",
        "version": __version__,
        "mode": s.dada_mode,
        "ai_provider": s.ai_provider,
        "ai_effective": select_provider(s).effective,
        "counts": {"outlets": count(Outlet), "articles": count(Article), "actors": count(Actor)},
        # Fonts que porten `FAILING_AFTER` passades seguides sense dades (només en live)
        "sources_failing": session.exec(
            select(func.count()).select_from(SourceHealth).where(SourceHealth.consecutive_failures >= FAILING_AFTER)
        ).one(),
    }


@api_router.get("/api/system/capabilities", tags=["sistema"])
def capabilities(request: Request) -> dict:
    """Què permet aquest servidor (per a la UI): desplegament, descàrrega d'URL, si hi ha administració i si el token presentat és vàlid."""
    s = get_settings()
    return {
        "deployment": s.dada_deployment,
        "mode": s.dada_mode,
        "url_fetch": s.url_fetch_mode,  # on | token | off
        "admin_configured": s.admin_token is not None,
        "admin": admin_presented(request),
        # Transcripció automàtica (ADR 0015): fitxers via Speechmatics · enllaços via l'ordinador de la persona
        "transcription": {
            "file": s.is_demo or s.speechmatics_api_key is not None,
            "url": s.is_demo or s.worker_token is not None,
            "worker_seen_at": (seen.isoformat() if (seen := worker_seen()) else None),
            "max_upload_bytes": s.transcription_max_upload_bytes,
        },
    }


api_router.include_router(admin_router)
api_router.include_router(press_router)
api_router.include_router(search_router)
api_router.include_router(capture_router)
api_router.include_router(proposals_router)
api_router.include_router(auto_classification_router)
api_router.include_router(analysis_router)
api_router.include_router(compliance_router)
api_router.include_router(factcheck_router)
api_router.include_router(trackrecord_router)
api_router.include_router(validator_router)
api_router.include_router(transcription_router)
api_router.include_router(local_ai_router)
