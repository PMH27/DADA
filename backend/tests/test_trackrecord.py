import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlmodel import Session, func, select

from dada.core.bootstrap import bootstrap
from dada.core.db import get_engine
from dada.domain.models import Actor, AIDecisionLog, Contradiction, Statement
from dada.modules.trackrecord.service import _fts_query, _fts_terms, detect_contradictions
from dada.modules.trackrecord.votes import JsonFileVotesAdapter, VoteRecord, import_votes


def test_demo_has_actors_statements_votes_and_pending_contradictions(client):
    actors = {a["slug"]: a for a in client.get("/api/actors").json()}
    assert len(actors) == 5 and all(a["is_synthetic"] for a in actors.values())
    assert all(a["votes"] == 1 and a["statements"] >= 2 for a in actors.values())
    cons = client.get("/api/contradictions").json()
    assert len(cons) >= 5
    assert {c["status"] for c in cons} == {"pendent_revisio"}               # res no es dona per confirmat automàticament
    assert all("pendent de revisió humana" in c["notice"] for c in cons)
    assert all(c["earlier"]["said_at"] < c["later"]["said_at"] for c in cons)


def test_expected_contradictions_are_found(client):
    pairs = {(c["actor_slug"], c["earlier"]["kind"], c["later"]["kind"]) for c in client.get("/api/contradictions").json()}
    assert ("marta-vidal-demo", "statement", "statement") in pairs         # atur: «gran problema» -> «ha baixat, no cal tocar-la»
    assert ("pere-casals-demo", "statement", "statement") in pairs         # finançament just -> injust
    assert ("joan-serra-demo", "statement", "vote") in pairs               # topall solució -> vot en contra
    assert ("laura-pons-demo", "statement", "statement") in pairs


def test_unrelated_statements_are_not_flagged(client):
    cons = client.get("/api/contradictions").json()
    texts = {c["earlier"]["text"] for c in cons} | {c["later"]["text"] for c in cons}
    assert "Cal més policia als barris." not in texts and "Destinarem més recursos a l'atenció primària." not in texts


def test_detection_is_idempotent_and_never_overwrites_reviews(client):
    cons = client.get("/api/contradictions").json()
    first = cons[0]
    r = client.patch(f"/api/contradictions/{first['id']}", json={"status": "confirmada", "reviewer": "Revisora", "note": "Confirmat"})
    assert r.status_code == 200 and r.json()["status"] == "confirmada" and r.json()["reviewer"] == "Revisora"
    assert r.json()["reviewed_at"] is not None

    stats = client.post("/api/trackrecord/detect").json()
    assert stats["new"] == 0 and stats["existing"] >= len(cons)
    again = {c["id"]: c for c in client.get("/api/contradictions").json()}
    assert len(again) == len(cons) and again[first["id"]]["status"] == "confirmada" and again[first["id"]]["note"] == "Confirmat"

    back = client.patch(f"/api/contradictions/{first['id']}", json={"status": "pendent_revisio"}).json()
    assert back["status"] == "pendent_revisio" and back["reviewer"] is None and back["reviewed_at"] is None
    assert client.get("/api/contradictions", params={"status": "descartada"}).json() == []


def test_review_validation(client):
    assert client.patch("/api/contradictions/999999", json={"status": "confirmada"}).status_code == 404
    cid = client.get("/api/contradictions").json()[0]["id"]
    assert client.patch(f"/api/contradictions/{cid}", json={"status": "segur"}).status_code == 422


def test_actor_detail_timeline_is_chronological_and_has_summary(client):
    d = client.get("/api/actors/joan-serra-demo").json()
    dates = [s["said_at"] for s in d["timeline"]]
    assert dates == sorted(dates, reverse=True) and d["actor"]["pending"] == len(
        [c for c in d["contradictions"] if c["status"] == "pendent_revisio"]
    )
    assert {s["kind"] for s in d["timeline"]} == {"statement", "vote"}
    vote = next(s for s in d["timeline"] if s["kind"] == "vote")
    assert vote["vote"] == "en_contra" and vote["source"] == "fixture" and vote["text"].startswith("Ha votat en contra")
    assert client.get("/api/actors/ningu").status_code == 404


