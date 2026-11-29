"""Retenció de dades (RGPD, minimització): purga periòdica del que ja no cal conservar.

- Titulars (i el seu framing): `RETENTION_DAYS` (90) segons la data de publicació.
- Textos enganxats pels usuaris + afirmacions, evidències i veredictes derivats: `SEGMENT_RETENTION_DAYS` (30);
  poden contenir dades personals que algú hagi enganxat. També els informes del validador (`ValidationRun`) i les seves referències.
- Registre de decisions d'IA: `AI_LOG_RETENTION_DAYS` (365): es manté més temps per a la traçabilitat (AI Act).
- Declaracions i votacions d'actors públics NO es purguen: són informació pública amb finalitat periodística
  (art. 85 RGPD); es poden esborrar a mà (veure docs/rgpd/).
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlmodel import Session, col, func, select

from dada.ai.local_jobs import purge as local_ai_purge
from dada.core.config import Settings, get_settings
from dada.domain.models import (
    AIDecisionLog,
    Article,
    ArticleAngle,
    ArticleFraming,
    Claim,
    Cluster,
    Evidence,
    TextSegment,
    ValidationClaimRef,
    ValidationRun,
    Verdict,
)
from dada.modules.validator.transcription import purge as transcription_purge

log = logging.getLogger(__name__)


def _count(session: Session, model, where) -> int:
    return session.exec(select(func.count()).select_from(model).where(where)).one()


def run_retention(
    session: Session, settings: Settings | None = None, *, now: datetime | None = None, dry_run: bool = False
) -> dict:
    s = settings or get_settings()
    now = now or datetime.now(UTC)
    art_cut = now - timedelta(days=s.retention_days)
    seg_cut = now - timedelta(days=s.segment_retention_days)
    log_cut = now - timedelta(days=s.ai_log_retention_days)

    old_articles = col(Article.published_at) < art_cut
    old_segments = col(TextSegment.created_at) < seg_cut
    seg_ids = select(TextSegment.id).where(old_segments)
    claim_ids = select(Claim.id).where(col(Claim.segment_id).in_(seg_ids))
    old_logs = col(AIDecisionLog.created_at) < log_cut
    old_runs = col(ValidationRun.created_at) < seg_cut  # informes del validador: mateix termini que els segments
    run_ids = select(ValidationRun.id).where(old_runs)

    report = {
        "dry_run": dry_run, "run_at": now.isoformat(),
        "cutoffs": {"articles": art_cut.isoformat(), "segments": seg_cut.isoformat(), "ai_log": log_cut.isoformat()},
        "deleted": {
            "articles": _count(session, Article, old_articles),
            "segments": _count(session, TextSegment, old_segments),
            "claims": _count(session, Claim, col(Claim.segment_id).in_(seg_ids)),
            "validation_runs": _count(session, ValidationRun, old_runs),
            "ai_decisions": _count(session, AIDecisionLog, old_logs),
        },
    }
    report["deleted"].update(transcription_purge(session, s, now=now, dry_run=True))
    report["deleted"].update(local_ai_purge(session, now=now, dry_run=True))
    if dry_run:
        return report

    transcription_purge(session, s, now=now)  # text de les transcripcions automàtiques (24 h) i feines velles (7 dies)
    local_ai_purge(session, now=now)  # text de tercers de les feines d'IA local (24 h) i feines velles (7 dies)
    art_ids = select(Article.id).where(old_articles)
    session.exec(delete(ArticleFraming).where(col(ArticleFraming.article_id).in_(art_ids)))
    session.exec(delete(ArticleAngle).where(col(ArticleAngle.article_id).in_(art_ids)))  # l'anàlisi del Cercador va amb el titular
    session.exec(delete(Article).where(old_articles))
    session.exec(delete(ValidationClaimRef).where(
        col(ValidationClaimRef.run_id).in_(run_ids) | col(ValidationClaimRef.claim_id).in_(claim_ids)
    ))
    session.exec(delete(ValidationRun).where(old_runs))
    session.exec(delete(Verdict).where(col(Verdict.claim_id).in_(claim_ids)))
    session.exec(delete(Evidence).where(col(Evidence.claim_id).in_(claim_ids)))
    session.exec(delete(Claim).where(col(Claim.segment_id).in_(seg_ids)))
    session.exec(delete(TextSegment).where(old_segments))
    session.exec(delete(AIDecisionLog).where(old_logs))
    used = select(Article.cluster_id).where(col(Article.cluster_id).is_not(None))
    removed_clusters = session.exec(select(func.count()).select_from(Cluster).where(col(Cluster.id).not_in(used))).one()
    session.exec(delete(Cluster).where(col(Cluster.id).not_in(used)))
    session.commit()
    report["deleted"]["clusters"] = removed_clusters
    log.info("Retenció aplicada: %s", report["deleted"])
    return report
