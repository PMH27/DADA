"""Cercador (ADR 0018), tasca 2: IA en segon pla (Groq gratuït o el treballador amb Ollama), validació i pressupost."""

import json
import re

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from dada.ai import angle as AG
from dada.core import config as config_mod
from dada.core.bootstrap import bootstrap
from dada.core.db import get_engine
from dada.domain.models import AIDecisionLog, AIJob, Article, ArticleAngle, Outlet
from dada.modules.search import scheduler as SC
from dada.modules.search.ai_engine import GroqEngine

URL = "https://api.groq.com/openai/v1/chat/completions"
LINE = re.compile(r"^\[(A\d+) · (M\d+)\] (.*)$", re.M)


@pytest.fixture
def db(settings_env, monkeypatch):
    monkeypatch.setenv("ANGLE_AI_API_KEY", "gsk_" + "x" * 40)
    monkeypatch.setenv("ANGLE_AI_MODEL", "model-de-prova")
    config_mod.get_settings.cache_clear()
    bootstrap()
    with Session(get_engine()) as s:
        for row in s.exec(select(ArticleAngle).where(ArticleAngle.engine == "demo")).all():
            row.engine, row.esquerra_dreta, row.nacional, row.evidence = "rules", None, None, ""  # tot pendent d'IA
            s.add(row)
        s.commit()
        yield s


def answer(user: str, *, quote: str = "title", bad_id: bool = False) -> dict:
    items = []
    for code, _m, title in LINE.findall(user):
        ev = " ".join(title.split()[:4]) if quote == "title" else "una frase que no hi és"
        items.append({"id": "A999" if bad_id else code, "angles": ["economic"], "esquerra_dreta": 1, "nacional": -1, "evidence": ev})
    return {"items": items}


def groq_reply(payload: dict) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})


def scored(db) -> list[ArticleAngle]:
    return db.exec(select(ArticleAngle).where(ArticleAngle.engine == "groq")).all()


def test_batch_hides_outlet_names_and_validates_literal_quotes(db):
    pairs = db.exec(select(Article, Outlet).join(Outlet, Outlet.id == Article.outlet_id).limit(5)).all()
    user, private = AG.build_batch(pairs)
    labels = re.findall(r"^\[([^\]]*)\]", user, re.M)
    assert len(private) == 5 and len(labels) == 5 and all(re.fullmatch(r"A\d+ · M\d+", lab) for lab in labels)
    raw = answer(user)
    raw["items"][1]["evidence"] = "frase inventada"
    raw["items"][2]["angles"] = ["inventat"]
    raw["items"][3]["esquerra_dreta"] = 7
    out = AG.validate(raw, private)
    first, second = out[private["A1"]["article_id"]], out[private["A2"]["article_id"]]
    assert first.esquerra_dreta == 1 and first.evidence
    assert second.esquerra_dreta is None and second.nacional is None and second.evidence == "" and second.angles == ["economic"]
    assert out[private["A3"]["article_id"]].angles == ["indeterminat"]  # angle fora de llista: sense angle clar
    assert out[private["A4"]["article_id"]].esquerra_dreta == 3  # fora d'escala: s'ajusta a +3


@respx.mock
def test_pass_scores_batches_and_logs(db):
    route = respx.post(URL).mock(side_effect=lambda req: groq_reply(answer(json.loads(req.content)["messages"][1]["content"])))
    res = SC.run_angle_pass(db)
    assert route.called and res["batches"] >= 1 and res["scored"] > 0 and res["stopped"] is None
    rows = scored(db)
    assert rows and all(r.model == "model-de-prova" and r.prompt_version == AG.PROMPT_VERSION and r.esquerra_dreta == 1 for r in rows)
    logs = db.exec(select(AIDecisionLog).where(AIDecisionLog.task == "article_angle")).all()
    assert len(logs) == res["batches"] and all(log.provider == "groq" for log in logs)
    sent = json.loads(route.calls[0].request.content)
    assert sent["response_format"] == {"type": "json_object"} and sent["temperature"] == 0
    labels = re.findall(r"^\[([^\]]*)\]", sent["messages"][1]["content"], re.M)
    assert labels and all(re.fullmatch(r"A\d+ · M\d+", lab) for lab in labels)  # només codis neutres, cap nom de mitjà


@respx.mock
def test_broken_answers_retry_at_most_three_times(db, monkeypatch):
    monkeypatch.setenv("ANGLE_AI_DAILY_REQUESTS", "1000")
    monkeypatch.setenv("ANGLE_AI_PER_MINUTE", "1000")
    config_mod.get_settings.cache_clear()
    respx.post(URL).mock(return_value=httpx.Response(200, json={"choices": [{"message": {"content": "no és json"}}]}))
    for _ in range(4):
        SC.run_angle_pass(db)
    rows = db.exec(select(ArticleAngle)).all()
    assert all(r.engine == "rules" for r in rows) and max(r.attempts for r in rows) == 3
    assert SC.run_angle_pass(db)["batches"] == 0  # a la 3a fallada ja no es torna a triar


