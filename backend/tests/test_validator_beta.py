"""Tancament de beta del validador: migració 0004, retenció mixta, mode live (PageFetcher), guarda de LLM remot, límits de les
afirmacions desades, registre d'IA sense frases de tercers i etiqueta «assistit per IA» coherent."""

import sqlite3
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlmodel import Session, SQLModel, func, select

from dada.ai.factory import ProviderSelection
from dada.ai.rules.provider import RulesProvider
from dada.compliance.retention import run_retention
from dada.core.bootstrap import bootstrap
from dada.core.config import Settings
from dada.core.db import BACKEND_DIR, get_engine
from dada.domain.models import AIDecisionLog, Claim, ValidationClaimRef, ValidationRun
from dada.modules.validator import service
from dada.modules.validator.safe_fetch import FetchRefused, PageFetcher, get_fetcher
from dada.modules.validator.service import (
    ValidatorError,
    build_report,
    validate_article_text,
    validate_article_url,
)

ARTICLE = "https://demo.dada.local/economia/atur-baixa"
CLAIM = "Segons l'INE, l'atur a Espanya és del 14% el tercer trimestre del 2026."


@pytest.fixture
def db(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        yield s


def count(session: Session, model) -> int:
    return session.exec(select(func.count()).select_from(model)).one()


# ----------------------------------------------------------------------------- migració 0004


def _alembic(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["configure_logger"] = False
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def test_migration_0004_upgrades_an_existing_db_and_downgrades_cleanly(tmp_path):
    url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    cfg = _alembic(url)
    command.upgrade(cfg, "0003")
    engine = create_engine(url)
    assert "validationrun" not in inspect(engine).get_table_names()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO actor (slug, name, is_synthetic) VALUES ('existent-demo', 'Persona Existent', 1)"))

    command.upgrade(cfg, "head")
    insp = inspect(engine)
    assert {"validationrun", "validationclaimref"} <= set(insp.get_table_names())
    with engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM actor")).scalars().all() == ["Persona Existent"]   # les dades prèvies hi són
    unique_cols = [i["column_names"] for i in insp.get_indexes("validationclaimref") if i["unique"]]
    assert ["claim_id"] in unique_cols                                                  # una afirmació només pertany a un informe

    command.downgrade(cfg, "0003")  # desfà 0004 (i les posteriors)
    insp = inspect(engine)
    assert "validationrun" not in insp.get_table_names() and "validationclaimref" not in insp.get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM actor")).scalar() == 1
    engine.dispose()


def test_models_match_migrations_head(tmp_path):
    """Cap columna/taula dels models sense migració (trencaria només les BD existents)."""
    url = f"sqlite:///{(tmp_path / 'drift.db').as_posix()}"
    command.upgrade(_alembic(url), "head")
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(
                conn, opts={"compare_type": False, "include_object": lambda o, n, t, r, c: not (t == "table" and (n or "").startswith(("statement_fts", "article_fts")))}
            )
            diff = compare_metadata(ctx, SQLModel.metadata)
        assert diff == [], diff
    finally:
        engine.dispose()


# ----------------------------------------------------------------------------- retenció mixta


def _age_run(session: Session, run_id: int, days: int) -> None:
    """Envelleix un informe i els segments de les seves afirmacions."""
    past = datetime.now(UTC) - timedelta(days=days)
    seg_ids = [c.segment_id for c in session.exec(
        select(Claim).join(ValidationClaimRef, ValidationClaimRef.claim_id == Claim.id).where(ValidationClaimRef.run_id == run_id)
    ).all()]
    session.connection().execute(text("UPDATE validationrun SET created_at = :d WHERE id = :i"), {"d": past, "i": run_id})
    for sid in set(seg_ids):
        session.connection().execute(text("UPDATE textsegment SET created_at = :d WHERE id = :i"), {"d": past, "i": sid})
    session.commit()


def test_retention_only_deletes_old_validation_runs_and_respects_the_exact_limit(db):
    old = validate_article_url(db, ARTICLE)
    fresh = validate_article_url(db, ARTICLE)
    _age_run(db, old.run_id, 40)

    dry = run_retention(db, dry_run=True)
    assert dry["deleted"]["validation_runs"] == 1 and count(db, ValidationRun) == 2
    done = run_retention(db)                                                     # PRAGMA foreign_keys=ON: sense errors d'integritat
    assert done["deleted"]["validation_runs"] == 1 and count(db, ValidationRun) == 1
    with pytest.raises(ValidatorError):
        build_report(db, old.run_id)
    kept = build_report(db, fresh.run_id)
    assert [c.verdict.label for c in kept.claims] == ["Verdader", "Enganyós", "Verdader"] and count(db, ValidationClaimRef) == 3

    day = datetime.now(UTC)
    run_retention(db, now=day + timedelta(days=29))
    assert count(db, ValidationRun) == 1                                         # a 29 d, no
    run_retention(db, now=day + timedelta(days=31))
    assert count(db, ValidationRun) == 0 and count(db, Claim) == 0                # a 31 d, sí


# ----------------------------------------------------------------------------- mode live (PageFetcher) sense xarxa real

PUBLIC = "93.184.216.34"


def _resolver(host: str, port: int) -> list[str]:
    if host == "www.exemple.cat":
        return [PUBLIC]
    raise FetchRefused("sense resoldre")


def _page(paragraphs: list[str]) -> str:
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return f'<html><head><title>Titular de prova</title><meta property="og:title" content="Titular de prova"></head><body><article>{body}</article></body></html>'


def _live_fetcher(settings) -> PageFetcher:
    return PageFetcher(settings, client=httpx.Client(), resolver=_resolver, sleep=lambda _s: None, clock=lambda: 1000.0)


@respx.mock
def test_live_fetcher_report_stores_no_body(db, settings_env):
    secret = "MARCASECRETA un paràgraf llarg i sense cap xifra que no s'ha de desar enlloc de la base de dades perquè és contingut de tercers."
    html = _page([secret, CLAIM + " Això és una afirmació verificable d'una notícia real.", "Un tercer paràgraf amb prou text per superar el mínim de l'extractor i res més. " * 6])
    respx.get("https://www.exemple.cat/robots.txt").respond(404)
    respx.get("https://www.exemple.cat/noticia").respond(200, html=html)
    r = validate_article_url(db, "https://www.exemple.cat/noticia", fetcher=_live_fetcher(settings_env))
    assert r.access == "ok" and r.source_url == "https://www.exemple.cat/noticia" and r.origin == "fetched"
    assert [c.verdict.label for c in r.claims] == ["Enganyós"]
    conn = sqlite3.connect(settings_env.database_url.removeprefix("sqlite:///"))
    try:
        dump = "\n".join(conn.iterdump())
        hits = [ln[:160] for ln in dump.split("\n") if "MARCASECRETA" in ln]
        assert all(ln.startswith('INSERT INTO "validationrun"') for ln in hits), hits         # només al resum extractiu (≤ 3 frases)
        assert "MARCASECRETA" not in str(db.exec(select(Claim.text)).all())
        assert r.summary.sentences and all(len(x.text) <= 300 for x in r.summary.sentences)
    finally:
        conn.close()


@respx.mock
def test_live_fetcher_blocked_or_robots_denied_returns_empty_report_and_stores_nothing(db, settings_env):
    respx.get("https://www.exemple.cat/robots.txt").respond(200, text="User-agent: *\nDisallow: /privat")
    page = respx.get("https://www.exemple.cat/privat/x").respond(200, html=_page(["x" * 300]))
    r = validate_article_url(db, "https://www.exemple.cat/privat/x", fetcher=_live_fetcher(settings_env))
    assert r.access == "bloquejat_robots" and r.run_id is None and r.claims == [] and not page.called
    assert count(db, ValidationRun) == 0 and count(db, Claim) == 0


def test_live_mode_uses_the_real_fetcher_not_fixtures():
    assert isinstance(get_fetcher(Settings(dada_mode="live")), PageFetcher)


# ----------------------------------------------------------------------------- LLM remot


@pytest.mark.parametrize("name", ["openai_compatible", "anthropic"])
def test_remote_providers_are_blocked_by_default_and_allowed_only_by_env(name, monkeypatch, settings_env):
    class Fake(RulesProvider):
        pass

    Fake.name = name
    monkeypatch.setattr(service, "select_provider", lambda _s: ProviderSelection(Fake(), name))
    provider, note = service._choose_provider(settings_env)
    assert provider.name == "rules" and "remot" in note

    monkeypatch.setenv("VALIDATOR_ALLOW_REMOTE_LLM", "true")
    allowed = Settings()                                                                   # es llegeix de l'entorn (nom i parseig)
    assert allowed.validator_allow_remote_llm is True
    provider, note = service._choose_provider(allowed)
    assert provider.name == name and note is None


@pytest.mark.parametrize(("base_url", "remote"), [
    (None, False), ("http://localhost:11434", False), ("http://127.0.0.1:11434", False), ("http://[::1]:11434", False),
    ("http://gpu.exemple.cat:11434", True), ("https://192.168.1.50:11434", True),
])
def test_ollama_is_local_only_when_the_base_url_is_loopback(base_url, remote):
    s = Settings(llm_base_url=base_url, validator_allow_remote_llm=False)
    assert service._is_remote("ollama", s) is remote
    assert service._is_remote("rules", s) is False


def test_remote_ollama_falls_back_to_rules_with_a_visible_note(db, settings_env, monkeypatch):
    class Fake(RulesProvider):
        name = "ollama"

    monkeypatch.setattr(service, "select_provider", lambda _s: ProviderSelection(Fake(), "ollama"))
    settings_env.llm_base_url = "http://gpu.exemple.cat:11434"
    r = validate_article_url(db, ARTICLE, settings=settings_env)
    assert r.provider == "rules" and "remot" in (r.provider_note or "") and not r.ai_assisted


# ----------------------------------------------------------------------------- límits de les afirmacions i registre d'IA


def test_overlong_claims_are_not_stored(db):
    runon = "Segons l'INE, l'atur a Espanya és del 14% el tercer trimestre del 2026 " + "i molt més " * 40            # sense puntuació: > 300
    assert len(runon) > service.MAX_CLAIM_CHARS
    r = validate_article_text(db, "Titular", runon + ". Crec que això és molt greu.")
    assert r.claims == [] and r.counts.get("discarded") == 1 and r.counts["check_worthy"] == 0
    assert all(len(c.text) <= service.MAX_CLAIM_CHARS for c in db.exec(select(Claim)).all())


def test_ai_decision_log_keeps_no_third_party_sentences(db):
    before = db.exec(select(func.max(AIDecisionLog.id))).one() or 0           # el bootstrap ja registra decisions dels titulars (fase 1)
    r = validate_article_url(db, ARTICLE)
    rows = db.exec(select(AIDecisionLog).where(AIDecisionLog.id > before)).all()
    assert rows and {x.task for x in rows} >= {"classify_claims", "extract_slots"}
    assert all(x.input_text.startswith("[redactat") and "sha256:" in x.input_text for x in rows)
    kept = [c.text for c in r.claims]
    assert not any(k in x.input_text or k in str(x.output) for x in rows for k in kept)
    extract = next(x for x in rows if x.task == "extract_slots")
    assert extract.output                                                                  # la sortida estructurada es conserva (traçabilitat)


def test_report_is_ai_assisted_when_an_llm_classified_even_discarded_sentences(db, monkeypatch):
    class FakeLlm(RulesProvider):
        name = "ollama"

        def classify_claims(self, text):
            out = super().classify_claims(text)
            for c in out:
                if not c.check_worthy:
                    c.engine = "llm"                                                        # només les opinions les ha classificat el «LLM»
            return out

    monkeypatch.setattr(service, "select_provider", lambda _s: ProviderSelection(FakeLlm(), "ollama"))
    r = validate_article_text(db, "Titular", CLAIM + " Crec que el Govern ho fa fatal.")
    assert r.claims and all(c.engine == "rules" and not c.ai_assisted for c in r.claims)
    assert r.ai_assisted is True and any(label.startswith("Assistit per IA") for label in r.labels)
    assert db.exec(select(ValidationRun)).one().ai_assisted is True
