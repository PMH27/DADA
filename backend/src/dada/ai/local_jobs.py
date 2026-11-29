"""Cua de feines per al model d'IA LOCAL de l'ordinador de la persona (ADR 0017), servida pel mateix treballador que transcriu.

El servidor (Railway) no executa cap model: encua la feina amb el prompt versionat i l'esquema, l'ordinador la fa amb Ollama i
retorna JSON. El servidor valida (esquema, cites literals) i aplica les regles. Si l'ordinador no hi és, tot funciona igual amb les
regles: la IA local només afegeix matisos i senyals.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlmodel import Session, col, select

from dada.ai import context as ctx
from dada.ai import framing_local as fr
from dada.core.config import Settings, get_settings
from dada.domain.models import (
    AIDecisionLog,
    AIJob,
    OutletFramingScore,
    ValidationClaimRef,
    ValidationRun,
    Verdict,
)
from dada.modules.validator.transcription import touch_worker

log = logging.getLogger(__name__)
PROVIDER = "ollama-local"
MAX_ATTEMPTS = 3


class LocalJobError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def enabled(settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    return s.local_ai != "off" and s.worker_token is not None


def _add(session: Session, kind: str, ref: str, payload: dict) -> AIJob:
    job = AIJob(id=uuid.uuid4().hex, kind=kind, ref=ref, payload=payload)
    session.add(job)
    session.commit()
    return job


def enqueue_claim_context(session: Session, run_id: int, items: list[dict]) -> AIJob | None:
    """items: [{claim_id, claim, context, engine_label}]. El context és text de tercers: només viu fins que l'ordinador respon (≤ 24 h)."""
    if not items:
        return None
    return _add(session, "claim_context", f"run:{run_id}", {
        "prompt_version": ctx.PROMPT_VERSION, "system": ctx.SYSTEM_PROMPT, "schema": ctx.SCHEMA,
        "items": [{"id": str(i["claim_id"]), "user": ctx.user_prompt(i["claim"], i["context"])} for i in items],
        "private": {str(i["claim_id"]): {"context": i["context"], "engine_label": i.get("engine_label")} for i in items},
    })


def enqueue_outlet_framing(session: Session, clusters: list[dict], ref: str) -> AIJob | None:
    """clusters: [{cluster_id, headlines: [{slug, title, summary}]}]. Els mitjans van amb un codi neutre (M1, M2…)."""
    items, private = [], {}
    for c in clusters:
        heads, codes = [], {}
        for n, h in enumerate(c["headlines"], start=1):
            code = f"M{n}"
            codes[code] = h["slug"]
            heads.append({"outlet": code, "title": h["title"], "summary": h.get("summary") or ""})
        items.append({"id": str(c["cluster_id"]), "user": fr.user_prompt(heads)})
        private[str(c["cluster_id"])] = {"codes": codes, "headlines": heads}
    if not items:
        return None
    return _add(session, "outlet_framing", ref, {
        "prompt_version": fr.PROMPT_VERSION, "system": fr.SYSTEM_PROMPT, "schema": fr.SCHEMA, "items": items, "private": private,
    })


def pending_count(session: Session, kind: str) -> int:
    return len(session.exec(select(AIJob.id).where(AIJob.kind == kind, col(AIJob.status).in_(["queued", "running"]))).all())


def queued_article_ids(session: Session) -> set[int]:
    """Titulars que ja són en una feina d'angles pendent o en curs (per no encuar-los dues vegades)."""
    ids: set[int] = set()
    for job in session.exec(select(AIJob).where(AIJob.kind == "article_angle", col(AIJob.status).in_(["queued", "running"]))).all():
        for priv in ((job.payload or {}).get("private") or {}).values():
            ids.update(int(i["article_id"]) for i in priv.values())
    return ids


