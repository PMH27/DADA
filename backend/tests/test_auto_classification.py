"""Classificació automàtica de mitjans (ADR 0016): audiència del CEO, IA local sobre titulars, regles de publicació i avisos."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session, select

from dada.core.bootstrap import bootstrap
from dada.core.db import get_engine
from dada.domain.models import Outlet, OutletAutoClassification, OutletFramingScore
from dada.modules.press import audience
from dada.modules.press import auto_classification as A
from dada.modules.press.analysis import Snapshot

CFG = {
    "min_n": 2, "scale": 1.2,
    "columns": {"ideol": "IDEOL", "nacional": "ESPCAT", "weight": "W", "year": "ANY", "media": ["DIARI", "TV"]},
    "outlets": {"ara": ["Ara"], "el-mundo": ["El Mundo"], "3cat": ["TV3"]},
}


@pytest.fixture
def db(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        yield s


def test_audience_aggregate_weights_years_and_counts_each_person_once():
    rows = [
        {"ANY": "2025", "W": "1", "IDEOL": "2", "ESPCAT": "9", "DIARI": "Ara", "TV": "TV3"},
        {"ANY": "2025", "W": "1,0", "IDEOL": "4", "ESPCAT": "7", "DIARI": "Ara", "TV": ""},
        {"ANY": "2026", "W": "2", "IDEOL": "8", "ESPCAT": "2", "DIARI": "El Mundo", "TV": "TV3"},
        {"ANY": "2026", "W": "1", "IDEOL": "99", "ESPCAT": "98", "DIARI": "El Mundo", "TV": ""},  # «no sap» (fora d'escala)
        {"ANY": "2019", "W": "1", "IDEOL": "0", "ESPCAT": "0", "DIARI": "Ara", "TV": ""},          # massa antiga
    ]
    snap = audience.aggregate(rows, CFG, min_year=2024)
    assert snap["baseline"]["respostes"] == 4 and snap["years"] == [2025, 2026]
    assert snap["outlets"]["ara"] == {"n": 2, "ideol": 3.0, "esp_cat": 8.0}
    assert snap["outlets"]["el-mundo"]["n"] == 2 and snap["outlets"]["el-mundo"]["ideol"] == 8.0  # la resposta 99 no compta
    assert snap["baseline"]["ideol"] == pytest.approx((2 + 4 + 16) / 4)
    v = audience.axis_value(snap, "ara", "esquerra_dreta", CFG)
    assert v["value"] == -3 and v["n"] == 2  # (3 − 5,5) × 1,2 = −3
    assert audience.axis_value(snap, "ara", "nacional", CFG)["value"] == 3
    assert audience.axis_value(snap, "3cat", "nacional", {**CFG, "min_n": 5}) is None  # massa poques respostes


def test_real_ceo_snapshot_gives_sensible_values(settings_env):
    snap, origin = audience.snapshot(settings_env)
    cfg = audience.load_audience_config(settings_env.config_dir)
    assert "CEO" in origin and snap["baseline"]["respostes"] == 16000
    assert audience.axis_value(snap, "vilaweb", "nacional", cfg)["value"] == 3
    assert audience.axis_value(snap, "eldiario", "esquerra_dreta", cfg)["value"] == -2
    assert audience.axis_value(snap, "el-mundo", "nacional", cfg)["value"] == -1
    assert audience.axis_value(snap, "publico", "esquerra_dreta", cfg) is None  # 25 respostes < 30
    assert audience.axis_value(snap, "okdiario", "esquerra_dreta", cfg) is None  # no surt a l'enquesta


def _row(db, slug, axis):
    return db.exec(select(OutletAutoClassification).where(
        OutletAutoClassification.outlet_slug == slug, OutletAutoClassification.axis == axis)).one()


def _framing(db, slug, axis, value, topics=12):
    for cid in range(topics):
        db.add(OutletFramingScore(outlet_slug=slug, cluster_id=1000 + cid, axis=axis, value=value, evidence="x", model="m"))
    db.commit()


def test_publication_rules_first_publish_hold_on_change_and_accept(db):
    A.compute(db)
    mundo = _row(db, "el-mundo", "esquerra_dreta")  # audiència +1 i Wikidata +2 → coincideixen
    assert mundo.status == "publicat" and mundo.published_value == 1 and set(mundo.sources) == {"audiencia", "wikidata"}
    ara = _row(db, "ara", "nacional")  # només audiència
    assert ara.status == "sense_dades" and ara.published_value is None and "Només hi ha 1 font" in ara.alert

    _framing(db, "ara", "nacional", 1)  # la IA local hi suma una font: 1 × 2 = +2, coincideix amb l'audiència (+2)
    A.compute(db)
    ara = _row(db, "ara", "nacional")
    assert ara.status == "publicat" and ara.published_value == 2 and ara.sources["ia"]["topics"] == 12

    db.exec(OutletFramingScore.__table__.delete())
    _framing(db, "el-mundo", "esquerra_dreta", 1)  # IA +2: el càlcul passa de +1 a +2 → es reté
    A.compute(db)
    mundo = _row(db, "el-mundo", "esquerra_dreta")
    assert mundo.computed_value == 2 and mundo.published_value == 1 and mundo.status == "retingut" and "confirmis" in mundo.alert
    assert A.accept(db, "el-mundo", "esquerra_dreta").published_value == 2


def test_disagreeing_sources_are_held_with_an_alert(db):
    _framing(db, "el-mundo", "esquerra_dreta", -2)  # IA −3 contra audiència +1 i Wikidata +2
    A.compute(db)
    row = _row(db, "el-mundo", "esquerra_dreta")
    assert row.status == "sense_dades" and row.published_value is None and "no coincideixen" in row.alert


def test_coverage_uses_published_automatic_value(db):
    outlet = db.exec(select(Outlet).where(Outlet.slug == "el-mundo")).one()
    human = outlet.spectrum["esquerra_dreta"]["valor"]
    assert A.effective_value(outlet, "esquerra_dreta", {}) == human
    A.compute(db)
    published = A.published_map(db)
    assert A.effective_value(outlet, "esquerra_dreta", published) == published[("el-mundo", "esquerra_dreta")]
    snap = Snapshot(db)
    assert snap.bands_by_outlet  # la cobertura es calcula amb els valors efectius sense errors


def test_api_lists_and_admin_endpoints(client):
    A_list = client.get("/api/outlet-classification").json()
    assert "classificació automàtica" in A_list["notice"]
    assert client.post("/api/admin/outlet-classification/recompute").status_code == 200  # local sense token: permès
    items = client.get("/api/outlet-classification").json()["items"]
    assert len(items) == 40 and any(i["status"] == "publicat" for i in items)
    assert client.post("/api/admin/outlet-classification/okdiario/nacional/accept").status_code in (200, 409)
    assert client.post("/api/admin/outlet-classification/no-existeix/nacional/accept").status_code == 409


def test_schedule_framing_only_with_worker_and_three_outlets(db, monkeypatch):
    from dada.core import config as config_mod
    from dada.domain.models import AIJob

    assert A.schedule_framing(db) == 0  # sense WORKER_TOKEN no s'encua res
    monkeypatch.setenv("WORKER_TOKEN", "w" * 32)
    config_mod.get_settings.cache_clear()
    queued = A.schedule_framing(db, now=datetime.now(UTC) + timedelta(hours=1))
    jobs = db.exec(select(AIJob)).all()
    assert (queued == 0 and not jobs) or (jobs[0].kind == "outlet_framing" and len(jobs[0].payload["items"]) == queued)
    if jobs:
        heads = next(iter(jobs[0].payload["private"].values()))["headlines"]
        assert len(heads) >= 3 and all(h["outlet"].startswith("M") for h in heads)  # codis neutres, no noms de mitjans
