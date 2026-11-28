"""Orquestració del validador (Fase 2): extreu text -> `verify_text` (nucli intacte) -> neteja del cos -> informe.

Garanties (ADR 0010):
- El cos de l'article/transcripció NOMÉS viu en memòria. Després de cada crida al pipeline, aquí mateix (sense tocar `pipeline/`):
  el text dels `TextSegment` es buida, les frases no verificables (opinions…) s'esborren de `Claim`, i l'entrada del registre d'IA
  de `classify_claims` se substitueix per longitud + hash. Es desen només les afirmacions verificables (una frase literal cadascuna),
  els veredictes amb font oficial, les metadades públiques, el resum extractiu (≤ 3 frases) i els segons del vídeo.
- Si falla enmig, el que ja s'havia generat es neteja també (`except BaseException`).
- Amb un proveïdor LLM remot, el cos de tercers no surt de la màquina: s'usa `rules` tret que `VALIDATOR_ALLOW_REMOTE_LLM=true`.
- Les contradiccions són només candidates «possible contradicció — pendent de revisió humana» (mai `Contradiction`).
"""

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlsplit

from pydantic import BaseModel
from sqlalchemy import delete, event, update
from sqlmodel import Session, col, select

from dada.ai import local_jobs
from dada.ai.audit import AuditedProvider
from dada.ai.base import AIProvider
from dada.ai.factory import select_provider
from dada.ai.rules.provider import RulesProvider
from dada.connectors.official.registry import OfficialGateway
from dada.core.config import Settings, get_settings
from dada.core.text import normalize
from dada.domain.enums import SegmentSource
from dada.domain.models import (
    Actor,
    AIDecisionLog,
    Claim,
    Evidence,
    Outlet,
    TextSegment,
    ValidationClaimRef,
    ValidationRun,
    Verdict,
)
from dada.modules.validator import crossref as xref
from dada.modules.validator.attribution import ActorRef, attribute_actor, strip_attribution
from dada.modules.validator.safe_fetch import AccessOutcome, get_fetcher
from dada.modules.validator.summary import summarize
from dada.modules.validator.transcript import (
    TimedSegment,
    format_timestamp,
    group_cues,
    parse_transcript,
    speakers_in,
)
from dada.modules.validator.url_extractor import ExtractedArticle, article_from_text, extract_article
from dada.modules.validator.youtube import (
    TranscriptUnavailable,
    get_transcript_adapter,
    parse_video_id,
    watch_url,
)
from dada.pipeline.service import DISCLAIMER, ClaimReport, SourceOut, VerdictOut, verify_text

log = logging.getLogger(__name__)

REMOTE_PROVIDERS = {"openai_compatible", "anthropic"}
MAX_CLAIM_CHARS = 300  # com el resum: una afirmació és una cita acotada, mai un paràgraf (drets d'autor)
MAX_KEPT_CLAIMS = 100
RETENTION_NOTE = (
    "El text de la notícia o de la transcripció no es desa: només les afirmacions verificables, els veredictes, les metadades "
    "públiques i el resum extractiu, que s'esborren automàticament passat el termini de retenció."
)


class ValidatorError(ValueError):
    """Entrada no vàlida (el missatge és per a la persona)."""


# --- Esquemes de sortida -------------------------------------------------------------------------


class SpeakerOut(BaseModel):
    slug: str
    name: str
    how: str  # indicat | atribuida


class SpeakerSummaryOut(BaseModel):
    """Un parlant de la transcripció i a qui s'ha assignat."""

    label: str
    actor_slug: str | None
    actor_name: str | None
    how: str | None  # assignat | etiqueta | None (sense assignar)
    claims: int


class CrossrefOut(BaseModel):
    label: str
    statement_id: int
    statement_text: str
    said_at: datetime
    source_url: str | None
    kind: str
    vote: str | None
    actor_slug: str | None
    actor_name: str | None
    topic_overlap: float
    confidence: float
    engine: str
    needs_review: bool = True


