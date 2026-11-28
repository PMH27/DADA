import httpx
import respx
from sqlmodel import Session, select

from dada.core.db import get_engine
from dada.domain.models import AIDecisionLog, Claim, Evidence, TextSegment, Verdict


def verify(client, text):
    r = client.post("/api/factcheck/verify", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def labels(report):
    return [c["verdict"]["label"] if c["verdict"] else c["kind"] for c in report["claims"]]


def test_examples_produce_the_documented_verdicts(client):
    expected = {
        "Dada correcta + opinió": ["Verdader", "opinion"],
        "Xifra errònia": ["Enganyós"],
        "Tendència contrària": ["Enganyós"],
        "Falta context (sense període ni territori)": ["Falta context"],
        "Deute públic (Banc d'Espanya)": ["Verdader"],
        "Llei (BOE) en castellà": ["Verdader"],
        "Llei (DOGC) amb data incorrecta": ["Dada imprecisa"],
        "Sense font al catàleg": ["No verificable"],
    }
    for ex in client.get("/api/factcheck/examples").json():
        assert labels(verify(client, ex["text"])) == expected[ex["title"]], ex["title"]


def test_verdict_card_has_citation_value_and_official_link(client):
    rep = verify(client, "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.")
    assert rep["mode"] == "demo" and rep["provider"] == "rules" and rep["language"] == "ca" and "motor de regles" in rep["disclaimer"]
    v = rep["claims"][0]["verdict"]
    assert v["label"] == "Verdader" and v["official_value"] == 10.9 and v["official_period"] == "2026T3" and v["unit"] == "%"
    src = v["sources"][0]
    assert src["source_name"] == "INE" and src["human_url"].startswith("https://www.ine.es/consul/serie.do?s=EPA423474")
    assert src["simulated"] is True                      # les dades de la demo són simulades i s'indica
    assert v["ai_assisted"] is False and not v["needs_review"]
    assert {c["name"] for c in v["checks"]} >= {"període", "valor", "unitat"}
    assert rep["claims"][0]["slots"]["metric"] == "atur"


def test_norm_verdict_cites_real_records(client):
    v = verify(client, "La Ley 12/2023, de 24 de mayo, por el derecho a la vivienda, es una norma estatal.")["claims"][0]["verdict"]
    assert len(v["sources"]) == 1                          # només la norma que decideix el veredicte (no la homònima)
    assert v["sources"][0]["source_name"] == "BOE" and v["sources"][0]["simulated"] is False
    assert v["sources"][0]["human_url"] == "https://www.boe.es/buscar/act.php?id=BOE-A-2023-12203"
    amb = verify(client, "La Ley 12/2023 es una norma muy importante para el país.")["claims"][0]["verdict"]
    assert amb["label"] == "Falta context" and "2 normes" in amb["rationale"]


def test_everything_is_persisted_and_audited(client):
    verify(client, "L'atur a Espanya és del 14% el tercer trimestre del 2026. Crec que cal fer més.")
    with Session(get_engine()) as s:
        claim = s.exec(select(Claim).where(Claim.check_worthy)).one()
        ver = s.exec(select(Verdict).where(Verdict.claim_id == claim.id)).one()
        ev = s.exec(select(Evidence).where(Evidence.claim_id == claim.id)).one()
        assert ver.label == "Enganyós" and ver.details["indicator"] == "atur_espanya" and ver.details["series_points"]
        assert ev.source == "ine" and ev.value == 10.9 and ev.simulated and ev.id == ver.evidence_id
        assert s.exec(select(TextSegment)).one().text.startswith("L'atur")
        tasks = {t.task for t in s.exec(select(AIDecisionLog))}
        assert {"classify_claims", "extract_slots"} <= tasks


def test_claim_detail_and_history(client):
    rep = verify(client, "L'atur a Espanya és del 14% el tercer trimestre del 2026.")
    cid = rep["claims"][0]["claim_id"]
    d = client.get(f"/api/factcheck/claims/{cid}").json()
    assert d["label"] == "Enganyós" and d["evidence"][0]["source"] == "ine" and d["slots"]["value"] == 14.0
    assert d["rules"]["rate"]["exact_abs"] == 0.15 and d["details"]["match"].startswith("Indicador")
    assert [p["period"] for p in d["details"]["series_points"]][-1] == "2026T3"
    hist = client.get("/api/factcheck/claims").json()
    assert hist[0]["claim_id"] == cid and hist[0]["label"] == "Enganyós" and hist[0]["simulated"] is True
    assert client.get("/api/factcheck/claims/99999").status_code == 404


def test_input_validation_and_long_texts(client):
    assert client.post("/api/factcheck/verify", json={"text": "curt"}).status_code == 422
    assert client.post("/api/factcheck/verify", json={"text": "x" * 8001}).status_code == 422
    long_text = "\n\n".join(f"L'atur a Espanya és del {10 + i % 3},9% el tercer trimestre del 2026. " * 10 for i in range(6))
    rep = verify(client, long_text)
    assert rep["segments"] >= 2 and len(rep["claims"]) >= 2


def test_text_without_claims(client):
    rep = verify(client, "Bon dia a tothom, gràcies per venir a aquesta reunió d'avui.")
    assert rep["claims"] == [] or all(c["verdict"] is None for c in rep["claims"])


def test_indicators_endpoint_marks_availability(client):
    inds = {i["id"]: i for i in client.get("/api/factcheck/indicators").json()}
    assert inds["atur_espanya"]["available"] and inds["atur_catalunya"]["available"]   # en demo tot és disponible
    assert inds["atur_catalunya"]["live"] is True  # INE, EPA452504 (abans només demo)


def test_live_mode_source_outage_is_unverifiable_not_a_crash(settings_env, monkeypatch, tmp_path):
    monkeypatch.setenv("DADA_MODE", "live")
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "c2"))
    from dada.core import config as cfg
    from dada.core.db import run_migrations
    from dada.pipeline.service import verify_text

    cfg.get_settings.cache_clear()
    run_migrations()
    with respx.mock:
        respx.get(url__startswith="https://servicios.ine.es").mock(side_effect=httpx.ConnectError("caigut"))
        with Session(get_engine()) as s:
            rep = verify_text(s, "L'atur a Espanya és del 10,9% el tercer trimestre del 2026.")
    v = rep.claims[0].verdict
    assert rep.mode == "live" and v.label == "No verificable" and "No s'ha pogut consultar la font oficial" in v.rationale
    assert v.needs_review
