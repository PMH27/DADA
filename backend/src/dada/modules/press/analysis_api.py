from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session

from dada.core.analysis_config import FramingConfig, framing_config
from dada.core.db import get_session
from dada.modules.press.analysis import (
    BlindspotAlert,
    OutletFraming,
    Snapshot,
    TopicDetail,
    TopicSummary,
    process_articles,
)

router = APIRouter(prefix="/api", tags=["anàlisi"])


@router.get("/topics", response_model=list[TopicSummary])
def list_topics(
    min_outlets: int | None = Query(None, ge=1),
    limit: int = Query(50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> list[TopicSummary]:
    """Temes (clústers) de la finestra, amb la cobertura per banda i eix."""
    snap = Snapshot(session)
    return [snap.summary(cid) for cid in snap.topic_ids(min_outlets)[:limit]]


@router.get("/topics/{topic_id}", response_model=TopicDetail)
def get_topic(topic_id: int, session: Session = Depends(get_session)) -> TopicDetail:
    snap = Snapshot(session)
    if topic_id not in snap.by_cluster:
        raise HTTPException(404, "Tema no trobat (o fora de la finestra d'anàlisi)")
    return snap.detail(topic_id)


@router.get("/blindspots", response_model=list[BlindspotAlert])
def list_blindspots(session: Session = Depends(get_session)) -> list[BlindspotAlert]:
    """Temes coberts en un extrem de l'espectre i ignorats a l'altre."""
    return Snapshot(session).blindspots()


@router.get("/framing/outlets", response_model=list[OutletFraming])
def framing_by_outlet(session: Session = Depends(get_session)) -> list[OutletFraming]:
    """Termòmetre de framing mitjà per mitjà (finestra d'anàlisi)."""
    return Snapshot(session).outlet_framing()


@router.get("/framing/config", response_model=FramingConfig)
def framing_settings() -> FramingConfig:
    """Pesos i franges del termòmetre de framing (metodologia pública)."""
    return framing_config()


@router.post("/press/process")
def reprocess(session: Session = Depends(get_session)) -> dict:
    """Torna a executar clustering i framing sobre els articles nous."""
    return process_articles(session)