class ClaimOut(BaseModel):
    claim_id: int
    text: str
    kind: str
    classification_confidence: float
    engine: str
    ai_assisted: bool
    slots: dict
    indicator_id: str | None
    start_s: float | None
    timestamp: str
    watch_url: str | None
    speaker: SpeakerOut | None
    speaker_label: str | None = None
    # Matís de context de la IA local (assistit per IA; només rebaixa «Verdader» → «Falta context»)
    context_ai: dict | None = None
    verdict: VerdictOut | None
    crossref: list[CrossrefOut]


class SummarySentenceOut(BaseModel):
    text: str
    start_s: float | None
    timestamp: str
    watch_url: str | None
    score: float


class SummaryOut(BaseModel):
    method: str = "textrank"
    label: str = "Resum extractiu per regles (TextRank): frases literals del text, sense IA generativa"
    sentences: list[SummarySentenceOut]


class TranscriptLine(BaseModel):
    start_s: float | None
    timestamp: str
    text: str
    watch_url: str | None
    speaker: str | None = None


class ValidationReportOut(BaseModel):
    run_id: int | None
    source_type: str
    origin: str
    access: str
    access_note: str
    limited: bool
    title: str
    author: str | None
    outlet_slug: str | None
    outlet_name: str | None
    source_url: str | None
    video_id: str | None
    published_at: datetime | None
    language: str | None
    provider: str
    provider_note: str | None = None
    ai_assisted: bool
    summary: SummaryOut
    counts: dict
    claims: list[ClaimOut]
    speakers: list[SpeakerSummaryOut] = []  # parlants de la transcripció (buit si no n'hi ha)
    transcript: list[TranscriptLine] | None = None  # només a la resposta de creació (no es desa)
    access_key: str | None = None  # només en desplegament remot: clau (`?k=`) per tornar a obrir l'informe (ADR 0011)
    labels: list[str]
    disclaimer: str = DISCLAIMER
    retention_note: str = RETENTION_NOTE


# --- Seguiment i neteja del que crea el pipeline --------------------------------------------------


