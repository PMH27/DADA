"""API del validador (Fase 2): `/api/validator/*`.

- `POST /url`        article (URL de notícia) o vídeo de YouTube; DADA descarrega només la pàgina d'un article (descàrrega segura, ADR 0010).
- `POST /text`       text d'una notícia enganxat per la persona (mitjà bloquejat, de pagament…); cap petició de xarxa.
- `POST /transcript` transcripció enganxada o pujada (.vtt/.srt/text amb marques de temps); `video_url` només serveix per als enllaços de temps.
- `GET  /runs/{id}`  informe desat (sense el cos ni la transcripció, que no es desen).
- `GET  /runs/{id}/export?format=json|csv|md`  exportació sense el cos íntegre.

Seguretat: els POST escriuen a la BD i poden fer peticions de xarxa, així que passen per `core.guards.require_client("validator")`
(capçalera `X-DADA-Client`, `Host` local en local, `Origin` de `CORS_ORIGINS`; en remot l'`Origin` és obligatori). En remot (ADR 0011):
límit de ritme per IP, descàrrega d'URL tancada per defecte (`VALIDATOR_URL_FETCH=off|token`; amb `token` cal `Authorization: Bearer`),
topall de descàrregues simultànies i claus d'accés per informe (`?k=`), perquè els ids són seqüencials.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlmodel import Session

from dada.core.access import issue, require_key
from dada.core.config import get_settings
from dada.core.db import get_session
from dada.core.guards import require_admin, require_client
from dada.core.ratelimit import fetch_gate, rate_limited
from dada.modules.validator.export import export_csv, export_json, export_markdown
from dada.modules.validator.service import (
    ValidationReportOut,
    ValidatorError,
    build_report,
    detect_speakers,
    validate_article_text,
    validate_article_url,
    validate_transcript,
    validate_video_url,
)
from dada.modules.validator.transcript import MAX_SPEAKER_CHARS
from dada.modules.validator.youtube import parse_video_id

CLIENT_VALUE = "validator"
MAX_SPEAKERS = 30
MAX_INPUT = 400_000  # = VALIDATOR_MAX_INPUT_CHARS per defecte; el servei torna a comprovar-ho amb la configuració

router = APIRouter(prefix="/api/validator", tags=["validador"])


_client_guard = require_client(CLIENT_VALUE)
_analysis_limit = rate_limited("validator", "rate_limit_per_minute")
_url_limit = rate_limited("validator-url", "url_fetch_rate_per_minute")
_speakers_limit = rate_limited("validator-speakers", "rate_limit_per_minute")  # comptador propi: no gasta el de les anàlisis


def _issue(report: ValidationReportOut) -> ValidationReportOut:
    report.access_key = issue("run", report.run_id)  # només en remot; en local és None
    return report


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
    origin: Literal["pasted", "uploaded", "transcribed"] = "pasted"
    # Parlants de la transcripció → actor de l'Hemeroteca (slug) o null per deixar-lo sense assignar
    speakers: dict[str, str | None] | None = Field(None, max_length=MAX_SPEAKERS)

    @field_validator("speakers")
    @classmethod
    def _check_speakers(cls, value: dict[str, str | None] | None) -> dict[str, str | None] | None:
        if value is None:
            return None
        for label, slug in value.items():
            if not label.strip() or len(label) > MAX_SPEAKER_CHARS:
                raise ValueError("Etiqueta de parlant buida o massa llarga.")
            if slug is not None and len(slug) > 80:
                raise ValueError("Slug d'actor massa llarg.")
        return {label.strip(): (slug.strip() or None) if slug else None for label, slug in value.items()}


class SpeakersIn(_In):
    transcript: str = Field(min_length=3, max_length=MAX_INPUT)


class DetectedSpeaker(BaseModel):
    label: str
    cues: int
    suggested_actor_slug: str | None
    suggested_actor_name: str | None


class SpeakersOut(BaseModel):
    format: str
    cues: int
    speakers: list[DetectedSpeaker]


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _run(call):
    try:
        return call()
    except ValidatorError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/url", response_model=ValidationReportOut, dependencies=[Depends(_client_guard), Depends(_url_limit)]
)
def validate_url(request: Request, body: UrlIn, session: Session = Depends(get_session)) -> ValidationReportOut:
    """URL d'una notícia o d'un vídeo de YouTube. Si l'accés està bloquejat, retorna un informe buit amb el motiu (i no es desa res)."""
    url, speaker = body.url.strip(), _clean(body.speaker_slug)
    if parse_video_id(url):  # un vídeo no fa cap petició de xarxa (la transcripció la dóna la persona)
        return _issue(_run(lambda: validate_video_url(session, url, speaker_slug=speaker)))
    s = get_settings()
    mode = s.url_fetch_mode
    if mode == "off":
        raise HTTPException(403, "Aquest servidor no descarrega pàgines d'Internet. Enganxa el text de la notícia a la pestanya «Text».")
    if mode == "token":
        require_admin(request)
    if s.is_remote and not s.is_demo:  # descàrrega real des del núvol: límit de simultànies
        with fetch_gate.slot(s.url_fetch_max_concurrent):
            return _issue(_run(lambda: validate_article_url(session, url, speaker_slug=speaker)))
    return _issue(_run(lambda: validate_article_url(session, url, speaker_slug=speaker)))


