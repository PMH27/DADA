"""Servei del validador: el cos de tercers no es desa, neteja davant errors, retenció, guarda de LLM remot i creuament amb l'Hemeroteca."""

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlmodel import Session, func, select

from dada.ai.factory import ProviderSelection
from dada.ai.rules.provider import RulesProvider
from dada.compliance.retention import run_retention
from dada.core.bootstrap import bootstrap
from dada.core.config import Settings
from dada.core.db import get_engine
from dada.domain.models import (
    AIDecisionLog,
    Claim,
    Contradiction,
    TextSegment,
    ValidationClaimRef,
    ValidationRun,
    Verdict,
)
from dada.modules.validator import service
from dada.modules.validator.safe_fetch import FixtureFetcher
from dada.modules.validator.service import (
    ValidatorError,
    build_report,
    validate_article_text,
    validate_article_url,
    validate_transcript,
    validate_video_url,
)
from dada.modules.validator.url_extractor import extract_article
from dada.modules.validator.youtube import ManualOnlyAdapter

ARTICLE = "https://demo.dada.local/economia/atur-baixa"
PAYWALL = "https://demo.dada.local/economia/nomes-per-a-subscriptors"
CONTRADICTION = "possible contradicció — pendent de revisió humana"


@pytest.fixture
def db(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        yield s


def count(session: Session, model) -> int:
    return session.exec(select(func.count()).select_from(model)).one()


def dump(settings: Settings) -> str:
    conn = sqlite3.connect(settings.database_url.removeprefix("sqlite:///"))
    try:
        return "\n".join(conn.iterdump())
    finally:
        conn.close()


# ----------------------------------------------------------------------------- article per URL


def test_article_report_and_body_is_not_stored(db, settings_env):
    r = validate_article_url(db, ARTICLE)
    assert r.access == "ok" and not r.limited and r.provider == "rules" and not r.ai_assisted
    assert (r.title, r.author, r.outlet_name) == ("L'atur baixa al tercer trimestre", "Redacció Demo", "Diari Demo")
    assert [c.verdict.label for c in r.claims] == ["Verdader", "Enganyós", "Verdader"]
    assert r.counts["claims_total"] == 6 and r.counts["check_worthy"] == 3 and r.counts["opinion"] == 1
    first = r.claims[0]
    assert first.verdict.sources[0].source == "ine" and first.verdict.sources[0].simulated and first.verdict.official_value == 10.9
    assert any("TextRank" in label for label in r.labels) and any("no desat" in label for label in r.labels)
    assert not any(label.startswith("Assistit per IA") for label in r.labels)
    assert 1 <= len(r.summary.sentences) <= 3 and all(len(s.text) <= 300 for s in r.summary.sentences)

    # --- el cos íntegre no és a la BD: només hi queden les afirmacions verificables i el resum extractiu (≤ 3 frases)
    body = extract_article(FixtureFetcher(settings_env).fetch(ARTICLE)).article.paragraphs
    kept = {c.text for c in r.claims} | {x.text for x in r.summary.sentences}
    hidden = [p for p in body if p not in kept]
    assert len(body) == 6 and len(kept) <= 6 and hidden, "el test ha de tenir frases que NO es poden desar"
    text = dump(settings_env)
    for paragraph in hidden:
        assert paragraph[:45] not in text, paragraph
    assert "Llegeix també" not in text and "Tots els drets reservats" not in text           # ni el que no és cos
    assert {s.text for s in db.exec(select(TextSegment)).all()} == {""}
    assert count(db, Claim) == 3                                   # només les verificables
    logs = db.exec(select(AIDecisionLog).where(AIDecisionLog.task == "classify_claims")).all()
    assert logs and all(lg.input_text.startswith("[redactat") for lg in logs), [(lg.task, lg.input_text[:40]) for lg in logs]                      # cap frase de tercers, de cap tasca
    assert all(lg.output.get("redacted") for lg in logs if lg.task == "classify_claims")
    assert all(lg.output["sentences"] >= 1 for lg in logs)


def test_report_can_be_rebuilt_from_db_without_transcript(db):
    created = validate_article_url(db, ARTICLE)
    rebuilt = build_report(db, created.run_id)
    assert [c.model_dump() for c in rebuilt.claims] == [c.model_dump() for c in created.claims]
    assert rebuilt.summary == created.summary and rebuilt.counts == created.counts and rebuilt.transcript is None
    with pytest.raises(ValidatorError):
        build_report(db, 9999)


def test_blocked_offline_and_unsafe_urls_store_nothing(db):
    for url, access in [
        ("https://demo.dada.local/economia/bloquejat", "bloquejat"), ("https://qualsevol.cat/x", "demo_sense_xarxa"),
        ("file:///etc/passwd", "url_no_permesa"),
    ]:
        r = validate_article_url(db, url)
        assert r.access == access and r.run_id is None and r.claims == [] and r.access_note
    assert count(db, ValidationRun) == 0 and count(db, TextSegment) == 0 and count(db, Claim) == 0


def test_paywalled_article_is_analysed_only_publicly(db):
    r = validate_article_url(db, PAYWALL)
    assert r.access == "paywall" and r.limited and "No se salta cap mur de pagament" in r.access_note
    assert r.title == "L'informe que preocupa el Govern" and r.summary.sentences == []
    assert r.run_id is not None and r.claims == []


def test_manual_text_mode(db, settings_env):
    r = validate_article_text(
        db, "Titular manual", "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.\n\nAltre paràgraf sense dades.",
        url="https://www.exemple.cat/a",
    )
    assert r.source_type == "pasted_text" and r.origin == "pasted" and r.claims[0].verdict.label == "Verdader"
    assert "Altre paràgraf" not in dump(settings_env)
    for bad in ("", "   \n\n  "):
        with pytest.raises(ValidatorError):
            validate_article_text(db, "T", bad)
    with pytest.raises(ValidatorError):
        validate_article_text(db, "T", "x" * 400_001)


# ----------------------------------------------------------------------------- vídeo / transcripció


def test_demo_video_has_precise_timestamps(db, settings_env):
    r = validate_video_url(db, "demo-atur-01")
    assert r.access == "ok" and r.origin == "mock" and r.source_type == "video_transcript"
    assert [(c.timestamp, c.verdict.label) for c in r.claims] == [("0:04", "Verdader"), ("0:20", "Verdader"), ("0:27", "Enganyós")]
    assert [t.timestamp for t in r.transcript][:3] == ["0:00", "0:04", "0:14"] and "[Música]" not in str(r.transcript)  # una línia per cue
    assert r.transcript[-1].timestamp == "1:10" and all(t.start_s is not None for t in r.transcript)
    rebuilt = build_report(db, r.run_id)
    assert rebuilt.transcript is None                                 # la transcripció no es desa
    assert [c.model_dump() for c in rebuilt.claims] == [c.model_dump() for c in r.claims]
    assert "Tornem després de la pausa" not in dump(settings_env)


def test_pasted_transcript_links_to_the_exact_second(db):
    raw = "0:00 Bona nit.\n0:04 Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.\n0:09 Això és tot."
    r = validate_transcript(db, raw, video_url="https://youtu.be/dQw4w9WgXcQ", title="Debat", channel="Canal")
    assert r.video_id == "dQw4w9WgXcQ" and r.source_url is None and r.author == "Canal"
    assert r.claims[0].timestamp == "0:04" and r.claims[0].watch_url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=4s"
    assert r.transcript[0].watch_url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_vtt_upload_and_invalid_transcripts(db):
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:05.000\nL'atur a Espanya és del 14% el tercer trimestre del 2026.\n"
    assert validate_transcript(db, vtt, origin="uploaded").claims[0].verdict.label == "Enganyós"
    with pytest.raises(ValidatorError):
        validate_transcript(db, "   ")
    with pytest.raises(ValidatorError):
        validate_transcript(db, vtt, video_url="https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ")
    with pytest.raises(ValidatorError):
        validate_transcript(db, "x" * 400_001)
    with pytest.raises(ValidatorError):
        validate_video_url(db, "https://www.exemple.cat/no-es-youtube")


def test_no_automatic_youtube_download_by_default(db, settings_env):
    r = validate_video_url(db, "https://youtu.be/dQw4w9WgXcQ", adapter=ManualOnlyAdapter())
    assert r.access == "sense_transcripcio" and r.run_id is None and "Mostra la transcripció" in r.access_note
    assert settings_env.youtube_transcript_backend == "none"
    # un valor no revisat per guardian no és ni acceptat per la configuració (tanca per defecte)
    with pytest.raises(ValidationError):
        Settings(youtube_transcript_backend="innertube")
    # demo: un id desconegut explica com aportar la transcripció, sense anar a Internet
    assert validate_video_url(db, "https://youtu.be/dQw4w9WgXcQ").access == "sense_transcripcio"


# ----------------------------------------------------------------------------- Hemeroteca


def test_crossref_candidates_are_ephemeral_and_need_review(db):
    before = count(db, Contradiction)
    r = validate_article_url(db, ARTICLE)
    marta = next(c for c in r.claims if c.speaker)
    assert marta.speaker.slug == "marta-vidal-demo" and marta.speaker.how == "atribuida"
    assert len(marta.crossref) == 1
    cand = marta.crossref[0]
    assert cand.label == CONTRADICTION and cand.needs_review and cand.actor_slug == "marta-vidal-demo"
    assert "reforma laboral" in cand.statement_text and cand.engine == "rules"
    assert count(db, Contradiction) == before                      # res a l'Hemeroteca: ho decideix una persona
    assert any("pendents de revisió humana" in label for label in r.labels)


def test_explicit_speaker_and_unknown_speaker(db):
    raw = "0:00 La reforma laboral ha fracassat i l'atur a Espanya és del 14% el tercer trimestre del 2026."
    r = validate_transcript(db, raw, speaker_slug="marta-vidal-demo")
    c = r.claims[0]
    assert c.speaker.how == "indicat"
    assert c.crossref and c.crossref[0].label == CONTRADICTION
    with pytest.raises(ValidatorError):
        validate_transcript(db, raw, speaker_slug="no-existeix")


# ----------------------------------------------------------------------------- privadesa i seguretat


def test_remote_llm_is_not_used_for_third_party_text_by_default(db, settings_env, monkeypatch):
    class Remote(RulesProvider):
        name = "anthropic"

    monkeypatch.setattr(service, "select_provider", lambda _s: ProviderSelection(Remote(), "anthropic"))
    provider, note = service._choose_provider(settings_env)
    assert provider.name == "rules" and "no hi surt de la màquina" in note
    r = validate_article_url(db, ARTICLE)
    assert r.provider == "rules" and r.provider_note and not r.ai_assisted

    settings_env.validator_allow_remote_llm = True
    provider, note = service._choose_provider(settings_env)
    assert provider.name == "anthropic" and note is None


def test_failure_midway_leaves_no_body_behind(db, settings_env, monkeypatch):
    real = service.verify_text
    calls = {"n": 0}

    def flaky(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("fallada simulada")
        return real(*a, **kw)

    monkeypatch.setattr(service, "verify_text", flaky)
    last_log = db.exec(select(func.max(AIDecisionLog.id))).one() or 0
    raw = "0:00 Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.\n5:00 L'atur a Espanya és del 14% el tercer trimestre del 2026."
    with pytest.raises(RuntimeError):
        validate_transcript(db, raw)
    assert calls["n"] == 2
    assert count(db, Claim) == 0 and count(db, Verdict) == 0 and count(db, ValidationRun) == 0 and count(db, ValidationClaimRef) == 0
    assert {s.text for s in db.exec(select(TextSegment)).all()} <= {""}
    text = dump(settings_env)
    assert "Segons l'INE, l'atur a Espanya" not in text and "L'atur a Espanya és del 14%" not in text
    logs = db.exec(select(AIDecisionLog).where(AIDecisionLog.id > last_log)).all()
    assert logs and all(lg.input_text.startswith("[redactat") for lg in logs)                      # cap frase de tercers, de cap tasca
    assert all(lg.output.get("redacted") for lg in logs if lg.task == "classify_claims")


def test_validator_user_agent_must_be_ascii():
    with pytest.raises(ValidationError):
        Settings(validator_user_agent="DADA/0.1 (validador de notícies)")


def test_retention_purges_validation_reports(db):
    r = validate_article_url(db, ARTICLE)
    assert count(db, ValidationRun) == 1 and count(db, ValidationClaimRef) == 3
    dry = run_retention(db, now=datetime.now(UTC) + timedelta(days=40), dry_run=True)
    assert dry["deleted"]["validation_runs"] == 1
    run_retention(db, now=datetime.now(UTC) + timedelta(days=40))
    assert count(db, ValidationRun) == 0 and count(db, ValidationClaimRef) == 0 and count(db, Claim) == 0
    with pytest.raises(ValidatorError):
        build_report(db, r.run_id)


def test_llm_crossref_candidate_makes_the_report_ai_assisted_but_not_the_verdict(db, settings_env, monkeypatch):
    """Etiquetatge d'IA coherent: si un LLM tria una candidata de l'Hemeroteca, l'informe ho diu; els veredictes segueixen sent de regles."""

    class FakeLlm(RulesProvider):
        name = "ollama"

        def stance(self, a, b):
            return super().stance(a, b).model_copy(update={"engine": "llm"})

    monkeypatch.setattr(service, "select_provider", lambda _s: ProviderSelection(FakeLlm(), "ollama"))
    r = validate_article_url(db, ARTICLE)
    with_candidates = [c for c in r.claims if c.crossref]
    assert with_candidates and all(x.engine == "llm" for c in with_candidates for x in c.crossref)
    assert r.ai_assisted is True and any(label.startswith("Assistit per IA") for label in r.labels)
    assert all(c.ai_assisted is False and not c.verdict.ai_assisted for c in r.claims)      # el veredicte és del motor de regles
    assert build_report(db, r.run_id).ai_assisted is True


def test_pasted_text_url_must_be_plain_http(db):
    for bad in ("javascript:alert(1)", "data:text/html,<b>x</b>", "ftp://exemple.cat/a", "https://usuari:clau@exemple.cat/a", "//exemple.cat/a"):
        with pytest.raises(ValidatorError):
            validate_article_text(db, "T", "Segons l'INE, l'atur a Espanya és del 14% el tercer trimestre del 2026.", url=bad)
    ok = validate_article_text(db, "T", "Segons l'INE, l'atur a Espanya és del 14% el tercer trimestre del 2026.", url="https://exemple.cat/a")
    assert ok.source_url == "https://exemple.cat/a"