class _Tracker:
    """Recull els ids de `TextSegment`, `Claim` i `AIDecisionLog` que es creen en aquesta sessió (esdeveniment `after_flush`)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self.segments: set[int] = set()
        self.claims: set[int] = set()
        self.logs: set[int] = set()
        self._fn = self._on_flush
        event.listen(session, "after_flush", self._fn)

    def _on_flush(self, session: Session, _ctx) -> None:
        for obj in list(session.new):
            if isinstance(obj, TextSegment) and obj.id is not None:
                self.segments.add(obj.id)
            elif isinstance(obj, Claim) and obj.id is not None:
                self.claims.add(obj.id)
            elif isinstance(obj, AIDecisionLog) and obj.id is not None:
                self.logs.add(obj.id)

    def close(self) -> None:
        event.remove(self._session, "after_flush", self._fn)


def _redact_logs(session: Session, ids: set[int]) -> None:
    """Substitueix l'entrada del registre d'IA per longitud + hash: el text de tercers (ni el tros sencer ni les frases
    verificables) no ha de sobreviure 365 dies al registre quan l'informe s'esborra als 30. `classify_claims` porta el cos
    (la seva sortida es resumeix en recomptes); `extract_slots`/`stance` només conserven la sortida estructurada (camps, relació)."""
    if not ids:
        return
    for row in session.exec(select(AIDecisionLog).where(col(AIDecisionLog.id).in_(ids))).all():
        if row.input_text.startswith("[redactat"):
            continue
        digest = hashlib.sha256(row.input_text.encode("utf-8")).hexdigest()[:16]
        if row.task == "classify_claims" and not row.output.get("redacted"):
            result = row.output.get("result") or []
            row.output = {
                "redacted": True, "reason": "text de tercers no desat (drets d'autor)", "sentences": len(result),
                "check_worthy": sum(1 for r in result if isinstance(r, dict) and r.get("check_worthy")),
                "engines": row.output.get("engines", []),
            }
        row.input_text = f"[redactat: text de tercers no desat · {len(row.input_text)} caràcters · sha256:{digest}]"
        session.add(row)


redact_logs = _redact_logs  # nom públic per al verificador en remot (ADR 0011)


def _scrub(session: Session, tracker: _Tracker, keep: set[int], *, drop_all: bool = False) -> None:
    """Buida el cos que el pipeline ha deixat a la BD. `keep` = afirmacions verificables que es conserven."""
    if tracker.segments:
        session.exec(update(TextSegment).where(col(TextSegment.id).in_(tracker.segments)).values(text=""))
    drop = set(tracker.claims) if drop_all else tracker.claims - keep
    if drop:
        session.exec(delete(ValidationClaimRef).where(col(ValidationClaimRef.claim_id).in_(drop)))
        session.exec(delete(Verdict).where(col(Verdict.claim_id).in_(drop)))
        session.exec(delete(Evidence).where(col(Evidence.claim_id).in_(drop)))
        session.exec(delete(Claim).where(col(Claim.id).in_(drop)))
        tracker.claims -= drop
    _redact_logs(session, tracker.logs)
    session.commit()


# --- Peces auxiliars ------------------------------------------------------------------------------


@dataclass
class _Unit:
    text: str
    start_s: float | None = None
    segment: TimedSegment | None = None  # per datar cada afirmació dins el tros de vídeo

    @property
    def speaker_label(self) -> str | None:
        return self.segment.speaker if self.segment else None


@dataclass
class _Kept:
    report: ClaimReport
    start_s: float | None
    actor: Actor | None = None
    how: str | None = None
    crossref: list[xref.CrossrefCandidate] = field(default_factory=list)
    speaker_label: str | None = None


def _bare_host(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def find_outlet(session: Session, url: str | None) -> Outlet | None:
    host = _bare_host(url or "")
    if not host:
        return None
    for outlet in session.exec(select(Outlet).where(col(Outlet.active).is_(True))).all():
        base = _bare_host(outlet.homepage or "")
        if base and (host == base or host.endswith("." + base)):
            return outlet
    return None


def _is_remote(name: str, settings: Settings) -> bool:
    """`openai_compatible` i `anthropic` són serveis de tercers; `ollama` només és local si `LLM_BASE_URL` apunta a loopback."""
    if name in REMOTE_PROVIDERS:
        return True
    if name == "ollama" and settings.llm_base_url:
        host = (urlsplit(settings.llm_base_url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"}
    return False


def _choose_provider(settings: Settings) -> tuple[AIProvider, str | None]:
    sel = select_provider(settings)
    if _is_remote(sel.provider.name, settings) and not settings.validator_allow_remote_llm:
        return RulesProvider(), (
            f"AI_PROVIDER={sel.provider.name} apunta a un servei remot: el text de tercers no hi surt de la màquina. "
            "S'ha usat el motor de regles (activa VALIDATOR_ALLOW_REMOTE_LLM=true sota la teva responsabilitat per canviar-ho)."
        )
    return sel.provider, sel.warning


def _context(units: list[_Unit], idx: int, before: int = 450, after: int = 300, own: int = 700) -> str:
    """Tros de conversa al voltant d'una afirmació: el final del tros anterior, el seu i el principi del següent."""
    def txt(u: _Unit) -> str:
        return f"{u.speaker_label}: {u.text}" if u.speaker_label else u.text
    prev = txt(units[idx - 1])[-before:] if idx > 0 else ""
    nxt = txt(units[idx + 1])[:after] if idx + 1 < len(units) else ""
    return "\n".join(t for t in (prev, txt(units[idx])[:own], nxt) if t.strip())


