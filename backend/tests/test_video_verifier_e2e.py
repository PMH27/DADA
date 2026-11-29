"""Verificador de vídeo de punta a punta (ADR 0013/0015/0017): enllaç → cua → l'ordinador (sortida real de `transcriu.py`)
→ transcripció amb parlants → assignació → informe amb segons → exportació sense transcripció → feina d'IA local.

Recorre exactament el camí que fa la web, amb les funcions pures de l'script del treballador (sense paquets pesants)."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from dada.core import config as config_mod
from dada.core.db import get_engine
from dada.domain.models import AIJob, TranscriptionJob, ValidationRun

H = {"X-DADA-Client": "validator"}
W = {"Authorization": "Bearer " + "w" * 32}
VIDEO = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "transcriu.py"


@pytest.fixture
def tr():
    spec = importlib.util.spec_from_file_location("dada_transcriu_e2e", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["dada_transcriu_e2e"] = mod  # les dataclasses de l'script ho necessiten
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def local(settings_env, monkeypatch):
    monkeypatch.setenv("WORKER_TOKEN", "w" * 32)
    config_mod.get_settings.cache_clear()
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c:
        with Session(get_engine()) as s:  # la demo encua l'enfocament dels temes en arrencar: es comença amb la cua d'IA buida
            for job in s.exec(select(AIJob)).all():
                s.delete(job)
            s.commit()
        yield c


def worker_vtt(tr) -> str:
    """El que envia l'ordinador: paraules de Whisper + torns de pyannote → trossos per parlant → WebVTT."""
    W_ = tr.Word
    words_a = [W_(12.0, 12.4, " L'atur"), W_(12.4, 12.6, " a"), W_(12.6, 13.0, " Espanya"), W_(13.0, 13.2, " és"),
               W_(13.2, 13.4, " del"), W_(13.4, 14.0, " 10,9%"), W_(14.0, 14.2, " el"), W_(14.2, 14.6, " tercer"),
               W_(14.6, 15.0, " trimestre"), W_(15.0, 15.2, " del"), W_(15.2, 15.8, " 2026.")]
    words_b = [W_(40.0, 40.3, " Doncs"), W_(40.3, 40.6, " l'atur"), W_(40.6, 40.8, " és"), W_(40.8, 41.0, " del"),
               W_(41.0, 41.5, " 25%"), W_(41.5, 41.7, " el"), W_(41.7, 42.0, " tercer"), W_(42.0, 42.4, " trimestre"),
               W_(42.4, 42.6, " del"), W_(42.6, 43.0, " 2026"), W_(43.0, 43.2, " a"), W_(43.2, 43.8, " Espanya.")]
    segments = [tr.Segment(12.0, 15.8, "".join(w.text for w in words_a), None, words_a),
                tr.Segment(40.0, 43.8, "".join(w.text for w in words_b), None, words_b)]
    turns = [tr.Turn(11.5, 16.0, "SPEAKER_03"), tr.Turn(39.5, 44.0, "SPEAKER_01")]
    return tr.to_vtt(tr.rename_speakers(tr.merge_turns(tr.split_by_speaker(segments, turns))))


