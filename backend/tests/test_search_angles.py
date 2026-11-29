"""Cercador (ADR 0018), tasca 1: angle de cada titular per regles, anàlisi desada, índex FTS dels titulars i retenció."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlmodel import Session, select

from dada.compliance.retention import run_retention
from dada.core.bootstrap import bootstrap
from dada.core.db import get_engine
from dada.domain.models import Article, ArticleAngle
from dada.modules.search import angles as A


@pytest.fixture
def db(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        yield s


@pytest.fixture
def cfg(settings_env):
    return A.load_angle_config(settings_env.config_dir)


@pytest.mark.parametrize("title,summary,first", [
    ("El preu del lloguer puja un 12 % en un any", "", "economic"),
    ("El Suprem rebutja el recurs de la Generalitat", "", "judicial"),
    ("Els veïns denuncien un nou desnonament al Raval", "Famílies afectades demanen ajuda", "social"),
    ("La Moncloa y la Generalitat pactan el traspaso de Rodalies", "", "institucional"),
    ("La policia deté tres persones per un robatori", "", "seguretat"),
    ("Brussel·les adverteix Espanya pel dèficit", "", "internacional"),
])
def test_classify_angles(cfg, title, summary, first):
    out = A.classify_angles(title, summary, cfg)
    assert out[0] == first and 1 <= len(out) <= 2 and all(a in A.ANGLE_LABELS for a in out)


def test_neutral_text_is_indeterminate(cfg):
    assert A.classify_angles("Avui fa sol", "", cfg) == ["indeterminat"]
    assert set(A.ANGLE_LABELS) == {"economic", "social", "politic", "judicial", "institucional", "identitari", "seguretat",
                                   "internacional", "huma", "indeterminat"}


def test_compute_rule_angles_is_idempotent(db):
    total = len(db.exec(select(Article)).all())
    rows = db.exec(select(ArticleAngle)).all()
    assert len(rows) == total  # el bootstrap ja n'ha fet un per titular
    assert A.compute_rule_angles(db) == 0
    assert all(r.engine in ("rules", "demo") for r in rows)
    assert all(r.esquerra_dreta is None and r.nacional is None for r in rows if r.engine == "rules")


def test_demo_angles_loaded_with_literal_evidence(db):
    demo = db.exec(select(ArticleAngle).where(ArticleAngle.engine == "demo")).all()
    assert len(demo) >= 20
    for r in demo:
        art = db.get(Article, r.article_id)
        assert r.esquerra_dreta is not None and r.nacional is not None
        assert r.evidence and r.evidence.lower() in f"{art.title} {art.summary}".lower()


def test_fts_finds_article_and_follows_retention(db):
    hits = db.exec(text("SELECT rowid FROM article_fts WHERE article_fts MATCH :q"), params={"q": '"lloguer"'}).all()
    assert hits
    art_id = hits[0][0]
    art = db.get(Article, art_id)
    art.published_at = datetime.now(UTC) - timedelta(days=200)
    db.add(art)
    db.commit()
    run_retention(db)
    assert db.get(Article, art_id) is None and db.get(ArticleAngle, art_id) is None
    assert art_id not in [r[0] for r in db.exec(text("SELECT rowid FROM article_fts WHERE article_fts MATCH :q"),
                                                params={"q": '"lloguer"'}).all()]