def suggest_actor(label: str, actors: list[Actor]) -> Actor | None:
    """Actor de l'Hemeroteca que correspon a l'etiqueta d'un parlant («Pedro Sánchez», «SÁNCHEZ»), si n'hi ha un de sol."""
    lab = normalize(label)
    if not lab or lab.startswith(("speaker", "parlant", "spk", "orador", "locutor", "intervinent")):
        return None
    exact = [a for a in actors if normalize(a.name) == lab]
    if exact:
        return exact[0]
    words = lab.split()
    matches = [a for a in actors if all(w in normalize(a.name).split() for w in words)]
    return matches[0] if len(matches) == 1 else None


def resolve_speakers(
    session: Session, labels: list[str], mapping: dict[str, str | None] | None
) -> dict[str, tuple[Actor | None, str | None]]:
    """Etiqueta → (actor, com). La persona mana (`assignat`, o res si l'ha deixat buit); si no l'ha triat, el nom de l'etiqueta (`etiqueta`)."""
    mapping = mapping or {}
    actors = list(session.exec(select(Actor)).all())
    out: dict[str, tuple[Actor | None, str | None]] = {}
    for label in labels:
        if label in mapping:
            slug = mapping[label]
            out[label] = (_resolve_speaker(session, slug), "assignat") if slug else (None, None)
        else:
            actor = suggest_actor(label, actors)
            out[label] = (actor, "etiqueta" if actor else None)
    return out


def _resolve_speaker(session: Session, slug: str | None) -> Actor | None:
    if not slug:
        return None
    actor = session.exec(select(Actor).where(Actor.slug == slug)).first()
    if actor is None:
        raise ValidatorError(f"L'orador «{slug}» no existeix a l'Hemeroteca.")
    return actor


@dataclass
class _Source:
    source_type: SegmentSource
    origin: str
    source_ref: str | None
    title: str = ""
    author: str | None = None
    outlet: Outlet | None = None
    site_name: str | None = None
    published_at: datetime | None = None
    video_id: str | None = None
    access: AccessOutcome = AccessOutcome.OK
    access_note: str = ""
    limited: bool = False


def _empty_report(src: _Source, settings: Settings, note: str | None = None) -> ValidationReportOut:
    """Informe sense anàlisi (accés bloquejat, URL no permesa…): no es desa res."""
    return ValidationReportOut(
        run_id=None, source_type=str(src.source_type), origin=src.origin, access=str(src.access), access_note=src.access_note,
        limited=src.limited, title=src.title, author=src.author, outlet_slug=src.outlet.slug if src.outlet else None,
        outlet_name=(src.outlet.name if src.outlet else src.site_name), source_url=src.source_ref, video_id=src.video_id,
        published_at=src.published_at, language=None, provider="rules", provider_note=note, ai_assisted=False,
        summary=SummaryOut(sentences=[]), counts={}, claims=[], transcript=None,
        labels=["Cap anàlisi: no s'ha pogut obtenir el text. No s'ha desat res."],
    )


