"""Transcripció automàtica (ADR 0015): una *font de segments* més per al validador; el nucli (`pipeline/`) no es toca.

- **B · fitxer → Speechmatics** (servidor, regió UE): l'àudio es passa en flux a Speechmatics i s'esborra; quan la feina acaba
  es baixa el resultat (json-v2 amb parlants), es converteix a WebVTT amb `<v Parlant N>` i s'esborra també la feina a Speechmatics.
- **C · enllaç → l'ordinador de la persona** (`scripts/transcriu.py --treballador`): l'ordinador es connecta amb un token propi,
  agafa la feina, baixa l'àudio a casa (YouTube bloqueja els servidors), transcriu i retorna el WebVTT.

El resultat és text de tercers: només es guarda `transcription_result_hours` hores i mai no s'exporta. L'àudio no es desa mai.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel
from sqlmodel import Session, col, select

from dada.core.config import Settings, get_settings
from dada.domain.models import TranscriptionJob
from dada.modules.validator.transcript import parse_transcript, speakers_in

log = logging.getLogger(__name__)

LANGUAGES = ("ca", "es", "auto")
MAX_ATTEMPTS = 3
CHECK_EVERY_S = 5  # no es pregunta a Speechmatics més sovint que això per feina
MAX_CUE_S = 25.0
GAP_S = 1.5
UNKNOWN_SPEAKER = "Parlant no identificat"
_worker_seen: datetime | None = None  # una sola rèplica (ADR 0011): n'hi ha prou amb memòria


class TranscriptionError(Exception):
    """Error amb un missatge per a la persona (es retorna com a 4xx/5xx)."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


class JobOut(BaseModel):
    id: str
    kind: str
    backend: str
    status: str
    language: str
    source_url: str | None
    error: str | None
    transcript: str | None  # WebVTT amb parlants, només quan status == done
    speakers: int
    cues: int
    simulated: bool
    created_at: datetime
    updated_at: datetime
    note: str


# --- conversió (funcions pures) ---------------------------------------------------------------------------------------

def speaker_label(raw: str | None) -> str:
    if raw and raw.startswith("S") and raw[1:].isdigit():
        return f"Parlant {int(raw[1:])}"
    return UNKNOWN_SPEAKER


def speechmatics_to_cues(payload: dict) -> list[dict]:
    """json-v2 de Speechmatics → trossos {start, end, text, speaker}. Es talla quan canvia el parlant, hi ha un silenci o el tros
    és massa llarg; la puntuació s'enganxa a la paraula anterior."""
    cues: list[dict] = []
    cur: dict | None = None
    for item in payload.get("results") or []:
        alts = item.get("alternatives") or []
        if not alts:
            continue
        content = str(alts[0].get("content") or "")
        if not content:
            continue
        start, end = float(item.get("start_time") or 0.0), float(item.get("end_time") or 0.0)
        if item.get("type") == "punctuation":
            if cur:
                cur["text"] += content
                if content in ".?!" and cur["end"] - cur["start"] >= 4.0:
                    cues.append(cur)
                    cur = None
            continue
        who = speaker_label(alts[0].get("speaker"))
        if cur and (who != cur["speaker"] or start - cur["end"] > GAP_S or end - cur["start"] > MAX_CUE_S):
            cues.append(cur)
            cur = None
        if cur is None:
            cur = {"start": start, "end": end, "text": content, "speaker": who}
        else:
            cur["text"] += " " + content
            cur["end"] = end
    if cur:
        cues.append(cur)
    return cues


