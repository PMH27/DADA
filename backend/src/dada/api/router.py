"""Agregació de routers. Les fases 2 i 3 hi registren els seus mòduls."""

from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from dada import __version__
from dada.core.config import get_settings
from dada.core.db import get_session
from dada.domain.models import Actor, Article, Outlet
from dada.modules.press.api import router as press_router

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
        "counts": {"outlets": count(Outlet), "articles": count(Article), "actors": count(Actor)},
    }


api_router.include_router(press_router)