def _run_pipeline(
    session: Session, units: list[_Unit], src: _Source, *, speaker_slug: str | None, settings: Settings,
    summary_items: list[tuple[str, float | None]], transcript: list[TranscriptLine] | None,
    speaker_map: dict[str, str | None] | None = None,
) -> ValidationReportOut:
    if not [u for u in units if u.text.strip()]:
        raise ValidatorError("No hi ha text per analitzar.")
    explicit = _resolve_speaker(session, speaker_slug)
    labels = list(dict.fromkeys(u.speaker_label for u in units if u.speaker_label))
    by_label = resolve_speakers(session, labels, speaker_map)
    provider, provider_note = _choose_provider(settings)
    audited = AuditedProvider(provider, session)
    gateway = OfficialGateway(settings)
    refs = [ActorRef(a.id, a.slug, a.name) for a in xref.all_actors(session)]
    by_id = {a.id: a for a in xref.all_actors(session)}

    tracker = _Tracker(session)
    kept: dict[int, _Kept] = {}
    counts: dict[str, int] = {"opinion": 0, "factual": 0, "unknown": 0}
    llm_used = False  # un LLM ha classificat frases (també les descartades): l'informe ho ha de dir
    language: str | None = None
    contexts: dict[int, dict] = {}  # afirmació → context per a la IA local (només en memòria i a la feina, ≤ 24 h)
    try:
        for idx, unit in enumerate(units):
            if not unit.text.strip():
                continue
            rep = verify_text(
                session, unit.text, provider=provider, gateway=gateway, source_type=src.source_type, source_ref=src.source_ref
            )
            language = language or rep.language
            for cr in rep.claims:
                llm_used = llm_used or cr.engine == "llm"
                counts[cr.kind] = counts.get(cr.kind, 0) + 1
                if cr.verdict:
                    counts[cr.verdict.label] = counts.get(cr.verdict.label, 0) + 1
                if not cr.check_worthy:
                    continue
                if len(cr.text) > MAX_CLAIM_CHARS or len(kept) >= MAX_KEPT_CLAIMS:
                    counts["discarded"] = counts.get("discarded", 0) + 1  # frase massa llarga (puntuació absent) o massa afirmacions: cap cita extensa
                    continue
                if unit.speaker_label:  # transcripció amb parlants: qui parla ho diu la transcripció (i la persona l'assigna)
                    actor, how = by_label[unit.speaker_label]
                else:
                    actor, how = explicit, ("indicat" if explicit else None)
                    if actor is None:
                        ref = attribute_actor(cr.text, refs)
                        actor, how = (by_id[ref.id], "atribuida") if ref else (None, None)
                cands = xref.crossref_claim(session, audited, actor, strip_attribution(cr.text, actor.name)) if actor else []
                at = unit.segment.start_at(cr.text) if unit.segment else unit.start_s
                kept[cr.claim_id] = _Kept(cr, at, actor, how, cands, unit.speaker_label)
                contexts[cr.claim_id] = {"claim_id": cr.claim_id, "claim": cr.text, "context": _context(units, idx),
                                         "engine_label": cr.verdict.label if cr.verdict else None}
            _scrub(session, tracker, set(kept))  # el cos d'aquest tros ja no és a la BD
        counts["claims_total"] = sum(counts.get(k, 0) for k in ("opinion", "factual", "unknown"))
        counts["check_worthy"] = len(kept)

        # «assistit per IA» a l'informe: un LLM ha intervingut en alguna classificació, extracció o candidata de l'Hemeroteca
        # (a cada afirmació, `ai_assisted` només descriu la classificació/veredicte; la candidata porta el seu propi `engine`)
        ai_assisted = llm_used or any(
            k.report.engine == "llm" or (k.report.verdict and k.report.verdict.ai_assisted) or any(c.engine == "llm" for c in k.crossref)
            for k in kept.values()
        )
        segs = {u.start_s: u.segment for u in units if u.segment is not None}
        summary = [
            {"text": s.text, "start_s": segs[s.start_s].start_at(s.text) if s.start_s in segs else s.start_s, "score": s.score}
            for s in summarize(summary_items, n=3)
        ]
        run = ValidationRun(
            source_type=str(src.source_type), origin=src.origin, source_url=src.source_ref if src.video_id is None else None,
            video_id=src.video_id, title=src.title[:300], author=src.author, outlet_slug=src.outlet.slug if src.outlet else None,
            outlet_name=(src.outlet.name if src.outlet else src.site_name), published_at=src.published_at, language=language,
            access=str(src.access), access_note=src.access_note, limited=src.limited,
            speaker_slug=explicit.slug if explicit else None, provider=provider.name, ai_assisted=ai_assisted,
            summary=summary, counts=counts,
        )
        session.add(run)
        session.flush()
        for cid, k in kept.items():
            session.add(
                ValidationClaimRef(
                    run_id=run.id, claim_id=cid, start_s=k.start_s, speaker_slug=k.actor.slug if k.actor else None,
                    speaker_how=k.how, speaker_label=k.speaker_label, engine=k.report.engine,
                    ai_assisted=k.report.engine == "llm" or bool(k.report.verdict and k.report.verdict.ai_assisted),
                    classification_confidence=k.report.classification_confidence,
                    crossref=[
                        {"statement_id": c.statement_id, "topic_overlap": c.topic_overlap, "confidence": c.confidence, "engine": c.engine}
                        for c in k.crossref
                    ],
                )
            )
        session.commit()
        run_id = run.id
        if local_jobs.enabled(settings) and kept:
            local_jobs.enqueue_claim_context(session, run_id, [contexts[cid] for cid in kept if cid in contexts])
    except BaseException:
        session.rollback()
        _scrub(session, tracker, set(), drop_all=True)
        raise
    finally:
        tracker.close()
    return build_report(session, run_id, transcript=transcript, provider_note=provider_note)