def _ts(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cues_to_vtt(cues: list[dict]) -> str:
    lines = ["WEBVTT", ""]
    for c in cues:
        voice = f"<v {_esc(c['speaker'])}>" if c.get("speaker") else ""
        lines += [f"{_ts(c['start'])} --> {_ts(max(c['end'], c['start']))}", f"{voice}{_esc(c['text'].strip())}", ""]
    return "\n".join(lines)


# --- Speechmatics -----------------------------------------------------------------------------------------------------

class SpeechmaticsClient:
    """Client mínim de l'API batch (verificada el 2026-11-29: POST /v2/jobs multipart `config` + `data_file`, GET /v2/jobs/{id},
    GET /v2/jobs/{id}/transcript?format=json-v2, DELETE /v2/jobs/{id})."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        if settings.speechmatics_api_key is None:
            raise TranscriptionError("La transcripció de fitxers no està configurada en aquest servidor (falta SPEECHMATICS_API_KEY).", 503)
        self._base = settings.speechmatics_base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {settings.speechmatics_api_key.get_secret_value()}",
                         "User-Agent": settings.http_user_agent}
        self._client = client

    def _http(self) -> httpx.Client:
        return self._client or httpx.Client(timeout=httpx.Timeout(30.0, write=600.0, read=120.0))

    def _call(self, method: str, path: str, **kw: Any) -> httpx.Response:
        client = self._http()
        try:
            r = client.request(method, self._base + path, headers=self._headers, **kw)
        except httpx.HTTPError as exc:
            raise TranscriptionError(f"No s'ha pogut connectar amb Speechmatics ({type(exc).__name__}).", 502) from exc
        finally:
            if self._client is None:
                client.close()
        if r.status_code == 401:
            raise TranscriptionError("Speechmatics ha rebutjat la clau d'API.", 502)
        if r.status_code == 429:
            raise TranscriptionError("Speechmatics té massa peticions ara mateix: torna-ho a provar d'aquí a una estona.", 503)
        return r

    def submit(self, audio: Path, language: str) -> str:
        config = {"type": "transcription", "transcription_config": {"language": language, "diarization": "speaker"}}
        with audio.open("rb") as fh:
            r = self._call("POST", "/jobs", data={"config": json.dumps(config)}, files={"data_file": ("audio", fh)})
        if r.status_code >= 400:
            raise TranscriptionError(f"Speechmatics no ha acceptat el fitxer (HTTP {r.status_code}).", 502)
        job_id = (r.json() or {}).get("id")
        if not job_id:
            raise TranscriptionError("Speechmatics no ha retornat cap identificador de feina.", 502)
        return str(job_id)

    def status(self, job_id: str) -> tuple[str, str | None]:
        r = self._call("GET", f"/jobs/{job_id}")
        if r.status_code == 404:
            return "deleted", "La feina ja no existeix a Speechmatics."
        if r.status_code >= 400:
            raise TranscriptionError(f"Speechmatics ha respost HTTP {r.status_code}.", 502)
        job = (r.json() or {}).get("job") or {}
        errors = job.get("errors") or []
        return str(job.get("status", "running")), (str(errors[0].get("message", ""))[:200] if errors else None)

    def transcript(self, job_id: str) -> dict:
        r = self._call("GET", f"/jobs/{job_id}/transcript", params={"format": "json-v2"})
        if r.status_code >= 400:
            raise TranscriptionError(f"No s'ha pogut baixar la transcripció (HTTP {r.status_code}).", 502)
        return r.json()

    def delete(self, job_id: str) -> None:
        try:
            self._call("DELETE", f"/jobs/{job_id}")
        except TranscriptionError as exc:  # no és greu: Speechmatics l'esborra igualment als 7 dies
            log.warning("No s'ha pogut esborrar la feina %s de Speechmatics: %s", job_id, exc)


# --- feines -----------------------------------------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def _language(value: str) -> str:
    if value not in LANGUAGES:
        raise TranscriptionError(f"Llengua no admesa: tria'n una de {', '.join(LANGUAGES)}.")
    return value


def _demo_vtt(settings: Settings) -> str:
    return (settings.fixtures_dir / "transcription" / "demo.vtt").read_text(encoding="utf-8")


def create_file_job(session: Session, audio: Path, language: str, settings: Settings | None = None,
                    client: SpeechmaticsClient | None = None) -> TranscriptionJob:
    settings = settings or get_settings()
    language = _language(language)
    if audio.stat().st_size == 0:
        raise TranscriptionError("El fitxer és buit.")
    job = TranscriptionJob(id=uuid.uuid4().hex, kind="file", backend="demo" if settings.is_demo else "speechmatics",
                           language=language)
    if settings.is_demo:  # cap petició de sortida en demo: transcripció d'exemple, marcada com a simulada
        job.status, job.result = "done", _demo_vtt(settings)
    else:
        job.external_id = (client or SpeechmaticsClient(settings)).submit(audio, language)
        job.status = "running"
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def create_url_job(session: Session, url: str, language: str, settings: Settings | None = None) -> TranscriptionJob:
    settings = settings or get_settings()
    language = _language(language)
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")) or len(url) > 2000 or any(c.isspace() for c in url):
        raise TranscriptionError("Cal un enllaç http(s) vàlid.")
    if settings.worker_token is None and not settings.is_demo:
        raise TranscriptionError("Cap ordinador no està configurat per transcriure enllaços (falta WORKER_TOKEN).", 503)
    job = TranscriptionJob(id=uuid.uuid4().hex, kind="url", backend="worker", language=language, source_url=url)
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def _finish(job: TranscriptionJob, vtt: str) -> None:
    job.result, job.status, job.error, job.updated_at = vtt, "done", None, _now()


def _fail(job: TranscriptionJob, message: str) -> None:
    job.status, job.error, job.updated_at = "failed", message[:300], _now()


def refresh(session: Session, job: TranscriptionJob, settings: Settings | None = None,
            client: SpeechmaticsClient | None = None) -> TranscriptionJob:
    """Posa al dia una feina de Speechmatics (com a molt cada CHECK_EVERY_S) i torna a la cua les del treballador caducades."""
    settings = settings or get_settings()
    now = _now()
    if job.backend == "worker" and job.status == "running" and (_aware(job.lease_until) or now) < now:
        _requeue_or_fail(job)
        session.add(job)
        session.commit()
    if job.backend != "speechmatics" or job.status != "running":
        return job
    checked = _aware(job.checked_at)
    if checked and (now - checked).total_seconds() < CHECK_EVERY_S:
        return job
    sm = client or SpeechmaticsClient(settings)
    job.checked_at = now
    status, error = sm.status(job.external_id or "")
    if status == "done":
        cues = speechmatics_to_cues(sm.transcript(job.external_id or ""))
        if cues:
            _finish(job, cues_to_vtt(cues))
        else:
            _fail(job, "Speechmatics no hi ha trobat cap paraula (és un fitxer amb veu?).")
        sm.delete(job.external_id or "")  # no deixem l'àudio ni el text a Speechmatics més del necessari
    elif status in ("rejected", "deleted", "expired"):
        _fail(job, error or f"Speechmatics ha marcat la feina com a «{status}».")
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def _requeue_or_fail(job: TranscriptionJob) -> None:
    if job.attempts >= MAX_ATTEMPTS:
        _fail(job, "L'ordinador no ha acabat la feina després de diversos intents.")
    else:
        job.status, job.lease_until, job.updated_at = "queued", None, _now()


def worker_seen() -> datetime | None:
    return _worker_seen


def touch_worker() -> None:
    global _worker_seen
    _worker_seen = _now()


def worker_claim(session: Session, settings: Settings | None = None) -> TranscriptionJob | None:
    """La feina d'enllaç més antiga a la cua (o una de caducada) passa a `running` amb un termini."""
    settings = settings or get_settings()
    touch_worker()
    now = _now()
    for stale in session.exec(select(TranscriptionJob).where(
        TranscriptionJob.backend == "worker", TranscriptionJob.status == "running",
    )).all():
        if (_aware(stale.lease_until) or now) < now:
            _requeue_or_fail(stale)
            session.add(stale)
    session.commit()
    job = session.exec(
        select(TranscriptionJob).where(TranscriptionJob.backend == "worker", TranscriptionJob.status == "queued")
        .order_by(col(TranscriptionJob.created_at)).limit(1)
    ).first()
    if job is None:
        return None
    job.status, job.attempts = "running", job.attempts + 1
    job.lease_until, job.updated_at = now + timedelta(seconds=settings.worker_lease_s), now
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def _worker_job(session: Session, job_id: str) -> TranscriptionJob:
    job = session.get(TranscriptionJob, job_id)
    if job is None or job.backend != "worker" or job.status != "running":
        raise TranscriptionError("Aquesta feina no és en curs per a l'ordinador.", 409)
    return job


def worker_heartbeat(session: Session, job_id: str, settings: Settings | None = None) -> TranscriptionJob:
    settings = settings or get_settings()
    touch_worker()
    job = _worker_job(session, job_id)
    job.lease_until, job.updated_at = _now() + timedelta(seconds=settings.worker_lease_s), _now()
    session.add(job)
    session.commit()
    return job


def worker_result(session: Session, job_id: str, vtt: str, settings: Settings | None = None) -> TranscriptionJob:
    settings = settings or get_settings()
    touch_worker()
    job = _worker_job(session, job_id)
    if len(vtt) > settings.validator_max_input_chars:
        raise TranscriptionError("La transcripció és més llarga del que accepta el validador.")
    cues, fmt = parse_transcript(vtt)
    if fmt not in ("vtt_srt", "json") or not cues:  # el treballador sempre envia WebVTT (o JSON) amb marques de temps
        raise TranscriptionError("La transcripció no té cap línia amb marca de temps.")
    _finish(job, vtt)
    session.add(job)
    session.commit()
    return job


def worker_fail(session: Session, job_id: str, message: str) -> TranscriptionJob:
    touch_worker()
    job = _worker_job(session, job_id)
    _fail(job, f"L'ordinador ha informat d'un error: {message}")
    session.add(job)
    session.commit()
    return job


NOTE = ("Transcripció automàtica: revisa-la i assigna els parlants abans de verificar. DADA no desa l'àudio i esborra aquest "
        "text passades {h} hores.")


def job_out(job: TranscriptionJob, settings: Settings | None = None) -> JobOut:
    settings = settings or get_settings()
    transcript = job.result if job.status == "done" else None
    speakers = cues = 0
    if transcript:
        parsed, _fmt = parse_transcript(transcript)
        cues, speakers = len(parsed), len(speakers_in(parsed))
    return JobOut(
        id=job.id, kind=job.kind, backend=job.backend, status=job.status, language=job.language, source_url=job.source_url,
        error=job.error, transcript=transcript, speakers=speakers, cues=cues, simulated=job.backend == "demo",
        created_at=job.created_at, updated_at=job.updated_at, note=NOTE.format(h=settings.transcription_result_hours),
    )


def purge(session: Session, settings: Settings | None = None, *, now: datetime | None = None, dry_run: bool = False) -> dict:
    """Retenció: el text de la transcripció s'esborra passades `transcription_result_hours`; la feina, als 7 dies."""
    settings = settings or get_settings()
    now = now or _now()
    text_cut = now - timedelta(hours=settings.transcription_result_hours)
    row_cut = now - timedelta(days=7)
    with_text = session.exec(select(TranscriptionJob).where(
        col(TranscriptionJob.result).is_not(None), col(TranscriptionJob.created_at) < text_cut,
    )).all()
    old = session.exec(select(TranscriptionJob).where(col(TranscriptionJob.created_at) < row_cut)).all()
    report = {"transcription_texts": len(with_text), "transcription_jobs": len(old)}
    if not dry_run:
        for job in with_text:
            job.result = None
            session.add(job)
        for job in old:
            session.delete(job)
    return report
