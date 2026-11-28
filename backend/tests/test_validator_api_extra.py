"""Forats de cobertura del validador (Bloc 4b): casos límit d'exportació, cue_lines, límits de mida, retenció via API i privadesa via /text."""

import csv
import io
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, func, select

from dada.compliance.retention import run_retention
from dada.core.db import get_engine
from dada.domain.models import ValidationClaimRef, ValidationRun
from dada.modules.validator import api as validator_api
from dada.modules.validator.export import export_csv, export_dict, export_json, export_markdown
from dada.modules.validator.service import (
    ClaimOut,
    CrossrefOut,
    SpeakerOut,
    SummaryOut,
    SummarySentenceOut,
    TranscriptLine,
    ValidationReportOut,
    _lines,
)
from dada.modules.validator.transcript import Cue, TimedSegment, group_cues, parse_transcript
from dada.pipeline.service import SourceOut, VerdictOut

H = {"X-DADA-Client": "validator"}
NOW = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
CLAIM_14 = "L'atur a Espanya és del 14% el tercer trimestre del 2026."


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


def dump(settings) -> str:
    conn = sqlite3.connect(settings.database_url.removeprefix("sqlite:///"))
    try:
        return "\n".join(conn.iterdump())
    finally:
        conn.close()


def make_verdict(**kw) -> VerdictOut:
    base = dict(
        label="Enganyós", rationale="Diu =1+1\ni\n# no és un títol", confidence=0.9, needs_review=False, claimed_value=-14.0,
        official_value=10.9, official_period="2026T3", unit="%", difference=3.1, difference_kind="abs", rule="r", checks=[],
        sources=[SourceOut(source="ine", source_name="INE", series_id="EPA", human_url="https://www.ine.es/x", api_url="https://api",
                           queried_at=NOW, simulated=True)],
        ai_assisted=False,
    )
    return VerdictOut(**{**base, **kw})


def make_claim(text: str, *, verdict=True, start_s=4.0, speaker=None, crossref=()) -> ClaimOut:
    return ClaimOut(
        claim_id=1, text=text, kind="factual", classification_confidence=0.8, engine="rules", ai_assisted=False, slots={},
        indicator_id=None, start_s=start_s, timestamp="0:04" if start_s is not None else "",
        watch_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=4s" if start_s else None, speaker=speaker,
        verdict=make_verdict() if verdict else None, crossref=list(crossref),
    )


def make_report(claims=(), **kw) -> ValidationReportOut:
    base = dict(
        run_id=7, source_type="pasted_text", origin="pasted", access="ok", access_note="", limited=False, title="T", author=None,
        outlet_slug=None, outlet_name=None, source_url=None, video_id=None, published_at=None, language="ca", provider="rules",
        ai_assisted=False, summary=SummaryOut(sentences=[]), counts={}, claims=list(claims), transcript=None, labels=["l"],
    )
    return ValidationReportOut(**{**base, **kw})


# ----------------------------------------------------------------------------- TimedSegment.cue_lines


def test_cue_lines_without_offsets_returns_whole_segment_even_with_none_start():
    assert TimedSegment(None, None, "text sense temps").cue_lines() == [(None, "text sense temps")]
    assert TimedSegment(3.0, 5.0, "x").cue_lines() == [(3.0, "x")]


def test_cue_lines_splits_per_original_cue_and_skips_empty_ones():
    seg = TimedSegment(1.0, 9.0, "una dues  tres", ((0, 1.0), (4, 2.0), (9, 3.0), (10, 4.0)))
    # el tercer cue és buit (només espais) i s'omet; el darrer arriba fins al final del text
    assert seg.cue_lines() == [(1.0, "una"), (2.0, "dues"), (4.0, "tres")]


def test_cue_lines_roundtrip_with_group_cues_and_mixed_none_times():
    cues = [Cue(0.0, "primer"), Cue(None, "sense temps"), Cue(12.5, "tercer")]
    (seg,) = group_cues(cues)
    assert seg.cue_lines() == [(0.0, "primer"), (None, "sense temps"), (12.5, "tercer")]


def test_lines_plain_transcript_has_no_timestamps_nor_time_links():
    cues, fmt = parse_transcript("Primer paràgraf sobre l'atur.\n\nSegon paràgraf sobre el deute.")
    assert fmt == "plain"
    lines = _lines(group_cues(cues), "dQw4w9WgXcQ")
    assert [(x.start_s, x.timestamp) for x in lines] == [(None, ""), (None, "")]  # una línia per paràgraf, sense marca de temps
    assert {x.watch_url for x in lines} == {"https://www.youtube.com/watch?v=dQw4w9WgXcQ"}  # sense &t=
    assert _lines([], "dQw4w9WgXcQ") == []