def _lines(segments: list[TimedSegment], video_id: str | None) -> list[TranscriptLine]:
    """Una línia per cue original (no per tros agrupat): cada marca de temps és clicable i duu al segon exacte."""
    return [
        TranscriptLine(
            start_s=start, timestamp=format_timestamp(start), text=text,
            watch_url=watch_url(video_id, start) if video_id else None, speaker=seg.speaker,
        )
        for seg in segments
        for start, text in seg.cue_lines()
    ]


# --- Entrades públiques ---------------------------------------------------------------------------


def _article_report(
    session: Session, art: ExtractedArticle, src: _Source, speaker_slug: str | None, settings: Settings
) -> ValidationReportOut:
    src.title, src.author, src.published_at, src.site_name = art.title, art.author, art.published_at, art.site_name
    src.outlet = find_outlet(session, art.url)
    src.limited = src.limited or art.limited
    text = art.analysis_text
    units = [_Unit(text)]
    items = [] if art.limited else [(p, None) for p in art.paragraphs]  # un mur de pagament no es resumeix
    return _run_pipeline(session, units, src, speaker_slug=speaker_slug, settings=settings, summary_items=items, transcript=None)


def validate_article_url(
    session: Session, url: str, *, speaker_slug: str | None = None, fetcher=None, settings: Settings | None = None
) -> ValidationReportOut:
    settings = settings or get_settings()
    fetcher = fetcher or get_fetcher(settings)
    fetched = fetcher.fetch(url)
    extraction = extract_article(fetched)
    src = _Source(SegmentSource.ARTICLE_URL, "fetched", fetched.url or url, access=extraction.outcome, access_note=extraction.message)
    if extraction.article is None:
        src.outlet = find_outlet(session, url)
        return _empty_report(src, settings)
    return _article_report(session, extraction.article, src, speaker_slug, settings)


def validate_article_text(
    session: Session, title: str, text: str, *, url: str | None = None, speaker_slug: str | None = None,
    settings: Settings | None = None,
) -> ValidationReportOut:
    """Mode manual: titular i text facilitats per la persona (mitjà bloquejat, de pagament…). Cap petició de xarxa."""
    settings = settings or get_settings()
    if len(text or "") > settings.validator_max_input_chars:
        raise ValidatorError("El text és massa llarg.")
    if url:  # la URL es desa i es mostra com a enllaç: només http(s) amb domini i sense credencials (mai `javascript:`/`data:`)
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            raise ValidatorError("L'adreça original ha de ser una URL http(s) sense usuari ni contrasenya.")
    art = article_from_text(title, text, url)
    if not art.paragraphs:
        raise ValidatorError("Cal enganxar el text de la notícia.")
    src = _Source(SegmentSource.PASTED_TEXT, "pasted", url)
    return _article_report(session, art, src, speaker_slug, settings)