@respx.mock
def test_unknown_ids_are_discarded(db):
    respx.post(URL).mock(side_effect=lambda req: groq_reply(answer(json.loads(req.content)["messages"][1]["content"], bad_id=True)))
    res = SC.run_angle_pass(db)
    assert res["scored"] == 0 and res["discarded"] > 0 and not scored(db)


@respx.mock
def test_rate_limit_stops_the_pass(db):
    respx.post(URL).mock(return_value=httpx.Response(429, headers={"Retry-After": "30"}))
    res = SC.run_angle_pass(db)
    assert res["stopped"] == "rate" and res["scored"] == 0


@respx.mock
def test_daily_budget_is_respected(db, monkeypatch):
    monkeypatch.setenv("ANGLE_AI_DAILY_REQUESTS", "1")
    config_mod.get_settings.cache_clear()
    route = respx.post(URL).mock(side_effect=lambda req: groq_reply(answer(json.loads(req.content)["messages"][1]["content"])))
    SC.run_angle_pass(db)  # només agafa els titulars que caben en el pressupost: un lot
    assert route.call_count == 1 and SC.requests_today(db) == 1
    again = SC.run_angle_pass(db)
    assert again["batches"] == 0 and again["stopped"] == "budget" and route.call_count == 1  # el pressupost del dia s'ha acabat


@respx.mock
def test_recent_headlines_go_first(db, monkeypatch):
    monkeypatch.setenv("ANGLE_AI_DAILY_REQUESTS", "1")
    monkeypatch.setenv("ANGLE_AI_BATCH", "3")
    config_mod.get_settings.cache_clear()
    respx.post(URL).mock(side_effect=lambda req: groq_reply(answer(json.loads(req.content)["messages"][1]["content"])))
    SC.run_angle_pass(db)
    newest = max(a.published_at for a in db.exec(select(Article)).all())
    done = [db.get(Article, r.article_id) for r in scored(db)]
    assert done and any(a.published_at == newest for a in done)


def test_without_groq_goes_to_the_local_worker(settings_env, monkeypatch):
    monkeypatch.setenv("WORKER_TOKEN", "w" * 32)
    config_mod.get_settings.cache_clear()
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c, Session(get_engine()) as s:
        for job in s.exec(select(AIJob)).all():
            s.delete(job)
        for row in s.exec(select(ArticleAngle)).all():
            row.engine = "rules"
            s.add(row)
        s.commit()
        res = SC.run_angle_pass(s)
        assert res["queued_local"] > 0 and res["batches"] == 0
        assert SC.run_angle_pass(s)["queued_local"] == 0  # no es tornen a encuar els mateixos titulars
        W = {"Authorization": "Bearer " + "w" * 32}
        job = c.post("/api/ai/worker/claim", headers=W).json()
        assert job["kind"] == "article_angle" and "private" not in job
        outputs = [{"id": it["id"], "output": answer(it["user"])} for it in job["items"]]
        assert c.post(f"/api/ai/worker/jobs/{job['id']}/result", headers=W, json={"model": "qwen3:4b-instruct", "items": outputs}).status_code == 200
        s.expire_all()
        assert s.exec(select(ArticleAngle).where(ArticleAngle.engine == "ollama")).all()


