"""Endpoints de l'ordinador per a les feines d'IA local (ADR 0017). Mateix token que el treballador de transcripció."""

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from dada.ai import local_jobs as L
from dada.core.db import get_session
from dada.modules.validator.transcription_api import require_worker

router = APIRouter(prefix="/api/ai/worker", tags=["ia-local"], dependencies=[Depends(require_worker)])


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OutputIn(_In):
    id: str = Field(max_length=40)
    output: dict | None = None


class ResultIn(_In):
    model: str = Field(min_length=1, max_length=80)
    items: list[OutputIn] = Field(max_length=200)


class FailIn(_In):
    error: str = Field(min_length=1, max_length=300)


def _run(call):
    try:
        return call()
    except L.LocalJobError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/claim", response_model=None, responses={204: {"description": "No hi ha cap feina d'IA a la cua"}})
def claim(session: Session = Depends(get_session)) -> dict | Response:
    job = L.claim(session)
    return Response(status_code=204) if job is None else L.public_view(job)


@router.post("/jobs/{job_id}/heartbeat", status_code=204)
def heartbeat(job_id: str, session: Session = Depends(get_session)) -> Response:
    _run(lambda: L.heartbeat(session, job_id))
    return Response(status_code=204)


@router.post("/jobs/{job_id}/result")
def result(job_id: str, body: ResultIn, session: Session = Depends(get_session)) -> dict:
    return _run(lambda: L.submit(session, job_id, body.model, [i.model_dump() for i in body.items]))


@router.post("/jobs/{job_id}/fail", status_code=204)
def fail(job_id: str, body: FailIn, session: Session = Depends(get_session)) -> Response:
    _run(lambda: L.fail(session, job_id, body.error))
    return Response(status_code=204)