def validate_transcript(
    session: Session, raw: str, *, video_url: str | None = None, title: str = "", channel: str | None = None,
    speaker_slug: str | None = None, origin: str = "pasted", settings: Settings | None = None,
    speakers: dict[str, str | None] | None = None,
) -> ValidationReportOut:
    """Transcripció enganxada o pujada (.vtt/.srt/text amb marques de temps, JSON de WhisperX). `video_url` només serveix per als
    enllaços de temps. `speakers`: etiqueta del parlant → slug de l'actor (o None per deixar-lo sense assignar)."""
    settings = settings or get_settings()
    if len(raw or "") > settings.validator_max_input_chars:
        raise ValidatorError("La transcripció és massa llarga.")
    cues, _fmt = parse_transcript(raw or "")
    if not cues:
        raise ValidatorError("No s'ha pogut llegir cap text de la transcripció.")
    video_id = parse_video_id(video_url) if video_url else None
    if video_url and video_id is None:
        raise ValidatorError("L'enllaç del vídeo no és d'un domini de YouTube reconegut.")
    return _transcript_report(session, group_cues(cues), video_id, title, channel, origin, speaker_slug, settings, speakers)


def detect_speakers(session: Session, raw: str, settings: Settings | None = None) -> dict:
    """Previsualització (no desa res): format detectat, parlants i l'actor suggerit per a cadascun."""
    settings = settings or get_settings()
    if len(raw or "") > settings.validator_max_input_chars:
        raise ValidatorError("La transcripció és massa llarga.")
    cues, fmt = parse_transcript(raw or "")
    actors = list(session.exec(select(Actor)).all())
    out = []
    for label, n in speakers_in(cues):
        actor = suggest_actor(label, actors)
        out.append({"label": label, "cues": n, "suggested_actor_slug": actor.slug if actor else None,
                    "suggested_actor_name": actor.name if actor else None})
    return {"format": fmt, "cues": len(cues), "speakers": out}


def validate_video_url(
    session: Session, url: str, *, speaker_slug: str | None = None, adapter=None, settings: Settings | None = None
) -> ValidationReportOut:
    """URL de YouTube: en demo, transcripció mock; en live (backend `none`), explica com aportar la transcripció (no es baixa res)."""
    settings = settings or get_settings()
    video_id = parse_video_id(url)
    if video_id is None:
        raise ValidatorError("L'enllaç no és d'un vídeo de YouTube reconegut.")
    adapter = adapter or get_transcript_adapter(settings)
    try:
        tr = adapter.fetch(video_id)
    except TranscriptUnavailable as exc:
        src = _Source(SegmentSource.VIDEO_TRANSCRIPT, "mock", url, video_id=video_id, access=AccessOutcome.NO_TRANSCRIPT, access_note=str(exc))
        return _empty_report(src, settings)
    return _transcript_report(session, group_cues(tr.cues), video_id, tr.title, tr.channel, tr.origin, speaker_slug, settings)


def _transcript_report(
    session: Session, segments: list[TimedSegment], video_id: str | None, title: str, channel: str | None, origin: str,
    speaker_slug: str | None, settings: Settings, speaker_map: dict[str, str | None] | None = None,
) -> ValidationReportOut:
    src = _Source(
        SegmentSource.VIDEO_TRANSCRIPT, origin, watch_url(video_id) if video_id else None, title=title, author=channel,
        site_name="YouTube" if video_id else None, video_id=video_id,
    )
    units = [_Unit(s.text, s.start_s, s) for s in segments]
    items = [(s.text, s.start_s) for s in segments]
    return _run_pipeline(
        session, units, src, speaker_slug=speaker_slug, settings=settings, summary_items=items,
        transcript=_lines(segments, video_id), speaker_map=speaker_map,
    )


# --- Reconstrucció de l'informe des de la BD ---------------------------------------------------------


def _verdict_out(v: Verdict, ai: bool) -> VerdictOut:
    d = v.details or {}
    return VerdictOut(
        label=v.label, rationale=v.rationale, confidence=v.confidence, needs_review=v.needs_review,
        claimed_value=d.get("claimed_value"), official_value=d.get("official_value"), official_period=d.get("official_period"),
        unit=d.get("unit"), difference=d.get("difference"), difference_kind=d.get("difference_kind"), rule=d.get("rule", ""),
        checks=d.get("checks", []), sources=[SourceOut(**s) for s in d.get("sources", [])], ai_assisted=ai,
    )


