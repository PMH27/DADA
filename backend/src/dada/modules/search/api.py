"""API pública del Cercador (ADR 0018): només lectura; té límit de peticions per IP i una cau curta per consulta."""

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session

from dada.core.db import get_session
from dada.core.ratelimit import rate_limited
from dada.modules.search import service

router = APIRouter(prefix="/api/search", tags=["cercador"])
_limit = rate_limited("search", "search_rate_per_minute")


@router.get("", response_model=service.SearchOut, dependencies=[Depends(_limit)])
def search(
    q: str = Query(..., min_length=2, max_length=100),
    days: int = Query(90, ge=1, le=90),
    drop: list[str] = Query(default_factory=list, max_length=16),
    session: Session = Depends(get_session),
) -> service.SearchOut:
    """Com en parla cada mitjà: angle dels titulars i posició aproximada als dos eixos, amb els titulars com a prova."""
    return service.search(session, q, days=days, drop_terms={d[:40] for d in drop})


@router.get("/stats")
def stats(session: Session = Depends(get_session)) -> dict:
    return service.stats(session)