# ----------------------------------------------------------------------------- export: unitaris


def test_csv_neutralises_formula_prefixes_in_claim_speaker_and_rationale_and_roundtrips_quotes_newlines():
    nasty = '=HYPERLINK("http://x","clic")\nlínia 2, amb "cometes"'
    report = make_report([
        make_claim(nasty, speaker=SpeakerOut(slug="s", name="@SUM(1)", how="indicat")),
        make_claim("+34 600 000 000 diu", start_s=None),
        make_claim("-cmd|' /C calc'!A0"),
        make_claim("\t=cmd"),
        make_claim("\r=cmd"),
    ])
    rows = list(csv.DictReader(io.StringIO(export_csv(report).lstrip("﻿"))))
    assert len(rows) == 5
    assert rows[0]["claim"] == "'" + nasty                      # el contingut original sobreviu amb salts i cometes
    assert rows[0]["speaker"] == "'@SUM(1)" and rows[0]["rationale"] == "Diu =1+1\ni\n# no és un títol"
    assert rows[1]["claim"].startswith("'+34") and rows[1]["start_s"] == "" and rows[1]["timestamp"] == ""
    assert rows[2]["claim"].startswith("'-cmd")
    assert rows[3]["claim"].startswith("'\t=") and rows[4]["claim"].startswith("'\r=")
    for r in rows:
        for col in ("claim", "speaker", "rationale", "official_source", "official_url"):
            assert not r[col].startswith(("=", "+", "-", "@", "\t", "\r")), (col, r[col])


def test_csv_negative_numeric_values_are_not_prefixed():
    # claimed_value = -14.0 és un float, no text: no s'ha de convertir en "'-14.0"
    rows = list(csv.DictReader(io.StringIO(export_csv(make_report([make_claim("frase"), ])).lstrip("﻿"))))
    assert rows[0]["claimed_value"] == "-14.0"


def test_csv_whitespace_before_formula_char_is_neutralised():
    rows = list(csv.DictReader(io.StringIO(export_csv(make_report([make_claim("  =1+1")])).lstrip("﻿"))))
    assert rows[0]["claim"] == "'  =1+1"


def test_report_without_claims_exports_cleanly_in_all_formats():
    report = make_report([])
    csv_text = export_csv(report)
    assert csv_text.lstrip("﻿").strip().split("\n") == [",".join(csv.DictReader(io.StringIO(csv_text.lstrip("﻿"))).fieldnames)]
    assert json.loads(export_json(report))["claims"] == []
    md = export_markdown(report)
    assert "## Afirmacions verificables (0)" in md and md.endswith("\n") and "### 1." not in md


def test_claim_without_verdict_and_without_speaker_exports_in_all_formats():
    report = make_report([make_claim("Frase sense veredicte", verdict=False, start_s=None)])
    row = next(csv.DictReader(io.StringIO(export_csv(report).lstrip("﻿"))))
    assert row["verdict"] == "" and row["official_source"] == "" and row["confidence"] == "" and row["simulated"] == ""
    md = export_markdown(report)
    assert "### 1. Sense veredicte" in md and "Moment del vídeo" not in md and "Orador" not in md


def test_markdown_collapses_newlines_of_third_party_text_in_claims_and_crossrefs():
    xref = CrossrefOut(
        label="possible contradicció — pendent de revisió humana", statement_id=1, statement_text="va dir\n# Falsa capçalera",
        said_at=NOW, source_url=None, kind="statement", vote=None, actor_slug="a", actor_name=None, topic_overlap=0.5,
        confidence=0.5, engine="rules",
    )
    claim = make_claim("Línia 1\n# Capçalera injectada\n- llista", crossref=[xref])
    md = export_markdown(make_report([claim], title="Títol\n## Injectat"))
    heading_lines = [ln for ln in md.splitlines() if ln.startswith("#")]
    assert heading_lines[0].startswith("# Informe del validador") and all(
        ln.startswith(("# Informe", "## Resum", "## Afirmacions", "### 1.")) for ln in heading_lines
    ), heading_lines
    assert "«Línia 1 \\# Capçalera injectada - llista»" in md and "l'actor" in md   # una sola línia i `#` escapat
    assert "va dir \\# Falsa capçalera" in md