def test_nothing_without_any_engine(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        assert SC.run_angle_pass(s) == {"batches": 0, "scored": 0, "discarded": 0, "stopped": None, "queued_local": 0}
    assert GroqEngine(settings_env).available is False


def test_local_queue_is_capped_while_the_computer_is_off(settings_env, monkeypatch):
    """Amb l'ordinador apagat, la cua no creix sense límit (i no endarrereix les feines del validador)."""
    monkeypatch.setenv("WORKER_TOKEN", "w" * 32)
    monkeypatch.setenv("ANGLE_AI_BATCH", "2")
    config_mod.get_settings.cache_clear()
    bootstrap()
    with Session(get_engine()) as s:
        for job in s.exec(select(AIJob)).all():
            s.delete(job)
        for row in s.exec(select(ArticleAngle)).all():
            row.engine = "rules"
            s.add(row)
        s.commit()
        for _ in range(6):
            SC.run_angle_pass(s)
        assert len(s.exec(select(AIJob).where(AIJob.kind == "article_angle")).all()) == SC.MAX_LOCAL_JOBS == 2


@respx.mock
def test_reasoning_effort_is_sent_only_when_configured(settings_env, monkeypatch):
    """Models que «pensen» (p. ex. openai/gpt-oss-120b): amb esforç baix gasten molts menys tokens del límit gratuït."""
    monkeypatch.setenv("ANGLE_AI_API_KEY", "gsk_" + "x" * 40)
    monkeypatch.setenv("ANGLE_AI_MODEL", "openai/gpt-oss-120b")
    config_mod.get_settings.cache_clear()
    route = respx.post(URL).mock(return_value=groq_reply({"items": []}))
    GroqEngine(config_mod.get_settings()).complete_json("s", "u")
    assert "reasoning_effort" not in json.loads(route.calls[0].request.content)
    monkeypatch.setenv("ANGLE_AI_REASONING_EFFORT", "low")
    config_mod.get_settings.cache_clear()
    GroqEngine(config_mod.get_settings()).complete_json("s", "u")
    assert json.loads(route.calls[1].request.content)["reasoning_effort"] == "low"


def test_batches_pack_several_small_topics_together():
    """Amb dades reals la majoria de temes tenen 1–2 titulars: cada petició s'ha d'omplir fins a la mida del lot."""
    from types import SimpleNamespace as NS

    o = NS(id=1)
    arts = [NS(id=i, cluster_id=i // 2 if i < 6 else None) for i in range(10)]  # temes {0,1},{2,3},{4,5} i 4 sense tema
    batches = SC.make_batches([(a, o) for a in arts], 4)
    assert [len(b) for b in batches] == [4, 4, 2]
    for cid in (0, 1, 2):  # els titulars d'un mateix tema van al mateix lot
        assert len({n for n, b in enumerate(batches) for a, _ in b if a.cluster_id == cid}) == 1
    big = [NS(id=i, cluster_id=7) for i in range(6)]
    assert [len(b) for b in SC.make_batches([(a, o) for a in big], 4)] == [4, 2]  # un tema més gran que el lot es parteix


def test_angle_names_with_accents_or_labels_are_accepted(db):
    """Els models sovint escriuen «econòmic», «Polític / partidista» o «humà»: són el mateix angle."""
    from collections import Counter

    pairs = db.exec(select(Article, Outlet).join(Outlet, Outlet.id == Article.outlet_id).limit(4)).all()
    user, private = AG.build_batch(pairs)
    raw = answer(user)
    raw["items"][0]["angles"] = ["Econòmic"]
    raw["items"][1]["angles"] = ["Polític / partidista", "humà"]
    raw["items"][2]["angles"] = ["Seguretat / ordre públic"]
    raw["items"][3]["angles"] = ["astrologia"]
    reasons = Counter()
    out = AG.validate(raw, private, reasons)
    ids = [private[f"A{n}"]["article_id"] for n in range(1, 5)]
    assert out[ids[0]].angles == ["economic"] and out[ids[1]].angles == ["politic", "huma"] and out[ids[2]].angles == ["seguretat"]
    assert out[ids[3]].angles == ["indeterminat"] and reasons["angle_indeterminat"] == 1


def test_lenient_schema_and_off_list_topics(db):
    """Esports o cultura no encaixen en cap angle: «indeterminat» amb eixos; camps buits o en text s'arreglen; la resta es compta."""
    from collections import Counter

    pairs = db.exec(select(Article, Outlet).join(Outlet, Outlet.id == Article.outlet_id).limit(5)).all()
    user, private = AG.build_batch(pairs)
    raw = answer(user)
    raw["items"][0]["angles"] = ["esportiu"]                                     # fora de llista → indeterminat
    raw["items"][1].update({"esquerra_dreta": None, "nacional": "1", "evidence": None, "angles": "economic"})
    raw["items"][2].update({"esquerra_dreta": 5, "nacional": -4.0})              # fora d'escala → s'ajusta a ±3
    raw["items"][3]["esquerra_dreta"] = "molt"                                   # no és un número → es descarta
    reasons = Counter()
    out = AG.validate(raw, private, reasons)
    ids = [private[f"A{n}"]["article_id"] for n in range(1, 6)]
    assert out[ids[0]].angles == ["indeterminat"] and out[ids[0]].esquerra_dreta == 1
    assert out[ids[1]].angles == ["economic"] and out[ids[1]].esquerra_dreta is None  # sense cita i no neutral: sense eixos
    assert (out[ids[2]].esquerra_dreta, out[ids[2]].nacional) == (3, -3)
    assert ids[3] not in out and reasons["esquema:esquerra_dreta"] == 1 and reasons["angle_indeterminat"] == 1
    assert AG.PROMPT_VERSION == "angle-v2" and "indeterminat" in AG.SYSTEM_PROMPT
