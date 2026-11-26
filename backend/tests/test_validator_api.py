"""API del validador (`/api/validator/*`): seguretat de les peticions, errors tipats, informes, exportació sense el cos i OpenAPI."""

import csv
import io
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, func, select

from dada.core.db import get_engine
from dada.domain.models import Contradiction, TextSegment, ValidationRun

ARTICLE = "https://demo.dada.local/economia/atur-baixa"
PAYWALL = "https://demo.dada.local/economia/nomes-per-a-subscriptors"
BLOCKED = "https://demo.dada.local/economia/bloquejat"
H = {"X-DADA-Client": "validator"}
CONTRADICTION = "possible contradicció — pendent de revisió humana"
VTT_RAW = (
    "0:00 Bona nit i benvinguts al debat d'economia.\n"
    "0:04 Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.\n"
    "0:14 Jo crec que el Govern ho ha fet molt malament.\n"
    "0:27 L'atur a Espanya és del 14% el tercer trimestre del 2026.\n"
)
# frase d'ambientació que NO és una afirmació verificable i que no ha de quedar enlloc
SECRET = "comencem el debat"          # < 40 caràcters: tampoc no entra als candidats del resum extractiu
OPINION = "això va molt malament"


@pytest.fixture
def local(settings_env):
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c:
        yield c


def post(client, path, body, headers=H):
    return client.post(f"/api/validator/{path}", json=body, headers=headers)


def count(model) -> int:
    with Session(get_engine()) as s:
        return s.exec(select(func.count()).select_from(model)).one()


# ----------------------------------------------------------------------------- seguretat


@pytest.mark.parametrize("path,body", [
    ("url", {"url": ARTICLE}), ("text", {"text": "x" * 40}), ("transcript", {"transcript": VTT_RAW}),
])
def test_posts_require_local_host_and_client_header(local, settings_env, path, body):
    from dada.main import create_app

    assert post(local, path, body, headers={}).status_code == 403
    assert post(local, path, body, headers={"X-DADA-Client": "capture"}).status_code == 403   # la clau de la captura no val aquí
    assert post(local, path, body, headers={**H, "Origin": "https://malvat.example"}).status_code == 403
    with TestClient(create_app(), base_url="http://exemple.attacker.test") as rebinding:       # DNS rebinding
        assert post(rebinding, path, body).status_code == 403
    assert count(ValidationRun) == 0


def test_unknown_fields_and_bad_origin_value_are_rejected(local):
    assert post(local, "url", {"url": ARTICLE, "html": "<p>cos</p>"}).status_code == 422
    assert post(local, "transcript", {"transcript": VTT_RAW, "origin": "mock"}).status_code == 422
    assert post(local, "url", {"url": ""}).status_code == 422


# ----------------------------------------------------------------------------- URL


def test_url_article_report_and_get_by_id(local):
    r = post(local, "url", {"url": ARTICLE})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["access"] == "ok" and rep["run_id"] and rep["source_type"] == "article_url" and rep["outlet_name"] == "Diari Demo"
    assert [c["verdict"]["label"] for c in rep["claims"]] == ["Verdader", "Enganyós", "Verdader"]
    v = rep["claims"][0]["verdict"]
    assert v["sources"][0]["human_url"].startswith("https://www.ine.es/") and v["official_value"] == 10.9 and v["sources"][0]["queried_at"]
    assert rep["provider"] == "rules" and rep["ai_assisted"] is False and rep["transcript"] is None
    assert any(c["crossref"] and c["crossref"][0]["label"] == CONTRADICTION for c in rep["claims"])

    saved = local.get(f"/api/validator/runs/{rep['run_id']}")
    assert saved.status_code == 200
    assert saved.json()["claims"] == rep["claims"] and saved.json()["summary"] == rep["summary"]


def test_url_paywall_and_blocked_access_are_reported_not_errors(local):
    pay = post(local, "url", {"url": PAYWALL}).json()
    assert pay["limited"] is True and pay["run_id"] and pay["summary"]["sentences"] == []
    blocked = post(local, "url", {"url": BLOCKED})
    assert blocked.status_code == 200
    b = blocked.json()
    assert b["access"] == "bloquejat" and b["run_id"] is None and b["claims"] == [] and "No s'ha desat res" in b["labels"][0]
    assert count(ValidationRun) == 1                            # només el de pagament