def enqueue_article_angles(session: Session, batches: list[tuple[str, dict]]) -> AIJob | None:
    """Cercador (ADR 0018): lots de titulars públics per al model de l'ordinador. batches: [(prompt d'usuari, mapa privat)]."""
    if not batches:
        return None
    from dada.ai import angle as ag

    return _add(session, "article_angle", f"angles:{_now():%Y-%m-%d}", {
        "prompt_version": ag.PROMPT_VERSION, "system": ag.SYSTEM_PROMPT, "schema": ag.SCHEMA,
        "items": [{"id": f"b{n}", "user": user} for n, (user, _priv) in enumerate(batches)],
        "private": {f"b{n}": priv for n, (_user, priv) in enumerate(batches)},
    })


def claim(session: Session, settings: Settings | None = None) -> AIJob | None:
    settings = settings or get_settings()
    touch_worker()
    now = _now()
    for stale in session.exec(select(AIJob).where(AIJob.status == "running")).all():
        if (_aware(stale.lease_until) or now) < now:
            if stale.attempts >= MAX_ATTEMPTS:
                stale.status, stale.error, stale.payload = "failed", "L'ordinador no ha acabat la feina.", None
            else:
                stale.status, stale.lease_until = "queued", None
            session.add(stale)
    session.commit()
    job = session.exec(select(AIJob).where(AIJob.status == "queued").order_by(col(AIJob.created_at)).limit(1)).first()
    if job is None:
        return None
    job.status, job.attempts = "running", job.attempts + 1
    job.lease_until, job.updated_at = now + timedelta(seconds=settings.worker_lease_s), now
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def public_view(job: AIJob) -> dict:
    """El que veu l'ordinador: prompt, esquema i elements. Mai les dades privades de validació."""
    p = job.payload or {}
    return {"id": job.id, "kind": job.kind, "prompt_version": p.get("prompt_version"), "system": p.get("system"),
            "schema": p.get("schema"), "items": p.get("items", [])}


def _running(session: Session, job_id: str) -> AIJob:
    job = session.get(AIJob, job_id)
    if job is None or job.status != "running" or job.payload is None:
        raise LocalJobError("Aquesta feina no és en curs.", 409)
    return job