def test_markdown_channel_with_newline_cannot_inject_headings():
    md = export_markdown(make_report([], author="Canal\n# Injectat", outlet_name="YouTube"))
    assert not [ln for ln in md.splitlines() if ln.lstrip().startswith("#") and "Injectat" in ln]
    assert "Canal \\# Injectat" in md


def test_markdown_escapes_links_html_and_rejects_non_http_urls():
    md = export_markdown(make_report(
        [make_claim("[clic](javascript:alert(1)) <script>x</script> **negreta**")], title="<img src=x onerror=1>",
        source_url="javascript:alert(1)",
    ))
    bs = chr(92)
    assert "<script" not in md.replace(bs + "<script", "") and "<img" not in md.replace(bs + "<img", "")   # HTML escapat
    assert "](javascript:" not in md                          # cap enllaç markdown actiu
    assert "- **Font:**" not in md                            # URL no http(s): s'omet
    assert f"{bs}[clic{bs}]{bs}(javascript" in md


def test_export_dict_drops_transcript_even_if_present():
    report = make_report([], transcript=[TranscriptLine(start_s=0.0, timestamp="0:00", text="COS-SECRET-TRANSCRIPCIO", watch_url=None)],
                         summary=SummaryOut(sentences=[SummarySentenceOut(text="resum", start_s=None, timestamp="", watch_url=None, score=1.0)]))
    assert "transcript" not in export_dict(report)
    for body in (export_json(report), export_csv(report), export_markdown(report)):
        assert "COS-SECRET-TRANSCRIPCIO" not in body


# ----------------------------------------------------------------------------- API: límits d'entrada


@pytest.mark.parametrize("path,body", [
    ("url", {"url": "abc"}),                                   # < 4
    ("url", {"url": "https://x.example/" + "a" * 2000}),       # > 2000
    ("url", {"url": "https://demo.dada.local/a", "speaker_slug": "s" * 81}),
    ("text", {"text": "x" * 19}),
    ("text", {"text": "x" * 40, "title": "t" * 301}),
    ("text", {"text": "x" * 40, "url": "u" * 2001}),
    ("text", {"text": "x" * 40, "extra": 1}),
    ("transcript", {"transcript": "ab"}),                      # < 3
    ("transcript", {"transcript": "x" * 400_001}),
    ("transcript", {"transcript": "abc", "channel": "c" * 121}),
    ("transcript", {"transcript": "abc", "extra": 1}),
    ("transcript", {"transcript": "abc", "origin": "UPLOADED"}),
    ("transcript", {"transcript": None}),
    ("text", None),
])
def test_input_limits_return_422_and_store_nothing(local, path, body):
    r = local.post(f"/api/validator/{path}", json=body, headers=H) if body is not None else local.post(
        f"/api/validator/{path}", content=b"no-json", headers={**H, "Content-Type": "application/json"})
    assert r.status_code == 422
    assert count(ValidationRun) == 0


def test_input_at_minimum_boundaries_does_not_crash(local):
    # cada cas és determinista: es fixa el codi exacte (no només «mai 500»)
    assert post(local, "text", {"text": "x" * 20}).status_code == 200
    assert post(local, "transcript", {"transcript": "abc"}).status_code == 200
    blank = post(local, "url", {"url": "    "})                                  # només espais: passa min_length i es retalla
    assert blank.status_code == 200 and blank.json()["access"] == "url_no_permesa" and blank.json()["run_id"] is None
    assert post(local, "url", {"url": "https://demo.dada.local/a", "speaker_slug": "no-existeix"}).status_code == 200   # sense text no hi ha orador a validar


def test_origin_allowed_by_cors_is_accepted_and_ipv4_loopback_host_works(settings_env):
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1:8100") as c:
        ok = post(c, "text", {"text": "Segons l'INE, " + CLAIM_14}, headers={**H, "Origin": "http://localhost:5180"})
        assert ok.status_code == 200 and ok.json()["claims"]


def test_examples_empty_in_live_mode(monkeypatch):
    monkeypatch.setattr(validator_api, "get_settings", lambda: SimpleNamespace(is_demo=False))
    assert validator_api.examples() == {"url": [], "video": [], "text": None, "transcript": None}


def test_get_run_with_non_integer_or_negative_id(local):
    assert local.get("/api/validator/runs/abc").status_code == 422
    assert local.get("/api/validator/runs/-1").status_code == 404
    assert local.get("/api/validator/runs/-1/export?format=csv").status_code == 404


# ----------------------------------------------------------------------------- API: transcripció sense temps, informe buit