@router.post(
    "/text", response_model=ValidationReportOut, dependencies=[Depends(_client_guard), Depends(_analysis_limit)]
)
def validate_text(body: TextIn, session: Session = Depends(get_session)) -> ValidationReportOut:
    return _issue(_run(
        lambda: validate_article_text(
            session, body.title.strip(), body.text, url=_clean(body.url), speaker_slug=_clean(body.speaker_slug)
        )
    ))


@router.post(
    "/transcript", response_model=ValidationReportOut, dependencies=[Depends(_client_guard), Depends(_analysis_limit)]
)
def validate_transcript_text(body: TranscriptIn, session: Session = Depends(get_session)) -> ValidationReportOut:
    return _issue(_run(
        lambda: validate_transcript(
            session, body.transcript, video_url=_clean(body.video_url), title=body.title.strip(), channel=_clean(body.channel),
            speaker_slug=_clean(body.speaker_slug), origin=body.origin, speakers=body.speakers,
        )
    ))


@router.post(
    "/transcript/speakers", response_model=SpeakersOut, dependencies=[Depends(_client_guard), Depends(_speakers_limit)]
)
def preview_speakers(body: SpeakersIn, session: Session = Depends(get_session)) -> SpeakersOut:
    """Parlants detectats a la transcripció i l'actor suggerit per a cadascun, per assignar-los ABANS de verificar. No desa res."""
    return SpeakersOut(**_run(lambda: detect_speakers(session, body.transcript)))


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


def _load_run(request: Request, session: Session, run_id: int, key: str | None) -> ValidationReportOut:
    require_key("run", run_id, key, request)  # en remot: sense la clau (o el token d'administració), 404
    try:
        report = build_report(session, run_id)
    except ValidatorError as exc:
        raise HTTPException(404, str(exc)) from exc
    report.access_key = key if get_settings().is_remote else None
    return report


@router.get("/runs/{run_id}", response_model=ValidationReportOut)
def get_run(
    request: Request, run_id: int, k: str | None = Query(None, max_length=64), session: Session = Depends(get_session)
) -> ValidationReportOut:
    """Informe desat. No inclou la transcripció (només viu a la resposta de creació). En remot cal la clau `k`."""
    return _load_run(request, session, run_id, k)


@router.get("/runs/{run_id}/export")
def export_run(
    request: Request,
    run_id: int,
    format: Literal["json", "csv", "md"] = Query("json"),
    k: str | None = Query(None, max_length=64),
    session: Session = Depends(get_session),
) -> Response:
    report = _load_run(request, session, run_id, k)
    name = f"validacio-{run_id}"
    if format == "csv":
        body, media, ext = export_csv(report), "text/csv; charset=utf-8", "csv"
    elif format == "md":
        body, media, ext = export_markdown(report), "text/markdown; charset=utf-8", "md"
    else:
        body, media, ext = export_json(report), "application/json", "json"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"'})
