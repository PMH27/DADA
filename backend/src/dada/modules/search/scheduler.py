"""IA del Cercador en segon pla (ADR 0018): cada `ANGLE_AI_INTERVAL_MINUTES`, els titulars que només tenen l'anàlisi per regles
s'envien en lots (agrupats per tema) a Groq; si no hi ha Groq però sí treballador, a la cua de l'ordinador (Ollama).

Pressupost: `ANGLE_AI_DAILY_REQUESTS` al dia i `ANGLE_AI_PER_MINUTE` per minut, comptats al `ai_decision_log` (sense estat en
memòria). Un titular que falla 3 vegades ja no es torna a provar (es queda amb les regles).
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlmodel import Session, col, func, select

from dada.ai import angle as AG
from dada.ai import local_jobs
from dada.core.config import Settings, get_settings
from dada.domain.models import AIDecisionLog, Article, ArticleAngle, Outlet
from dada.modules.search.ai_engine import EngineBusy, EngineError, GroqEngine, InvalidAnswer

log = logging.getLogger(__name__)
TASKS = ("article_angle", "search_expansion")
MAX_ATTEMPTS = 3
MAX_LOCAL_JOBS = 2  # feines d'angles pendents a la cua de l'ordinador (si és apagat, la cua no creix i el validador no espera)
EXPANSION_SHARE = 4  # les ampliacions de consulta (públic) només poden gastar 1/4 del pressupost diari


def _count_since(session: Session, since: datetime) -> int:
    return session.exec(select(func.count()).select_from(AIDecisionLog).where(
        AIDecisionLog.provider == GroqEngine.name, col(AIDecisionLog.task).in_(TASKS), col(AIDecisionLog.created_at) >= since,
    )).one()


def requests_today(session: Session, now: datetime | None = None, *, task: str | None = None) -> int:
    now = now or datetime.now(UTC)
    since = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if task is None:
        return _count_since(session, since)
    return session.exec(select(func.count()).select_from(AIDecisionLog).where(
        AIDecisionLog.provider == GroqEngine.name, AIDecisionLog.task == task, col(AIDecisionLog.created_at) >= since,
    )).one()


def expansion_allowed(session: Session, settings: Settings, now: datetime | None = None) -> bool:
    """El públic pot ampliar consultes amb IA fins a 1/4 del pressupost diari; la resta queda per analitzar titulars."""
    cap = max(1, settings.angle_ai_daily_requests // EXPANSION_SHARE)
    return requests_today(session, now, task="search_expansion") < cap and budget_left(session, settings, now)[0] > 0


def budget_left(session: Session, settings: Settings, now: datetime | None = None) -> tuple[int, str | None]:
    """(peticions que encara es poden fer ara, motiu si és 0: «budget» del dia o «rate» del minut)."""
    now = now or datetime.now(UTC)
    day = settings.angle_ai_daily_requests - requests_today(session, now)
    minute = settings.angle_ai_per_minute - _count_since(session, now - timedelta(minutes=1))
    if day <= 0:
        return 0, "budget"
    if minute <= 0:
        return 0, "rate"
    return min(day, minute), None


def log_call(session: Session, task: str, model: str | None, prompt_version: str, user: str, output: dict) -> None:
    session.add(AIDecisionLog(provider=GroqEngine.name, model=(model or "")[:80], task=task, prompt_version=prompt_version,
                              input_text=user, output=output, ai_assisted=True))


def _pending(session: Session, limit: int, exclude: set[int]) -> list[tuple[Article, Outlet]]:
    """Titulars pendents d'IA, del més nou al més vell (primer el que acaba d'arribar, després el fons dels 90 dies)."""
    rows = session.exec(
        select(Article, Outlet).join(Outlet, Outlet.id == Article.outlet_id)
        .join(ArticleAngle, ArticleAngle.article_id == Article.id)
        .where(ArticleAngle.engine == "rules", col(ArticleAngle.attempts) < MAX_ATTEMPTS)
        .order_by(col(Article.published_at).desc()).limit(limit + len(exclude))
    ).all()
    return [(a, o) for a, o in rows if a.id not in exclude][:limit]


def make_batches(pairs: list[tuple[Article, Outlet]], size: int) -> list[list[tuple[Article, Outlet]]]:
    """Lots plens de ≤ `size` titulars. Els del mateix tema van junts (el model veu com el titulen els altres); com que amb dades
    reals la majoria de temes tenen 1–2 titulars, s'hi posen diversos temes per lot (cada petició compta al pressupost)."""
    groups: dict[object, list] = {}
    for n, (art, outlet) in enumerate(pairs):
        key = ("c", art.cluster_id) if art.cluster_id is not None else ("s", n)
        groups.setdefault(key, []).append((art, outlet))
    batches: list[list] = []
    current: list = []
    for group in groups.values():
        for i in range(0, len(group), size):
            chunk = group[i:i + size]
            if len(current) + len(chunk) > size:
                batches.append(current)
                current = []
            current = current + chunk
    if current:
        batches.append(current)
    return batches


