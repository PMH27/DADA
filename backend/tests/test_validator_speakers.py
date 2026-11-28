"""Transcripcions amb diversos parlants: formats, grups sense barrejar parlants, assignació «Parlant → actor» i atribució per afirmació."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from dada.core.bootstrap import bootstrap
from dada.core.db import get_engine
from dada.domain.models import Actor, ValidationClaimRef
from dada.modules.validator.export import export_csv, export_markdown
from dada.modules.validator.service import (
    ValidatorError,
    build_report,
    detect_speakers,
    suggest_actor,
    validate_transcript,
)
from dada.modules.validator.transcript import group_cues, parse_transcript, speakers_in, split_speaker

H = {"X-DADA-Client": "validator"}
ATUR_OK = "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026."
ATUR_KO = "L'atur a Espanya és del 14% el tercer trimestre del 2026."
DIARIZED_VTT = (
    "WEBVTT\n\n"
    f"00:00:01.000 --> 00:00:06.000\n<v SPEAKER_00>{ATUR_OK}\n\n"
    f"00:00:07.000 --> 00:00:12.000\n<v SPEAKER_01>{ATUR_KO}\n\n"
    "00:00:13.000 --> 00:00:15.000\n<v SPEAKER_00>Gràcies.\n"
)


@pytest.fixture
def db(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        yield s


@pytest.fixture
def local(settings_env):
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c:
        yield c


# --- formats -----------------------------------------------------------------------------------------------------------

def test_formats_with_speakers():
    cues, fmt = parse_transcript(DIARIZED_VTT)
    assert fmt == "vtt_srt" and [c.speaker for c in cues] == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"]
    assert cues[0].text == ATUR_OK  # l'etiqueta <v> no queda dins el text

    cues, fmt = parse_transcript(f"0:01 SPEAKER_00: {ATUR_OK}\n0:07 Pedro Sánchez: {ATUR_KO}\n0:12 continua parlant")
    assert fmt == "timestamped" and [c.speaker for c in cues] == ["SPEAKER_00", "Pedro Sánchez", "Pedro Sánchez"]

    cues, fmt = parse_transcript(f"MODERADORA: Bona nit.\nMarta Vidal: {ATUR_OK}\nAtenció: això no és un parlant")
    assert fmt == "plain" and [c.speaker for c in cues][:2] == ["MODERADORA", "Marta Vidal"]

    whisperx = json.dumps({"segments": [
        {"start": 1.0, "end": 6.0, "text": ATUR_OK, "speaker": "SPEAKER_00"},
        {"start": 7.0, "end": 12.0, "text": ATUR_KO, "speaker": "SPEAKER_01"},
    ]})
    cues, fmt = parse_transcript(whisperx)
    assert fmt == "json" and [(c.start_s, c.speaker) for c in cues] == [(1.0, "SPEAKER_00"), (7.0, "SPEAKER_01")]


def test_split_speaker_does_not_take_ordinary_sentences():
    assert split_speaker("Atenció: comença el debat") == (None, "Atenció: comença el debat")
    assert split_speaker("L'atur: 10%") == (None, "L'atur: 10%")
    assert split_speaker("PARLANT 2: Bona nit") == ("PARLANT 2", "Bona nit")


def test_groups_never_mix_speakers():
    cues, _ = parse_transcript(DIARIZED_VTT)
    groups = group_cues(cues)
    assert [g.speaker for g in groups] == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"]
    assert speakers_in(cues) == [("SPEAKER_00", 2), ("SPEAKER_01", 1)]


# --- assignació i atribució --------------------------------------------------------------------------------------------

def test_suggest_actor_by_name_but_not_for_generic_labels(db):
    actors = list(db.exec(select(Actor)).all())
    assert suggest_actor("Marta Vidal", actors).slug == "marta-vidal-demo"
    assert suggest_actor("SPEAKER_00", actors) is None
    assert suggest_actor("Parlant 1", actors) is None


def test_each_claim_is_attributed_to_its_speaker(db):
    r = validate_transcript(db, DIARIZED_VTT, speakers={"SPEAKER_00": "marta-vidal-demo", "SPEAKER_01": None})
    by_label = {c.speaker_label: c for c in r.claims}
    assert by_label["SPEAKER_00"].speaker.slug == "marta-vidal-demo" and by_label["SPEAKER_00"].speaker.how == "assignat"
    assert by_label["SPEAKER_00"].verdict.label == "Verdader"
    assert by_label["SPEAKER_01"].speaker is None and by_label["SPEAKER_01"].verdict.label == "Enganyós"
    assert [(s.label, s.actor_slug, s.claims) for s in r.speakers] == [("SPEAKER_00", "marta-vidal-demo", 1), ("SPEAKER_01", None, 1)]
    refs = db.exec(select(ValidationClaimRef).where(ValidationClaimRef.run_id == r.run_id)).all()
    assert sorted(x.speaker_label for x in refs) == ["SPEAKER_00", "SPEAKER_01"]
    rebuilt = build_report(db, r.run_id)  # es reconstrueix des de la BD
    assert [c.model_dump() for c in rebuilt.claims] == [c.model_dump() for c in r.claims] and rebuilt.speakers == r.speakers


def test_speaker_overrides_global_speaker_and_label_name_is_suggested(db):
    raw = f"0:01 Marta Vidal: {ATUR_OK}\n0:07 SPEAKER_01: {ATUR_KO}"
    r = validate_transcript(db, raw, speaker_slug="marta-vidal-demo")
    by_label = {c.speaker_label: c for c in r.claims}
    assert by_label["Marta Vidal"].speaker.how == "etiqueta"   # el nom de la transcripció coincideix amb un actor
    assert by_label["SPEAKER_01"].speaker is None              # l'orador global no s'aplica a un parlant identificat


def test_unknown_actor_in_mapping_is_an_error(db):
    with pytest.raises(ValidatorError):
        validate_transcript(db, DIARIZED_VTT, speakers={"SPEAKER_00": "no-existeix"})


def test_exports_include_speaker_label(db):
    r = validate_transcript(db, DIARIZED_VTT, speakers={"SPEAKER_00": "marta-vidal-demo"})
    csv_text = export_csv(r)
    assert "speaker_label" in csv_text.splitlines()[0] and "SPEAKER_01" in csv_text
    md = export_markdown(r)
    assert "SPEAKER\\_00 → Marta Vidal \\(demo\\)" in md                # text de tercers escapat
    assert "**Parlant:** SPEAKER\\_01 (sense assignar a cap actor)" in md
    assert "Gràcies" not in csv_text + md  # frase no verificable: no es desa ni s'exporta


def test_detect_speakers_preview_stores_nothing(db):
    from dada.domain.models import ValidationRun

    out = detect_speakers(db, f"0:01 Marta Vidal: {ATUR_OK}\n0:07 SPEAKER_01: {ATUR_KO}")
    assert out["format"] == "timestamped" and out["cues"] == 2
    assert out["speakers"][0] == {"label": "Marta Vidal", "cues": 1, "suggested_actor_slug": "marta-vidal-demo",
                                  "suggested_actor_name": "Marta Vidal (demo)"}
    assert out["speakers"][1]["suggested_actor_slug"] is None
    assert db.exec(select(ValidationRun)).all() == []


# --- API ---------------------------------------------------------------------------------------------------------------

def test_api_preview_and_transcript_with_speaker_map(local):
    prev = local.post("/api/validator/transcript/speakers", json={"transcript": DIARIZED_VTT}, headers=H)
    assert prev.status_code == 200 and [s["label"] for s in prev.json()["speakers"]] == ["SPEAKER_00", "SPEAKER_01"]
    assert local.post("/api/validator/transcript/speakers", json={"transcript": DIARIZED_VTT}).status_code == 403  # sense client

    rep = local.post("/api/validator/transcript", headers=H, json={
        "transcript": DIARIZED_VTT, "speakers": {"SPEAKER_00": "marta-vidal-demo", "SPEAKER_01": None},
    }).json()
    assert {c["speaker_label"]: (c["speaker"] or {}).get("slug") for c in rep["claims"]} == {
        "SPEAKER_00": "marta-vidal-demo", "SPEAKER_01": None}
    assert [x["speaker"] for x in rep["transcript"]] == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"]
    assert rep["speakers"][0]["how"] == "assignat"


def test_api_rejects_bad_speaker_maps(local):
    def send(speakers):
        return local.post("/api/validator/transcript", headers=H, json={"transcript": DIARIZED_VTT, "speakers": speakers})

    assert send({"x" * 61: None}).status_code == 422
    assert send({"  ": None}).status_code == 422
    assert send({f"S{i}": None for i in range(31)}).status_code == 422
    assert send({"SPEAKER_00": "s" * 81}).status_code == 422
