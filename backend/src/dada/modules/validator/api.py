"""API del validador (Fase 2): `/api/validator/*`.

- `POST /url`        article (URL de notícia) o vídeo de YouTube; DADA descarrega només la pàgina d'un article (descàrrega segura, ADR 0010).
- `POST /text`       text d'una notícia enganxat per la persona (mitjà bloquejat, de pagament…); cap petició de xarxa.
- `POST /transcript` transcripció enganxada o pujada (.vtt/.srt/text amb marques de temps); `video_url` només serveix per als enllaços de temps.
- `GET  /runs/{id}`  informe desat (sense el cos ni la transcripció, que no es desen).
- `GET  /runs/{id}/export?format=json|csv|md`  exportació sense el cos íntegre.

Seguretat: els POST escriuen a la BD i poden fer peticions de xarxa, així que exigeixen `Host` local i la capçalera `X-DADA-Client: validator`
(no és una capçalera «simple»: un altre web no la pot enviar sense preflight CORS) i, si hi ha `Origin`, que sigui de `CORS_ORIGINS`.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from dada.core.config import get_settings
from dada.core.db import get_session
from dada.modules.press.capture import CLIENT_HEADER, LOCAL_HOSTS
from dada.modules.validator.export import export_csv, export_json, export_markdown
from dada.modules.validator.service import (
    ValidationReportOut,
    ValidatorError,
    build_report,
    validate_article_text,
    validate_article_url,
    validate_transcript,
    validate_video_url,
)
from dada.modules.validator.youtube import parse_video_id

CLIENT_VALUE = "validator"
MAX_INPUT = 400_000  # = VALIDATOR_MAX_INPUT_CHARS per defecte; el servei torna a comprovar-ho amb la configuració

router = APIRouter(prefix="/api/validator", tags=["validador"])


def require_local_client(request: Request) -> None:
    if (request.url.hostname or "").lower() not in LOCAL_HOSTS:
        raise HTTPException(403, "Només s'accepta des de localhost")
    if request.headers.get(CLIENT_HEADER) != CLIENT_VALUE:
        raise HTTPException(403, "Falta la capçalera X-DADA-Client: validator")
    origin = request.headers.get("origin")
    if origin and origin not in get_settings().cors_origins:
        raise HTTPException(403, "Origen no permès")


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UrlIn(_In):
    url: str = Field(min_length=4, max_length=2000)
    speaker_slug: str | None = Field(None, max_length=80)


class TextIn(_In):
    title: str = Field("", max_length=300)
    text: str = Field(min_length=20, max_length=MAX_INPUT)
    url: str | None = Field(None, max_length=2000)
    speaker_slug: str | None = Field(None, max_length=80)


class TranscriptIn(_In):
    transcript: str = Field(min_length=3, max_length=MAX_INPUT)
    video_url: str | None = Field(None, max_length=2000)
    title: str = Field("", max_length=300)
    channel: str | None = Field(None, max_length=120)
    speaker_slug: str | None = Field(None, max_length=80)
    origin: Literal["pasted", "uploaded"] = "pasted"


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _run(call):
    try:
        return call()
    except ValidatorError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/url", response_model=ValidationReportOut, dependencies=[Depends(require_local_client)])
def validate_url(body: UrlIn, session: Session = Depends(get_session)) -> ValidationReportOut:
    """URL d'una notícia o d'un vídeo de YouTube. Si l'accés està bloquejat, retorna un informe buit amb el motiu (i no es desa res)."""
    url, speaker = body.url.strip(), _clean(body.speaker_slug)
    if parse_video_id(url):
        return _run(lambda: validate_video_url(session, url, speaker_slug=speaker))
    return _run(lambda: validate_article_url(session, url, speaker_slug=speaker))


@router.post("/text", response_model=ValidationReportOut, dependencies=[Depends(require_local_client)])
def validate_text(body: TextIn, session: Session = Depends(get_session)) -> ValidationReportOut:
    return _run(
        lambda: validate_article_text(
            session, body.title.strip(), body.text, url=_clean(body.url), speaker_slug=_clean(body.speaker_slug)
        )
    )


@router.post("/transcript", response_model=ValidationReportOut, dependencies=[Depends(require_local_client)])
def validate_transcript_text(body: TranscriptIn, session: Session = Depends(get_session)) -> ValidationReportOut:
    return _run(
        lambda: validate_transcript(
            session, body.transcript, video_url=_clean(body.video_url), title=body.title.strip(), channel=_clean(body.channel),
            speaker_slug=_clean(body.speaker_slug), origin=body.origin,
        )
    )


@router.get("/examples")
def examples() -> dict:
    """Exemples per provar el validador en mode demo (fixtures sintètiques). En mode live no n'hi ha."""
    if not get_settings().is_demo:
        return {"url": [], "video": [], "text": None, "transcript": None}
    return {
        "url": [
            {"title": "Notícia d'economia (3 afirmacions verificables)", "value": "https://demo.dada.local/economia/atur-baixa"},
            {"title": "Notícia de pagament (només part pública)", "value": "https://demo.dada.local/economia/nomes-per-a-subscriptors"},
            {"title": "Mitjà que bloqueja l'accés (403)", "value": "https://demo.dada.local/economia/bloquejat"},
        ],
        "video": [{"title": "Debat d'economia (transcripció d'exemple)", "value": "demo-atur-01"}],
        "text": {
            "title": "Exemple enganxat",
            "text": "Marta Vidal ha afirmat que la reforma laboral ha fracassat. Segons l'INE, l'atur a Espanya és del 10,9% el tercer "
                    "trimestre del 2026. Crec que el Govern ho fa malament. L'atur a Espanya és del 14% el tercer trimestre del 2026.",
        },
        "transcript": {
            "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "title": "Exemple de transcripció enganxada",
            "text": "0:00 Bona nit i benvinguts al debat d'economia.\n0:04 Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.\n"
                    "0:14 Jo crec que el Govern ho ha fet molt malament.\n0:20 El deute públic d'Espanya és del 101,2% del PIB el segon trimestre del 2026.\n"
                    "0:27 L'atur a Espanya és del 14% el tercer trimestre del 2026.",
        },
    }


@router.get("/runs/{run_id}", response_model=ValidationReportOut)
def get_run(run_id: int, session: Session = Depends(get_session)) -> ValidationReportOut:
    """Informe desat. No inclou la transcripció (només viu a la resposta de creació)."""
    try:
        return build_report(session, run_id)
    except ValidatorError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/runs/{run_id}/export")
def export_run(
    run_id: int, format: Literal["json", "csv", "md"] = Query("json"), session: Session = Depends(get_session)
) -> Response:
    report = get_run(run_id, session)
    name = f"validacio-{run_id}"
    if format == "csv":
        body, media, ext = export_csv(report), "text/csv; charset=utf-8", "csv"
    elif format == "md":
        body, media, ext = export_markdown(report), "text/markdown; charset=utf-8", "md"
    else:
        body, media, ext = export_json(report), "application/json", "json"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"'})