def _store(session: Session, private: dict[str, dict], results: dict[int, AG.AngleOut], engine: str, model: str | None) -> tuple[int, int]:
    scored = discarded = 0
    for info in private.values():
        row = session.get(ArticleAngle, info["article_id"])
        if row is None or row.engine != "rules":
            continue
        res = results.get(info["article_id"])
        if res is None:
            row.attempts += 1
            discarded += 1
        else:
            row.angles, row.esquerra_dreta, row.nacional, row.evidence = res.angles, res.esquerra_dreta, res.nacional, res.evidence
            row.engine, row.model, row.prompt_version, row.computed_at = engine, (model or "")[:80], AG.PROMPT_VERSION, datetime.now(UTC)
            scored += 1
        session.add(row)
    return scored, discarded


def run_angle_pass(session: Session, settings: Settings | None = None, *, engine: GroqEngine | None = None,
                   now: datetime | None = None) -> dict:
    settings = settings or get_settings()
    engine = engine or GroqEngine(settings)
    res: dict = {"batches": 0, "scored": 0, "discarded": 0, "stopped": None, "queued_local": 0}
    reasons: Counter = Counter()
    size = max(1, settings.angle_ai_batch)
    if not engine.available:
        if local_jobs.enabled(settings) and local_jobs.pending_count(session, "article_angle") < MAX_LOCAL_JOBS:
            pairs = _pending(session, size * 5, local_jobs.queued_article_ids(session))
            batches = [AG.build_batch(b) for b in make_batches(pairs, size)]
            if batches and local_jobs.enqueue_article_angles(session, batches):
                res["queued_local"] = len(pairs)
        return res
    left, why = budget_left(session, settings, now)
    if left <= 0:
        res["stopped"] = why
        return res
    for batch in make_batches(_pending(session, size * left, set()), size):
        left, why = budget_left(session, settings, now)
        if left <= 0:
            res["stopped"] = why
            break
        user, private = AG.build_batch(batch)
        try:
            raw = engine.complete_json(AG.SYSTEM_PROMPT, user)
        except EngineBusy:
            res["stopped"] = "rate"
            break
        except InvalidAnswer as exc:  # la petició s'ha fet (compta al pressupost) però la resposta no serveix
            log_call(session, "article_angle", engine.model, AG.PROMPT_VERSION, user, {"error": str(exc)[:200]})
            _, discarded = _store(session, private, {}, engine.name, engine.model)
            res["discarded"] += discarded
            res["batches"] += 1
            session.commit()
            continue
        except EngineError as exc:  # xarxa, credencials, error del servei: s'atura i es torna a provar a la passada següent
            log.warning("IA del Cercador: %s", exc)
            res["stopped"] = "error"
            break
        log_call(session, "article_angle", engine.model, AG.PROMPT_VERSION, user, raw)
        scored, discarded = _store(session, private, AG.validate(raw, private, reasons), engine.name, engine.model)
        res["scored"] += scored
        res["discarded"] += discarded
        res["batches"] += 1
        session.commit()
    if res["batches"]:
        log.info("IA del Cercador: %s · motius: %s", res, dict(reasons))
    return res