@pytest.mark.parametrize("url", ["http://127.0.0.1/admin", "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "http://[::1]/"])
def test_url_internal_targets_never_produce_a_report(local, url):
    # En demo el fetcher de fixtures no surt a la xarxa (`demo_sense_xarxa`); en live, `check_url` refusa la URL abans de connectar
    # (`url_no_permesa`, cobert a test_validator_fetch.py). En tots dos casos: cap informe, res desat.
    r = post(local, "url", {"url": url})
    assert r.status_code == 200 and r.json()["access"] in {"url_no_permesa", "demo_sense_xarxa"}
    assert r.json()["run_id"] is None and r.json()["claims"] == [] and count(ValidationRun) == 0


def test_url_video_demo_and_unknown(local):
    rep = post(local, "url", {"url": "demo-atur-01"}).json()
    assert rep["source_type"] == "video_transcript" and rep["origin"] == "mock" and rep["video_id"] == "demo-atur-01"
    assert rep["transcript"] and rep["transcript"][0]["timestamp"] == "0:00"
    unknown = post(local, "url", {"url": "https://youtu.be/dQw4w9WgXcQ"}).json()
    assert unknown["access"] == "sense_transcripcio" and unknown["run_id"] is None and "Enganxa o puja la transcripció" in unknown["access_note"]


# ----------------------------------------------------------------------------- text i transcripció


def test_text_endpoint_and_validation_errors(local):
    text = "Segons l'INE, l'atur a Espanya és del 14% el tercer trimestre del 2026. Crec que cal fer més."
    rep = post(local, "text", {"title": "Titular", "text": text}).json()
    assert rep["source_type"] == "pasted_text" and rep["claims"][0]["verdict"]["label"] == "Enganyós"
    assert post(local, "text", {"text": "x" * 400_001}).status_code == 422                   # per sobre del límit de longitud
    assert post(local, "text", {"text": "curt"}).status_code == 422


def test_transcript_with_timestamps_links_and_speaker(local):
    rep = post(local, "transcript", {
        "transcript": VTT_RAW, "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "Debat", "channel": "Canal",
        "speaker_slug": "marta-vidal-demo", "origin": "uploaded",
    }).json()
    assert rep["origin"] == "uploaded" and rep["video_id"] == "dQw4w9WgXcQ" and rep["source_url"] is None
    assert [c["start_s"] for c in rep["claims"]] == [4.0, 27.0]
    assert rep["claims"][0]["watch_url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=4s"
    assert rep["claims"][0]["speaker"]["slug"] == "marta-vidal-demo" and rep["claims"][0]["speaker"]["how"] == "indicat"
    # una línia per cue original (no per tros agrupat), cadascuna amb el seu enllaç al segon exacte
    assert [(x["timestamp"], x["text"]) for x in rep["transcript"]][1] == ("0:04", "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.")
    assert [x["start_s"] for x in rep["transcript"]] == [0.0, 4.0, 14.0, 27.0]
    assert [x["watch_url"] for x in rep["transcript"]][2] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=14s"
    assert rep["transcript"][0]["watch_url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_transcript_errors(local):
    assert post(local, "transcript", {"transcript": VTT_RAW, "speaker_slug": "no-existeix"}).status_code == 422
    assert post(local, "transcript", {"transcript": VTT_RAW, "video_url": "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ"}).status_code == 422
    assert post(local, "transcript", {"transcript": "   \n  "}).status_code == 422
    assert count(ValidationRun) == 0


def test_get_run_404_and_transcript_is_not_served_back(local):
    assert local.get("/api/validator/runs/9999").status_code == 404
    created = post(local, "transcript", {"transcript": VTT_RAW}).json()
    assert created["transcript"] is not None
    assert local.get(f"/api/validator/runs/{created['run_id']}").json()["transcript"] is None


# ----------------------------------------------------------------------------- exportació


def test_export_json_csv_markdown_have_claims_sources_and_seconds_but_no_body(local):
    rep = post(local, "transcript", {
        "transcript": VTT_RAW, "video_url": "https://youtu.be/dQw4w9WgXcQ", "speaker_slug": "marta-vidal-demo",
    }).json()
    rid = rep["run_id"]

    j = local.get(f"/api/validator/runs/{rid}/export?format=json")
    assert j.headers["content-disposition"].endswith(f'validacio-{rid}.json"')
    data = json.loads(j.text)
    assert "transcript" not in data and data["claims"][0]["verdict"]["sources"][0]["queried_at"] and "export_notice" in data

    c = local.get(f"/api/validator/runs/{rid}/export?format=csv")
    assert c.text.startswith("﻿") and c.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(c.text.lstrip("﻿"))))
    assert [r["verdict"] for r in rows] == ["Verdader", "Enganyós"]
    assert rows[0]["start_s"] == "4.0" and rows[0]["timestamp"] == "0:04" and rows[0]["watch_url"].endswith("&t=4s")
    assert rows[0]["official_source"] == "INE" and rows[0]["official_url"].startswith("https://www.ine.es/") and rows[0]["queried_at"]
    assert rows[0]["official_value"] == "10.9" and rows[0]["claim"].startswith("Segons l'INE")

    m = local.get(f"/api/validator/runs/{rid}/export?format=md")
    assert m.headers["content-disposition"].endswith(f'validacio-{rid}.md"') and m.text.startswith("# Informe del validador DADA")
    assert "Resum extractiu per regles (TextRank) — sense IA" in m.text and "[INE (" in m.text and "&t=4s" in m.text

    for body in (j.text, c.text, m.text):
        assert SECRET not in body and OPINION not in body   # ni la salutació ni l'opinió: no són afirmacions verificables ni resum
    assert local.get(f"/api/validator/runs/{rid}/export?format=xml").status_code == 422
    assert local.get("/api/validator/runs/9999/export").status_code == 404


def test_csv_neutralises_formula_injection():
    from dada.modules.validator.export import _safe

    assert _safe('=HYPERLINK("http://x")') == "'=HYPERLINK(\"http://x\")" and _safe("@SUM(1)") == "'@SUM(1)"
    assert _safe("-2+3") == "'-2+3" and _safe("normal") == "normal" and _safe(4.0) == 4.0


# ----------------------------------------------------------------------------- privadesa i contracte


def test_body_is_not_in_the_database_after_api_calls(local, settings_env):
    contradictions = count(Contradiction)
    post(local, "transcript", {"transcript": VTT_RAW})
    post(local, "url", {"url": ARTICLE})
    with Session(get_engine()) as s:
        assert [t for t in s.exec(select(TextSegment.text)).all() if SECRET in t] == []
    conn = sqlite3.connect(settings_env.database_url.removeprefix("sqlite:///"))
    try:
        assert SECRET not in "\n".join(conn.iterdump())
    finally:
        conn.close()
    assert count(Contradiction) == contradictions                 # el validador no en crea mai: ho decideix una persona


def test_examples_and_openapi_contract(local):
    ex = local.get("/api/validator/examples").json()
    assert ex["url"][0]["value"] == ARTICLE and ex["video"][0]["value"] == "demo-atur-01" and ex["transcript"]["video_url"]
    spec = local.get("/openapi.json").json()
    for p in ("/api/validator/url", "/api/validator/text", "/api/validator/transcript", "/api/validator/runs/{run_id}",
              "/api/validator/runs/{run_id}/export"):
        assert p in spec["paths"], p
    props = spec["components"]["schemas"]["ValidationReportOut"]["properties"]
    assert {"claims", "summary", "transcript", "access", "ai_assisted", "labels", "retention_note"} <= set(props)


def test_text_endpoint_rejects_non_http_urls_and_markdown_export_escapes_third_party_text(local):
    body = {"title": "T", "text": "Segons l'INE, l'atur a Espanya és del 14% el tercer trimestre del 2026."}
    assert post(local, "text", {**body, "url": "javascript:alert(1)"}).status_code == 422
    rep = post(local, "text", {**body, "title": "[clic](javascript:alert(1)) <img src=x> *fort*", "url": "https://exemple.cat/a b)"}).json()
    md = local.get(f"/api/validator/runs/{rep['run_id']}/export?format=md").text
    assert "[clic](javascript" not in md and "<img" not in md and r"\[clic\]\(javascript" in md
    assert "<https://exemple.cat/a%20b%29>" in md


def test_csv_neutralises_leading_newline_and_vertical_tab():
    from dada.modules.validator.export import _safe

    assert _safe("\n=1+1") == "'\n=1+1" and _safe("\x0b@x") == "'\x0b@x"
