"""IA local (ADR 0017): feines per a l'ordinador, validació anti-al·lucinació, regla «només rebaixa» i privacitat."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from dada.ai import context as ctx
from dada.ai import framing_local as fr
from dada.ai import local_jobs as L
from dada.core import config as config_mod
from dada.core.db import get_engine
from dada.domain.models import AIDecisionLog, AIJob, OutletFramingScore

W = {"Authorization": "Bearer " + "w" * 32}
H = {"X-DADA-Client": "validator"}
TRUE_CLAIM = "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026."
TEXT = f"Marta Vidal: {TRUE_CLAIM} I és gràcies a la nostra reforma laboral, que ha creat tota l'ocupació."


@pytest.fixture
def local(settings_env, monkeypatch):
    monkeypatch.setenv("WORKER_TOKEN", "w" * 32)
    config_mod.get_settings.cache_clear()
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c:
        with Session(get_engine()) as s:  # en arrencar, la demo ja encua l'enfocament dels temes: es comença amb la cua buida
            for job in s.exec(select(AIJob)).all():
                s.delete(job)
            s.commit()
        yield c


def good(**kw):
    return {"claim_type": "causal", "tone": "assertiu", "nuance": "veritat_a_mitges", "reason": "causalitat_no_provada",
            "evidence_quote": "gràcies a la nostra reforma laboral", "confidence": 0.8, **kw}


def test_policy_only_downgrades_true_and_needs_literal_quote():
    context = "L'atur és del 10,9 %. I és gràcies a la nostra reforma laboral."
    a, problem = ctx.validate(good(), context)
    assert problem is None and ctx.apply_policy("Verdader", a) == ("Falta context", True)
    for label in ("Enganyós", "Dada imprecisa", "No verificable", "Falta context", None):
        assert ctx.apply_policy(label, a) == (label, False)  # mai no puja ni toca cap altre veredicte
    assert ctx.apply_policy("Verdader", a.model_copy(update={"confidence": 0.5})) == ("Verdader", False)
    invented, problem = ctx.validate(good(evidence_quote="el Govern ha mentit sobre l'atur"), context)
    assert invented.nuance == "cap" and "literal" in problem and ctx.apply_policy("Verdader", invented)[1] is False
    assert ctx.validate({"claim_type": "x"}, context) == (None, "esquema invàlid (5 errors)") or ctx.validate({"claim_type": "x"}, context)[0] is None


def test_validator_enqueues_and_worker_result_downgrades(local):
    rep = local.post("/api/validator/text", json={"title": "Debat", "text": TEXT}, headers=H).json()
    claim = next(c for c in rep["claims"] if c["verdict"] and c["verdict"]["label"] == "Verdader")
    with Session(get_engine()) as s:
        job = s.exec(select(AIJob)).one()
        assert job.kind == "claim_context" and job.ref == f"run:{rep['run_id']}"
        assert "reforma laboral" in job.payload["private"][str(claim["claim_id"])]["context"]
    assert local.post("/api/ai/worker/claim", headers={"Authorization": "Bearer " + "x" * 32}).status_code == 401
    public = local.post("/api/ai/worker/claim", headers=W).json()
    assert "private" not in public and public["schema"] == ctx.SCHEMA and public["prompt_version"] == ctx.PROMPT_VERSION
    assert local.post("/api/ai/worker/claim", headers=W).status_code == 204
    outputs = [{"id": it["id"], "output": good()} for it in public["items"]]
    res = local.post(f"/api/ai/worker/jobs/{public['id']}/result", headers=W, json={"model": "dada-context", "items": outputs})
    assert res.status_code == 200 and res.json()["rebaixades"] >= 1
    report = local.get(f"/api/validator/runs/{rep['run_id']}").json()
    c = next(x for x in report["claims"] if x["claim_id"] == claim["claim_id"])
    assert c["context_ai"]["applied"] and c["context_ai"]["effective_label"] == "Falta context"
    assert c["verdict"]["label"] == "Verdader"  # el veredicte del motor es conserva (auditable)
    assert report["ai_assisted"] is True
    with Session(get_engine()) as s:
        assert s.get(AIJob, public["id"]).payload is None  # text de tercers esborrat en acabar
        logs = s.exec(select(AIDecisionLog).where(AIDecisionLog.provider == L.PROVIDER)).all()
        assert logs and all(log.input_text.startswith("[redactat") for log in logs)
    assert local.post(f"/api/ai/worker/jobs/{public['id']}/result", headers=W, json={"model": "m", "items": []}).status_code == 409


def test_no_jobs_without_worker_token(client):
    client.post("/api/validator/text", json={"title": "x", "text": TEXT}, headers=H)
    with Session(get_engine()) as s:
        assert s.exec(select(AIJob)).all() == []
    assert client.post("/api/ai/worker/claim", headers=W).status_code == 404


def test_framing_job_validation_and_scores(local):
    with Session(get_engine()) as s:
        job = L.enqueue_outlet_framing(s, [{"cluster_id": 7, "headlines": [
            {"slug": "ara", "title": "El Govern blinda la immersió", "summary": "Defensa del model escolar"},
            {"slug": "el-mundo", "title": "El separatismo impone el catalán", "summary": ""},
            {"slug": "el-pais", "title": "El Govern defensa el model escolar", "summary": ""},
        ]}], ref="framing:test")
        heads = job.payload["private"]["7"]["headlines"]
    raw = {"items": [
        {"outlet": "M2", "esquerra_dreta": 2, "nacional": -3, "evidence": "El separatismo impone"},
        {"outlet": "M1", "esquerra_dreta": 0, "nacional": 2, "evidence": "frase inventada que no hi és"},  # descartada
        {"outlet": "M9", "esquerra_dreta": 1, "nacional": 1, "evidence": "x"},                             # mitjà aliè
        {"outlet": "M3", "esquerra_dreta": 0, "nacional": 0, "evidence": ""},
    ]}
    assert [i.outlet for i in fr.validate(raw, heads)] == ["M2", "M3"]
    claimed = local.post("/api/ai/worker/claim", headers=W).json()
    assert claimed["kind"] == "outlet_framing" and "[M1]" in claimed["items"][0]["user"] and "el-mundo" not in claimed["items"][0]["user"] and "[ara]" not in claimed["items"][0]["user"]
    res = local.post(f"/api/ai/worker/jobs/{claimed['id']}/result", headers=W, json={"model": "dada-context", "items": [{"id": "7", "output": raw}]})
    assert res.json() == {"puntuacions": 4}
    with Session(get_engine()) as s:
        rows = s.exec(select(OutletFramingScore)).all()
        assert {(r.outlet_slug, r.axis, r.value) for r in rows} == {
            ("el-mundo", "esquerra_dreta", 2), ("el-mundo", "nacional", -3), ("el-pais", "esquerra_dreta", 0), ("el-pais", "nacional", 0)}


def test_purge_clears_payload_after_24h(settings_env):
    from dada.core.db import run_migrations

    run_migrations()
    with Session(get_engine()) as s:
        s.add(AIJob(id="old", kind="claim_context", payload={"private": {"1": {"context": "x"}}}, created_at=datetime.now(UTC) - timedelta(hours=30)))
        s.add(AIJob(id="new", kind="claim_context", payload={"private": {}}, created_at=datetime.now(UTC)))
        s.commit()
        assert L.purge(s) == {"ai_job_texts": 1, "ai_jobs": 0}
        s.commit()
        old = s.get(AIJob, "old")
        assert old.payload is None and old.status == "failed" and s.get(AIJob, "new").payload == {"private": {}}