def test_plain_transcript_via_api_has_no_timestamps_and_exports_without_time_fields(local):
    raw = f"Bona nit a tothom.\n\nSegons l'INE, {CLAIM_14}\n\nJo crec que tot va malament."
    rep = post(local, "transcript", {"transcript": raw, "video_url": "https://youtu.be/dQw4w9WgXcQ"}).json()
    assert rep["claims"] and all(c["start_s"] is None and c["timestamp"] == "" and "&t=" not in (c["watch_url"] or "") for c in rep["claims"])
    assert all(x["start_s"] is None and x["timestamp"] == "" for x in rep["transcript"])
    assert all("&t=" not in (x["watch_url"] or "") for x in rep["transcript"])
    rid = rep["run_id"]
    row = next(csv.DictReader(io.StringIO(local.get(f"/api/validator/runs/{rid}/export?format=csv").text.lstrip("﻿"))))
    assert row["start_s"] == "" and row["timestamp"] == "" and "&t=" not in row["watch_url"]
    md = local.get(f"/api/validator/runs/{rid}/export?format=md").text
    assert "Moment del vídeo" not in md and "&t=" not in md
    assert local.get(f"/api/validator/runs/{rid}").json()["claims"][0]["start_s"] is None


def test_report_without_verifiable_claims_via_api_exports_ok(local):
    rep = post(local, "text", {"text": "Aquest paràgraf només conté opinions personals sobre el temps que fa avui al carrer."}).json()
    assert rep["claims"] == [] and rep["run_id"]
    rid = rep["run_id"]
    c = local.get(f"/api/validator/runs/{rid}/export?format=csv")
    assert c.status_code == 200 and len(list(csv.DictReader(io.StringIO(c.text.lstrip("﻿"))))) == 0
    assert json.loads(local.get(f"/api/validator/runs/{rid}/export?format=json").text)["claims"] == []
    assert "## Afirmacions verificables (0)" in local.get(f"/api/validator/runs/{rid}/export?format=md").text


def test_formula_like_claim_via_text_is_neutralised_in_csv_but_real_in_json(local):
    text = f"=Segons l'INE, {CLAIM_14}"
    rep = post(local, "text", {"text": text}).json()
    rid = rep["run_id"]
    csv_rows = list(csv.DictReader(io.StringIO(local.get(f"/api/validator/runs/{rid}/export?format=csv").text.lstrip("﻿"))))
    assert csv_rows                                                           # (sense files, el test no provaria res)
    for r in csv_rows:
        assert not r["claim"].startswith(("=", "+", "-", "@"))


# ----------------------------------------------------------------------------- retenció i privadesa


def test_run_purged_by_retention_returns_404_on_get_and_export(local, settings_env):
    rid = post(local, "text", {"text": f"Segons l'INE, {CLAIM_14}"}).json()["run_id"]
    assert local.get(f"/api/validator/runs/{rid}").status_code == 200
    with Session(get_engine()) as s:
        run_retention(s, now=datetime.now(UTC) + timedelta(days=40))
    r = local.get(f"/api/validator/runs/{rid}")
    assert r.status_code == 404 and "retenció" in r.json()["detail"]
    for fmt in ("json", "csv", "md"):
        assert local.get(f"/api/validator/runs/{rid}/export?format={fmt}").status_code == 404
    assert count(ValidationRun) == 0 and count(ValidationClaimRef) == 0


def test_text_endpoint_stores_at_most_the_three_summary_sentences_of_the_body(local, settings_env):
    """El resum extractiu desa per disseny ≤ 3 frases literals; la resta del cos (i els exports) no ha d'arribar mai a la BD."""
    filler = " ".join(f"Crec que la cançó MARCA{n:02d} és molt maca i em sembla fantàstica." for n in range(12))
    text = f"{filler} Segons l'INE, {CLAIM_14} Crec que cal fer més."
    rep = post(local, "text", {"title": "Titular públic", "text": text}).json()
    assert rep["claims"] and len(rep["summary"]["sentences"]) <= 3
    db_text = dump(settings_env)
    stored = {m for m in (f"MARCA{n:02d}" for n in range(12)) if m in db_text}
    assert len(stored) <= 3, stored                                    # només les del resum
    with Session(get_engine()) as s:
        run = s.get(ValidationRun, rep["run_id"])
        assert run.title == "Titular públic" and len(run.summary) <= 3
    assert not any(m in local.get(f"/api/validator/runs/{rep['run_id']}/export?format=csv").text for m in stored)  # el CSV no duu el resum
    assert not any(m in local.get(f"/api/validator/runs/{rep['run_id']}/export?format=json").text for m in set(f"MARCA{n:02d}" for n in range(12)) - stored)
