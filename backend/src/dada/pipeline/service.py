"""Orquestració del pipeline: text -> TextSegment -> afirmacions -> camps -> font oficial -> veredicte."""

import logging
from datetime import datetime

from pydantic import BaseModel
from sqlmodel import Session

from dada.ai.audit import AuditedProvider
from dada.ai.base import AIProvider
from dada.ai.factory import get_provider
from dada.ai.schemas import ClaimClassification, Slots
from dada.connectors.official.base import ConnectorError, IndicatorDef, SeriesResult
from dada.connectors.official.registry import OfficialGateway, load_indicators
from dada.core.analysis_config import VerdictRules, verdict_rules
from dada.core.config import get_settings
from dada.domain.enums import SegmentSource
from dada.domain.models import Claim, Evidence, Verdict
from dada.pipeline.checkworthiness import find_claims
from dada.pipeline.matcher import match_indicator
from dada.pipeline.segmenter import create_segments
from dada.pipeline.slot_extractor import extract_norm_refs, extract_slots
from dada.pipeline.verdict_engine import (
    VerdictResult,
    judge_norm,
    judge_series,
    judge_unverifiable,
)

log = logging.getLogger(__name__)

DISCLAIMER = (
    "Els veredictes els calcula un motor de regles contra fonts oficials; la IA només classifica frases i extreu camps. "
    "Qualsevol resultat amb poca confiança o assistit per IA requereix revisió humana."
)


class SourceOut(BaseModel):
    source: str
    source_name: str
    series_id: str
    human_url: str
    api_url: str
    queried_at: datetime
    simulated: bool
    from_cache: bool = False
    stale: bool = False


class VerdictOut(BaseModel):
    label: str
    rationale: str
    confidence: float
    needs_review: bool
    claimed_value: float | None
    official_value: float | None
    official_period: str | None
    unit: str | None
    difference: float | None
    difference_kind: str | None
    rule: str
    checks: list[dict]
    sources: list[SourceOut]
    ai_assisted: bool


class ClaimReport(BaseModel):
    claim_id: int
    segment_id: int
    text: str
    kind: str  # factual | opinion | unknown
    check_worthy: bool
    classification_confidence: float
    reasons: list[str]
    engine: str
    slots: dict | None
    indicator_id: str | None
    verdict: VerdictOut | None


class VerificationReport(BaseModel):
    mode: str
    provider: str
    language: str | None
    segments: int
    claims: list[ClaimReport]
    counts: dict[str, int]
    disclaimer: str = DISCLAIMER


_SOURCE_NAMES = {"ine": "INE", "idescat": "Idescat", "eurostat": "Eurostat", "bde": "Banc d'Espanya", "boe": "BOE", "dogc": "DOGC"}


def _series_source(series: SeriesResult) -> SourceOut:
    return SourceOut(
        source=series.source, source_name=_SOURCE_NAMES.get(series.source, series.source), series_id=series.series_id,
        human_url=series.human_url, api_url=series.api_url, queried_at=series.queried_at, simulated=series.simulated,
        from_cache=series.from_cache, stale=series.stale,
    )


def _verdict_out(res: VerdictResult, sources: list[SourceOut], engines: set[str]) -> VerdictOut:
    return VerdictOut(
        label=res.label.value, rationale=res.rationale, confidence=res.confidence, needs_review=res.needs_review,
        claimed_value=res.claimed_value, official_value=res.official_value, official_period=res.official_period,
        unit=res.unit, difference=res.difference, difference_kind=res.difference_kind, rule=res.rule,
        checks=[c.model_dump() for c in res.checks], sources=sources, ai_assisted="llm" in engines,
    )


def _persist(
    session: Session, claim: Claim, res: VerdictResult, sources: list[SourceOut], extra: dict, evidence_rows: list[Evidence]
) -> Verdict:
    for ev in evidence_rows:
        ev.claim_id = claim.id
        session.add(ev)
    session.flush()
    v = Verdict(
        claim_id=claim.id, label=res.label.value, confidence=res.confidence, rationale=res.rationale,
        evidence_id=evidence_rows[0].id if evidence_rows else None, needs_review=res.needs_review,
        details={
            "claimed_value": res.claimed_value, "official_value": res.official_value, "official_period": res.official_period,
            "unit": res.unit, "difference": res.difference, "difference_kind": res.difference_kind, "rule": res.rule,
            "checks": [c.model_dump() for c in res.checks], "sources": [s.model_dump(mode="json") for s in sources], **extra,
        },
    )
    session.add(v)
    return v