def build_report(
    session: Session, run_id: int, *, transcript: list[TranscriptLine] | None = None, provider_note: str | None = None
) -> ValidationReportOut:
    run = session.get(ValidationRun, run_id)
    if run is None:
        raise ValidatorError("Informe no trobat (potser s'ha purgat per retenció).")
    refs = session.exec(
        select(ValidationClaimRef).where(ValidationClaimRef.run_id == run_id)
        .order_by(col(ValidationClaimRef.start_s), col(ValidationClaimRef.claim_id))
    ).all()
    claims: list[ClaimOut] = []
    for ref in refs:
        claim = session.get(Claim, ref.claim_id)
        if claim is None:
            continue
        verdict = session.exec(select(Verdict).where(Verdict.claim_id == claim.id)).first()
        actor = session.exec(select(Actor).where(Actor.slug == ref.speaker_slug)).first() if ref.speaker_slug else None
        claims.append(
            ClaimOut(
                claim_id=claim.id, text=claim.text, kind=claim.kind, classification_confidence=ref.classification_confidence,
                engine=ref.engine, ai_assisted=ref.ai_assisted, slots=claim.slots or {},
                indicator_id=((verdict.details or {}).get("indicator") if verdict else None), start_s=ref.start_s,
                timestamp=format_timestamp(ref.start_s), watch_url=watch_url(run.video_id, ref.start_s) if run.video_id else None,
                speaker=SpeakerOut(slug=actor.slug, name=actor.name, how=ref.speaker_how or "atribuida") if actor else None,
                speaker_label=ref.speaker_label, context_ai=ref.context_ai,
                verdict=_verdict_out(verdict, ref.ai_assisted) if verdict else None,
                crossref=[d for c in (ref.crossref or []) if (d := xref.describe_candidate(session, c))],
            )
        )
    sentences = [
        SummarySentenceOut(
            text=s["text"], start_s=s.get("start_s"), timestamp=format_timestamp(s.get("start_s")),
            watch_url=watch_url(run.video_id, s.get("start_s")) if run.video_id and s.get("start_s") is not None else None,
            score=s.get("score", 0.0),
        )
        for s in (run.summary or [])
    ]
    labels = ["Anàlisi per regles deterministes; veredictes d'un motor de regles contra fonts oficials"]
    if run.ai_assisted:
        labels.insert(0, "Assistit per IA: hi ha intervingut un model en alguna classificació o extracció (revisió humana necessària)")
    labels += ["Resum extractiu TextRank (sense IA generativa)", "Text de tercers no desat"]
    if any(c.crossref for c in claims):
        labels.append("Possibles contradiccions: candidates heurístiques, pendents de revisió humana")
    speakers: dict[str, SpeakerSummaryOut] = {}
    for c in claims:
        if not c.speaker_label:
            continue
        row = speakers.setdefault(c.speaker_label, SpeakerSummaryOut(
            label=c.speaker_label, actor_slug=c.speaker.slug if c.speaker else None,
            actor_name=c.speaker.name if c.speaker else None, how=c.speaker.how if c.speaker else None, claims=0,
        ))
        row.claims += 1
    return ValidationReportOut(
        run_id=run.id, source_type=run.source_type, origin=run.origin, access=run.access, access_note=run.access_note,
        limited=run.limited, title=run.title, author=run.author, outlet_slug=run.outlet_slug, outlet_name=run.outlet_name,
        source_url=run.source_url, video_id=run.video_id, published_at=run.published_at, language=run.language,
        provider=run.provider, provider_note=provider_note, ai_assisted=run.ai_assisted, summary=SummaryOut(sentences=sentences),
        counts=run.counts or {}, claims=claims, speakers=list(speakers.values()), transcript=transcript, labels=labels,
    )