def test_fts5_search_ignores_accents_case_and_supports_prefix(client):
    hits = client.get("/api/statements/search", params={"q": "LLOGUERS"}).json()
    assert len(hits) == 4 and all("[[lloguers]]" in h["snippet"].lower() for h in hits)
    assert {h["actor_slug"] for h in hits} == {"joan-serra-demo", "marta-vidal-demo"}
    assert len(client.get("/api/statements/search", params={"q": "finançam"}).json()) >= 4          # prefix
    assert len(client.get("/api/statements/search", params={"q": "finançament", "actor": "pere-casals-demo"}).json()) == 3
    assert client.get("/api/statements/search", params={"q": "zzzinexistent"}).json() == []
    assert client.get("/api/statements/search", params={"q": "x"}).status_code == 422
    # intents d'injecció a la consulta FTS: es neutralitzen (només paraules)
    assert client.get("/api/statements/search", params={"q": '" OR 1=1 --'}).status_code == 200


def test_fts_index_follows_inserts_updates_and_deletes(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        actor = s.exec(select(Actor)).first()
        st = Statement(actor_id=actor.id, text="Proposta sobre la xarxa ferroviària", said_at=datetime.now(UTC), topic="rodalies")
        s.add(st)
        s.commit()
        q = lambda w: s.execute(text("SELECT count(*) FROM statement_fts WHERE statement_fts MATCH :w"), {"w": w}).scalar()  # noqa: E731
        assert q("ferroviaria") == 1                                    # sense accents
        st.text = "Proposta sobre el transport públic"
        s.add(st)
        s.commit()
        assert q("ferroviaria") == 0 and q("transport") == 1
        s.delete(st)
        s.commit()
        assert q("transport") == 0


def test_fts_query_building_is_safe():
    assert _fts_terms("L'atur ha baixat gràcies a la reforma laboral") == ["atur", "baixat", "gracies", "reforma", "laboral"]
    assert _fts_query(["atur", "reforma"], "OR", False) == '"atur" OR "reforma"'
    assert _fts_query(["atur"], "AND", True) == '"atur"*'
    assert _fts_terms('") OR (1=1 --') == []


def test_detection_audits_each_stance_decision(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        n = s.exec(select(func.count()).select_from(AIDecisionLog).where(AIDecisionLog.task == "stance")).one()
        assert n >= s.exec(select(func.count()).select_from(Contradiction)).one() > 0


# ----------------------------------------------------------------------------- importador de votacions


def test_json_vote_import_validates_and_deduplicates(settings_env, tmp_path):
    bootstrap()
    f = tmp_path / "v.json"
    f.write_text(json.dumps({"votes": [
        {"actor": "anna-ribas-demo", "title": "la llei de mobilitat", "vote": "abstencio", "date": "2026-03-01T10:00:00", "topic": "rodalies", "session_ref": "X1"},
        {"actor": "anna-ribas-demo", "title": "la llei de mobilitat", "vote": "abstencio", "date": "2026-03-01T10:00:00", "topic": "rodalies"},
        {"actor": "ningu", "title": "una cosa", "vote": "a_favor"},
    ]}), encoding="utf-8")
    with Session(get_engine()) as s:
        stats = import_votes(s, JsonFileVotesAdapter(f))
        assert stats == {"imported": 1, "duplicates": 1, "unknown_actor": 1}
        v = s.exec(select(Statement).where(Statement.vote == "abstencio")).one()
        assert v.text == "S'ha abstingut en la votació: la llei de mobilitat" and v.source == "json_import" and not v.is_synthetic
        assert import_votes(s, JsonFileVotesAdapter(f))["imported"] == 0


def test_vote_record_rejects_bad_data():
    with pytest.raises(ValueError):
        VoteRecord(actor="a", title="títol", vote="potser")
    with pytest.raises(ValueError):
        VoteRecord(actor="a", title="x", vote="a_favor")


def test_contradiction_pair_is_unique(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        c = s.exec(select(Contradiction)).first()
        s.add(Contradiction(actor_id=c.actor_id, statement_a_id=c.statement_a_id, statement_b_id=c.statement_b_id))
        with pytest.raises(Exception):  # noqa: B017, PT011 - IntegrityError
            s.commit()
        s.rollback()
        assert detect_contradictions(s)["new"] == 0
