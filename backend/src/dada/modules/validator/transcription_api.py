"""API de transcripció automàtica (ADR 0015).

- `POST /api/transcription/jobs/file?language=ca` — cos binari (l'àudio o el vídeo, sense multipart: cap paquet nou) → Speechmatics.
- `POST /api/transcription/jobs/url` — {url, language} → cua per a l'ordinador de la persona.
- `GET /api/transcription/jobs/{id}` — estat; quan ha acabat, el WebVTT amb parlants.
- `/api/transcription/worker/*` — només per a l'ordinador (`Authorization: Bearer <WORKER_TOKEN>`).

En remot tot el que no és del treballador exigeix el token d'administració: té cost (Speechmatics) i fa feina a l'ordinador.
"""

from __future__ import annotations

import hmac
import os
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool

from dada.core.config import get_settings
from dada.core.db import get_session
from dada.core.guards import require_admin_if_remote, require_client
from dada.core.ratelimit import rate_limited
from dada.domain.models import TranscriptionJob
from dada.modules.validator import transcription as T

UPLOAD_PATH = "/api/transcription/jobs/file"
ACCEPTED_TYPES = ("audio/", "video/", "application/octet-stream")

router = APIRouter(prefix="/api/transcription", tags=["validador"])
_client_guard = require_client("validator")
_limit = rate_limited("transcription", "url_fetch_rate_per_minute")


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UrlJobIn(_In):
    url: str = Field(min_length=8, max_length=2000)
    language: Literal["ca", "es", "auto"] = "ca"


class WorkerResultIn(_In):
    vtt: str = Field(min_length=10, max_length=400_000)


class WorkerFailIn(_In):
    error: str = Field(min_length=1, max_length=300)


class WorkerJobOut(BaseModel):
    id: str
    url: str
    language: str
    lease_s: int


def _run(call):
    try:
        return call()
    except T.TranscriptionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post(UPLOAD_PATH.removeprefix("/api/transcription"), response_model=T.JobOut,
             dependencies=[Depends(_client_guard), Depends(require_admin_if_remote), Depends(_limit)])
async def upload_file(request: Request, language: str = Query("ca", max_length=8),
                      session: Session = Depends(get_session)) -> T.JobOut:
    """L'àudio arriba en flux a un fitxer temporal, se'n va a Speechmatics i s'esborra. No es desa enlloc més."""
    settings = get_settings()
    ctype = request.headers.get("content-type", "").lower()
    if not ctype.startswith(ACCEPTED_TYPES):
        raise HTTPException(415, "Puja un fitxer d'àudio o de vídeo.")
    if settings.speechmatics_api_key is None and not settings.is_demo:
        raise HTTPException(503, "La transcripció de fitxers no està configurada en aquest servidor (falta SPEECHMATICS_API_KEY).")
    fd, name = tempfile.mkstemp(prefix="dada-audio-")
    path = Path(name)
    size = 0
    try:
        with os.fdopen(fd, "wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > settings.transcription_max_upload_bytes:
                    raise HTTPException(413, "El fitxer és massa gran.")
                fh.write(chunk)
        job = await run_in_threadpool(lambda: _run(lambda: T.create_file_job(session, path, language, settings)))
    finally:
        path.unlink(missing_ok=True)
    return T.job_out(job, settings)


@router.post("/jobs/url", response_model=T.JobOut,
             dependencies=[Depends(_client_guard), Depends(require_admin_if_remote), Depends(_limit)])
def create_url(body: UrlJobIn, session: Session = Depends(get_session)) -> T.JobOut:
    return T.job_out(_run(lambda: T.create_url_job(session, body.url, body.language)))


@router.get("/jobs/{job_id}", response_model=T.JobOut, dependencies=[Depends(require_admin_if_remote)])
def get_job(job_id: str, session: Session = Depends(get_session)) -> T.JobOut:
    job = session.get(TranscriptionJob, job_id) if len(job_id) <= 64 else None
    if job is None:
        raise HTTPException(404, "Feina de transcripció no trobada (o ja esborrada).")
    return T.job_out(_run(lambda: T.refresh(session, job)))


# --- treballador (l'ordinador de la persona) ---------------------------------------------------------------------------

def require_worker(request: Request) -> None:
    token = get_settings().worker_token
    if token is None:
        raise HTTPException(404, "Treballador no configurat")
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer ") or not hmac.compare_digest(
        header[7:].strip().encode(), token.get_secret_value().encode()
    ):
        raise HTTPException(401, "Token del treballador no vàlid", headers={"WWW-Authenticate": "Bearer"})


@router.post("/worker/claim", response_model=WorkerJobOut, dependencies=[Depends(require_worker)],
             responses={204: {"description": "No hi ha cap feina a la cua"}})
def worker_claim(session: Session = Depends(get_session)) -> WorkerJobOut | Response:
    job = T.worker_claim(session)
    if job is None:
        return Response(status_code=204)
    return WorkerJobOut(id=job.id, url=job.source_url or "", language=job.language, lease_s=get_settings().worker_lease_s)


@router.post("/worker/jobs/{job_id}/heartbeat", status_code=204, dependencies=[Depends(require_worker)])
def worker_heartbeat(job_id: str, session: Session = Depends(get_session)) -> Response:
    _run(lambda: T.worker_heartbeat(session, job_id))
    return Response(status_code=204)


@router.post("/worker/jobs/{job_id}/result", status_code=204, dependencies=[Depends(require_worker)])
def worker_result(job_id: str, body: WorkerResultIn, session: Session = Depends(get_session)) -> Response:
    _run(lambda: T.worker_result(session, job_id, body.vtt))
    return Response(status_code=204)


@router.post("/worker/jobs/{job_id}/fail", status_code=204, dependencies=[Depends(require_worker)])
def worker_fail(job_id: str, body: WorkerFailIn, session: Session = Depends(get_session)) -> Response:
    _run(lambda: T.worker_fail(session, job_id, body.error))
    return Response(status_code=204)