def verify_claim(
    session: Session,
    claim: Claim,
    cls: ClaimClassification,
    provider: AIProvider,
    gateway: OfficialGateway,
    catalog: list[IndicatorDef],
    rules: VerdictRules,
) -> tuple[Slots | None, str | None, VerdictOut | None]:
    """Verifica una afirmació check-worthy. Retorna (camps, id d'indicador, veredicte)."""
    refs = extract_norm_refs(claim.text)
    if refs:  # afirmació sobre normativa: BOE / DOGC
        ref = refs[0]
        try:
            result = gateway.lookup_norm(ref.rank, ref.number)
            res = judge_norm(ref, claim.text, result, rules, engine=cls.engine)
            # Fonts citades: la norma que ha determinat el veredicte (per data); si és ambigu, totes les candidates
            used = [r for r in result.records if r.date == res.official_period] or result.records[:3]
            evs = [
                Evidence(claim_id=0, source=r.source, series_id=r.identifier, value=None, unit=None, period=r.date,
                         url=r.url, simulated=result.simulated)
                for r in used
            ]
            srcs = [
                SourceOut(source=r.source, source_name=_SOURCE_NAMES[r.source], series_id=r.identifier, human_url=r.url,
                          api_url=result.api_urls[0] if result.api_urls else "", queried_at=result.queried_at,
                          simulated=result.simulated, from_cache=result.from_cache, stale=result.stale)
                for r in used
            ]
            extra = {"norm": {"rank": ref.rank, "number": ref.number, "claimed_date": str(ref.claimed_date) if ref.claimed_date else None,
                              "claimed_status": ref.claimed_status}, "candidates": [r.model_dump() for r in result.records]}
        except ConnectorError as exc:
            res, evs, srcs, extra = judge_unverifiable(f"No s'ha pogut consultar la font oficial de normativa: {exc}", rules), [], [], {}
        _persist(session, claim, res, srcs, extra, evs)
        claim.slots = {"norm": f"{ref.rank} {ref.number}"}
        return None, None, _verdict_out(res, srcs, {cls.engine})

    slots = extract_slots(provider, claim.text)
    claim.slots = slots.model_dump()
    engines = {cls.engine, slots.engine}
    match = match_indicator(slots, catalog)
    if match.indicator is None:
        res = judge_unverifiable(match.reason, rules, engine="llm" if "llm" in engines else "rules")
        _persist(session, claim, res, [], {"match": match.reason}, [])
        return slots, None, _verdict_out(res, [], engines)
    ind = match.indicator
    try:
        series = gateway.fetch_series(ind, last_n=12)
    except ConnectorError as exc:
        res = judge_unverifiable(f"No s'ha pogut consultar la font oficial ({_SOURCE_NAMES.get(ind.source, ind.source)}): {exc}", rules,
                                 engine="llm" if "llm" in engines else "rules")
        _persist(session, claim, res, [], {"match": match.reason, "indicator": ind.id}, [])
        return slots, ind.id, _verdict_out(res, [], engines)
    slots_for_judge = slots.model_copy(update={"engine": "llm" if "llm" in engines else "rules"})
    res = judge_series(slots_for_judge, series, ind, rules, assumed_territory=match.assumed_territory)
    ev = Evidence(
        claim_id=0, source=series.source, series_id=series.series_id, value=res.official_value, unit=ind.unit,
        period=res.official_period, url=series.human_url, simulated=series.simulated,
    )
    src = _series_source(series)
    extra = {
        "match": match.reason, "indicator": ind.id, "indicator_name": ind.name, "assumed_territory": match.assumed_territory,
        "series_points": [p.model_dump() for p in series.points], "frequency": series.frequency,
    }
    _persist(session, claim, res, [src], extra, [ev])
    return slots, ind.id, _verdict_out(res, [src], engines)


def verify_text(
    session: Session,
    text: str,
    *,
    provider: AIProvider | None = None,
    gateway: OfficialGateway | None = None,
    source_type: SegmentSource = SegmentSource.PASTED_TEXT,
    source_ref: str | None = None,
) -> VerificationReport:
    settings = get_settings()
    provider = provider or get_provider(settings)
    audited = AuditedProvider(provider, session)
    gateway = gateway or OfficialGateway(settings)
    catalog = load_indicators(settings)
    rules = verdict_rules()

    segments = create_segments(session, text, source_type, source_ref)
    reports: list[ClaimReport] = []
    for seg in segments:
        for cls in find_claims(audited, seg.text):
            claim = Claim(segment_id=seg.id, text=cls.text, check_worthy=cls.check_worthy, kind=cls.kind)
            session.add(claim)
            session.flush()
            slots, ind_id, verdict = (None, None, None)
            if cls.check_worthy:
                slots, ind_id, verdict = verify_claim(session, claim, cls, audited, gateway, catalog, rules)
                session.add(claim)
            reports.append(
                ClaimReport(
                    claim_id=claim.id, segment_id=seg.id, text=cls.text, kind=cls.kind, check_worthy=cls.check_worthy,
                    classification_confidence=cls.confidence, reasons=cls.reasons, engine=cls.engine,
                    slots=claim.slots or (slots.model_dump() if slots else None), indicator_id=ind_id, verdict=verdict,
                )
            )
    session.commit()
    counts: dict[str, int] = {"opinion": 0, "factual": 0, "unknown": 0}
    for r in reports:
        counts[r.kind] = counts.get(r.kind, 0) + 1
        if r.verdict:
            counts[r.verdict.label] = counts.get(r.verdict.label, 0) + 1
    return VerificationReport(
        mode=settings.dada_mode, provider=provider.name, language=segments[0].language if segments else None,
        segments=len(segments), claims=reports, counts=counts,
    )