def test_video_verifier_end_to_end(local, tr):
    # 1. La web encarrega l'enllaç: queda a la cua per a l'ordinador
    job = local.post("/api/transcription/jobs/url", json={"url": VIDEO, "language": "ca"}, headers=H).json()
    assert job["status"] == "queued" and job["backend"] == "worker"

    # 2. L'ordinador la recull, la fa i l'envia (amb el client real de l'script)
    vtt = worker_vtt(tr)
    assert "<v SPEAKER_00>" in vtt and "<v SPEAKER_01>" in vtt  # els parlants es reanomenen per ordre d'aparició
    claimed = local.post("/api/transcription/worker/claim", headers=W).json()
    assert claimed["id"] == job["id"] and claimed["url"] == VIDEO
    assert local.post(f"/api/transcription/worker/jobs/{job['id']}/result", headers=W, json={"vtt": vtt}).status_code == 204

    # 3. La web rep la transcripció (i l'enllaç, per si s'ha recarregat la pàgina)
    done = local.get(f"/api/transcription/jobs/{job['id']}").json()
    assert done["status"] == "done" and done["speakers"] == 2 and done["source_url"] == VIDEO and done["transcript"] == vtt

    # 4. Previsualització dels parlants i assignació
    prev = local.post("/api/validator/transcript/speakers", json={"transcript": done["transcript"]}, headers=H).json()
    assert [s["label"] for s in prev["speakers"]] == ["SPEAKER_00", "SPEAKER_01"]
    rep = local.post("/api/validator/transcript", headers=H, json={
        "transcript": done["transcript"], "video_url": done["source_url"], "title": "Debat de prova", "origin": "transcribed",
        "speakers": {"SPEAKER_00": "marta-vidal-demo", "SPEAKER_01": None},
    }).json()

    # 5. Informe: cada afirmació amb el seu parlant, el segon i l'enllaç al moment exacte del vídeo
    assert rep["source_type"] == "video_transcript" and rep["video_id"] == "dQw4w9WgXcQ" and rep["source_url"] is None
    assert rep["origin"] == "transcribed"
    by_speaker = {c["speaker_label"]: c for c in rep["claims"]}
    true_c, false_c = by_speaker["SPEAKER_00"], by_speaker["SPEAKER_01"]
    assert true_c["speaker"]["slug"] == "marta-vidal-demo" and false_c["speaker"] is None
    assert true_c["start_s"] == pytest.approx(12.0) and true_c["watch_url"].endswith("watch?v=dQw4w9WgXcQ&t=12s")
    assert false_c["watch_url"].endswith("&t=40s")
    assert true_c["verdict"]["label"] == "Verdader" and false_c["verdict"]["label"] == "Enganyós"
    for c in (true_c, false_c):
        src = c["verdict"]["sources"][0]
        assert c["verdict"]["official_value"] is not None and src["human_url"].startswith("https://") and src["queried_at"]
    assert rep["transcript"] and all(line["watch_url"] for line in rep["transcript"])  # només a la resposta de creació

    # 6. Tornar a obrir l'informe: sense transcripció ni cos (minimització)
    again = local.get(f"/api/validator/runs/{rep['run_id']}").json()
    assert again["transcript"] is None and len(again["claims"]) == len(rep["claims"])
    with Session(get_engine()) as s:
        run = s.get(ValidationRun, rep["run_id"])
        stored = json.dumps(run.model_dump(), default=str)
        # es desa el resum extractiu (frases literals, per disseny), però mai la transcripció amb marques i parlants
        assert "WEBVTT" not in stored and "<v SPEAKER" not in stored and "-->" not in stored

    # 7. Exportacions: afirmació, parlant, segon, veredicte i font; mai la transcripció
    for fmt in ("json", "csv", "md"):
        out = local.get(f"/api/validator/runs/{rep['run_id']}/export?format={fmt}")
        assert out.status_code == 200
        body = out.text
        assert "10,9" in body and "&t=12s" in body and "WEBVTT" not in body and "<v SPEAKER" not in body

    # 8. IA local: hi ha una feina de matís de context per a l'ordinador, amb només el context de les afirmacions
    with Session(get_engine()) as s:
        ai = s.exec(select(AIJob).where(AIJob.ref == f"run:{rep['run_id']}")).one()
        assert ai.kind == "claim_context" and set(ai.payload["private"]) <= {str(c["claim_id"]) for c in rep["claims"]}
        # i la feina de transcripció ja ha fet la seva: el text es purga a les 24 h (test_transcription)
        assert s.get(TranscriptionJob, job["id"]).status == "done"


def test_worker_output_is_accepted_as_is_by_the_validator(local, tr):
    """El format de sortida del treballador i l'analitzador del servidor no s'han de desalinear mai."""
    from dada.modules.validator.transcript import parse_transcript, speakers_in

    vtt = worker_vtt(tr)
    cues, fmt = parse_transcript(vtt)
    assert fmt == "vtt_srt" and [c.speaker for c in cues] == ["SPEAKER_00", "SPEAKER_01"] and [label for label, _ in speakers_in(cues)] == ["SPEAKER_00", "SPEAKER_01"]
    assert cues[0].start_s == pytest.approx(12.0) and cues[1].start_s == pytest.approx(40.0)
