from datetime import UTC, datetime, timedelta

from sqlmodel import Session, func, select

from dada.compliance.retention import run_retention
from dada.core.bootstrap import bootstrap
from dada.core.config import get_settings
from dada.core.db import get_engine
from dada.domain.models import (
    AIDecisionLog,
    Article,
    ArticleFraming,
    Claim,
    Cluster,
    Contradiction,
    Evidence,
    Statement,
    TextSegment,
    Verdict,
)
from dada.pipeline.service import verify_text


def count(s, model):
    return s.exec(select(func.count()).select_from(model)).one()


def test_overview_exposes_methodology_retention_and_oversight(client):
    o = client.get("/api/compliance/overview").json()
    assert o["ai"]["effective"] == "rules" and o["ai"]["generative"] is False and len(o["ai"]["providers"]) == 4
    assert o["methodology"]["verdict_rules"]["rate"]["exact_abs"] == 0.15
    assert o["methodology"]["blindspot"]["thresholds"]["high_coverage"] == 0.7
    assert abs(sum(o["methodology"]["framing"]["weights"].values()) - 1.0) < 1e-9
    assert {i["source"] for i in o["methodology"]["indicators"]} == {"ine", "idescat", "eurostat", "bde"}
    assert o["data_protection"]["retention"] == {"articles_days": 90, "segments_days": 30, "ai_log_days": 365}
    assert o["data_protection"]["mode"] == "demo" and len(o["data_protection"]["stores"]) == 5
    ov = o["human_oversight"]
    assert ov["pending_contradictions"] >= 5 and ov["outlets_provisional"] == 0 and ov["outlets_total"] == 20
    assert any("revisió humana" in p for p in o["principles"]) and len(o["limitations"]) >= 5


def test_retention_defaults_to_a_dry_run_that_changes_nothing(client):
    r = client.post("/api/compliance/retention/run").json()
    assert r["dry_run"] is True and r["deleted"] == {"articles": 0, "segments": 0, "claims": 0, "validation_runs": 0, "ai_decisions": 0,
                                                "transcription_texts": 0, "transcription_jobs": 0, "ai_job_texts": 0, "ai_jobs": 0}


def test_retention_purges_only_what_is_old(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        verify_text(s, "L'atur a Espanya és del 14% el tercer trimestre del 2026.")
        assert count(s, Claim) == 1 and count(s, Verdict) == 1 and count(s, Evidence) == 1
        arts_before, logs_before, statements = count(s, Article), count(s, AIDecisionLog), count(s, Statement)

        # simula el pas del temps: ara + 40 dies -> el text enganxat (30 d) caduca, però els titulars (90 d) i el registre d'IA (365 d), no
        future = datetime.now(UTC) + timedelta(days=40)
        dry = run_retention(s, now=future, dry_run=True)
        assert dry["deleted"]["segments"] == 1 and dry["deleted"]["claims"] == 1 and dry["deleted"]["articles"] == 0
        assert count(s, TextSegment) == 1                                   # el dry run no esborra res

        rep = run_retention(s, now=future)
        assert rep["deleted"]["segments"] == 1
        assert [count(s, m) for m in (TextSegment, Claim, Verdict, Evidence)] == [0, 0, 0, 0]
        assert count(s, Article) == arts_before and count(s, AIDecisionLog) == logs_before

        # +120 dies: caduquen també els titulars (+ framing + clústers orfes) i, a +400, el registre d'IA
        run_retention(s, now=datetime.now(UTC) + timedelta(days=120))
        assert count(s, Article) == 0 and count(s, ArticleFraming) == 0 and count(s, Cluster) == 0
        assert count(s, AIDecisionLog) == logs_before
        run_retention(s, now=datetime.now(UTC) + timedelta(days=400))
        assert count(s, AIDecisionLog) == 0

        # les declaracions públiques i la seva revisió humana NO es purguen
        assert count(s, Statement) == statements and count(s, Contradiction) > 0


def test_retention_windows_are_configurable(settings_env, monkeypatch):
    monkeypatch.setenv("SEGMENT_RETENTION_DAYS", "1")
    get_settings.cache_clear()
    bootstrap()
    with Session(get_engine()) as s:
        verify_text(s, "L'atur a Espanya és del 14% el tercer trimestre del 2026.")
        rep = run_retention(s, now=datetime.now(UTC) + timedelta(days=2))
        assert rep["deleted"]["segments"] == 1