def heartbeat(session: Session, job_id: str, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    touch_worker()
    job = _running(session, job_id)
    job.lease_until = _now() + timedelta(seconds=settings.worker_lease_s)
    session.add(job)
    session.commit()


def fail(session: Session, job_id: str, message: str) -> None:
    touch_worker()
    job = _running(session, job_id)
    job.status, job.error, job.payload, job.updated_at = "failed", message[:300], None, _now()
    session.add(job)
    session.commit()


def _log(session: Session, task: str, model: str, prompt_version: str, input_text: str, output: dict) -> None:
    session.add(AIDecisionLog(provider=PROVIDER, model=model[:80], task=task, prompt_version=prompt_version,
                              input_text=ctx.redacted(input_text), output=output, ai_assisted=True))


def submit(session: Session, job_id: str, model: str, outputs: list[dict]) -> dict:
    """outputs: [{id, output}] tal com els retorna l'ordinador. Es valida tot i es buida el text de tercers de la feina."""
    touch_worker()
    job = _running(session, job_id)
    private = (job.payload or {}).get("private") or {}
    by_id = {str(o.get("id")): o.get("output") for o in outputs if isinstance(o, dict)}
    handler = {"claim_context": _apply_claim_context, "article_angle": _apply_article_angles}.get(job.kind, _apply_outlet_framing)
    summary = handler(session, job, private, by_id, model[:80] or "desconegut")
    job.status, job.model, job.result, job.payload, job.updated_at = "done", model[:80], summary, None, _now()
    session.add(job)
    session.commit()
    return summary


def _apply_claim_context(session: Session, job: AIJob, private: dict, by_id: dict, model: str) -> dict:
    run_id = int((job.ref or "run:0").split(":")[1])
    stats = {"analitzades": 0, "rebaixades": 0, "descartades": 0}
    for claim_id, info in private.items():
        raw = by_id.get(claim_id)
        ref = session.exec(select(ValidationClaimRef).where(
            ValidationClaimRef.run_id == run_id, ValidationClaimRef.claim_id == int(claim_id))).first()
        if ref is None or not isinstance(raw, dict):
            stats["descartades"] += 1
            continue
        analysis, problem = ctx.validate(raw, info["context"])
        if analysis is None:
            stats["descartades"] += 1
            continue
        verdict = session.exec(select(Verdict).where(Verdict.claim_id == ref.claim_id)).first()
        engine_label = verdict.label if verdict else info.get("engine_label")
        effective, applied = ctx.apply_policy(engine_label, analysis)
        ref.context_ai = {
            **analysis.model_dump(), "model": model, "prompt_version": job.payload.get("prompt_version"), "applied": applied,
            "engine_label": engine_label, "effective_label": effective, "note": problem,
            "explanation": ctx.explain(analysis) if analysis.nuance != "cap" else None,
        }
        session.add(ref)
        _log(session, "claim_context", model, ctx.PROMPT_VERSION, info["context"], ref.context_ai)
        stats["analitzades"] += 1
        stats["rebaixades"] += int(applied)
    run = session.get(ValidationRun, run_id)
    if run is not None and stats["analitzades"]:
        run.ai_assisted = True  # hi ha intervingut un model: l'informe ho ha de dir
        session.add(run)
    return stats


def _apply_outlet_framing(session: Session, job: AIJob, private: dict, by_id: dict, model: str) -> dict:
    stored = 0
    for cluster_id, info in private.items():
        raw = by_id.get(cluster_id)
        if not isinstance(raw, dict):
            continue
        items = fr.validate(raw, info["headlines"])
        for it in items:
            slug = info["codes"].get(it.outlet)
            for axis in ("esquerra_dreta", "nacional"):
                session.add(OutletFramingScore(outlet_slug=slug, cluster_id=int(cluster_id), axis=axis,
                                               value=getattr(it, axis), evidence=it.evidence[:160], model=model))
                stored += 1
        _log(session, "outlet_framing", model, fr.PROMPT_VERSION, fr.user_prompt(info["headlines"]),
             {"items": [i.model_dump() for i in items]})
    return {"puntuacions": stored}


def _apply_article_angles(session: Session, job: AIJob, private: dict, by_id: dict, model: str) -> dict:
    from dada.ai import angle as ag
    from dada.modules.search.scheduler import _store

    stats = {"analitzats": 0, "descartats": 0}
    for batch_id, priv in private.items():
        raw = by_id.get(batch_id)
        results = ag.validate(raw, priv) if isinstance(raw, dict) else {}
        scored, discarded = _store(session, priv, results, "ollama", model)
        stats["analitzats"] += scored
        stats["descartats"] += discarded
        session.add(AIDecisionLog(provider=PROVIDER, model=model, task="article_angle", prompt_version=ag.PROMPT_VERSION,
                                  input_text=next((i["user"] for i in job.payload.get("items", []) if i["id"] == batch_id), ""),
                                  output=raw if isinstance(raw, dict) else {}, ai_assisted=True))
    return stats


def purge(session: Session, *, now: datetime | None = None, dry_run: bool = False) -> dict:
    """El text de tercers de les feines s'esborra a les 24 h (també si l'ordinador no ha respost); les feines, als 7 dies."""
    now = now or _now()
    # (el JSON buit es desa com a `null` JSON, no com a NULL SQL: es filtra a Python)
    with_text = [j for j in session.exec(select(AIJob).where(col(AIJob.created_at) < now - timedelta(hours=24))).all() if j.payload]
    old = session.exec(select(AIJob).where(col(AIJob.created_at) < now - timedelta(days=7))).all()
    if not dry_run:
        for j in with_text:
            j.payload = None
            if j.status in ("queued", "running"):
                j.status, j.error = "failed", "Caducada: l'ordinador no l'ha feta en 24 h."
            session.add(j)
        for j in old:
            session.delete(j)
    return {"ai_job_texts": len(with_text), "ai_jobs": len(old)}
