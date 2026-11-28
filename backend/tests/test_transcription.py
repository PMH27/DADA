"""Transcripció automàtica (ADR 0015): Speechmatics (fitxer), l'ordinador com a treballador (enllaços), retenció i guardes."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlmodel import Session

from dada.core import config as config_mod
from dada.core import db as db_mod
from dada.core.config import Settings
from dada.core.db import get_engine, run_migrations
from dada.domain.models import TranscriptionJob
from dada.modules.validator import transcription as T
from dada.modules.validator.transcript import parse_transcript, speakers_in

H = {"X-DADA-Client": "validator"}
WORKER = "w" * 32
SM = "https://eu1.asr.api.speechmatics.com/v2"


def word(text, start, end, speaker="S1"):
    return {"type": "word", "start_time": start, "end_time": end, "alternatives": [{"content": text, "speaker": speaker}]}


def punct(text, t, speaker="S1"):
    return {"type": "punctuation", "start_time": t, "end_time": t, "attaches_to": "previous",
            "alternatives": [{"content": text, "speaker": speaker}]}


JSON_V2 = {"format": "2.9", "results": [
    word("L'atur", 0.5, 0.9), word("és", 0.9, 1.0), word("del", 1.0, 1.2), word("14%", 1.2, 1.8), punct(".", 1.8),
    word("No", 2.5, 2.7, "S2"), word("és", 2.7, 2.8, "S2"), word("cert", 2.8, 3.2, "S2"), punct(".", 3.2, "S2"),
    word("Soroll", 9.0, 9.5, "UU"),
]}


@pytest.fixture
def local(settings_env, monkeypatch):
    monkeypatch.setenv("WORKER_TOKEN", WORKER)
    config_mod.get_settings.cache_clear()
    from dada.main import create_app

    with TestClient(create_app(), base_url="http://localhost:8100") as c:
        yield c


def live_settings(tmp_path, **kw) -> Settings:
    return Settings(_env_file=None, dada_mode="live", cache_dir=tmp_path / "cache", speechmatics_api_key="k" * 30, **kw)


# --- conversió --------------------------------------------------------------------------------------------------------

def test_speechmatics_json_to_vtt_with_speakers():
    cues = T.speechmatics_to_cues(JSON_V2)
    assert [(c["speaker"], c["text"]) for c in cues] == [
        ("Parlant 1", "L'atur és del 14%."), ("Parlant 2", "No és cert."), (T.UNKNOWN_SPEAKER, "Soroll"),
    ]
    vtt = T.cues_to_vtt(cues)
    parsed, fmt = parse_transcript(vtt)
    assert fmt == "vtt_srt" and parsed[0].start_s == 0.5 and speakers_in(parsed)[0] == ("Parlant 1", 1)
    assert T.speaker_label("S12") == "Parlant 12" and T.speaker_label(None) == T.UNKNOWN_SPEAKER


# --- B: fitxer → Speechmatics -----------------------------------------------------------------------------------------

def test_demo_upload_gives_a_simulated_transcript_and_stores_no_audio(local, tmp_path):
    r = local.post("/api/transcription/jobs/file?language=ca", content=b"\x00\x01fake-audio",
                   headers={**H, "Content-Type": "audio/mpeg"})
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["status"] == "done" and job["simulated"] and job["speakers"] == 2 and "<v Parlant 1>" in job["transcript"]
    again = local.get(f"/api/transcription/jobs/{job['id']}").json()
    assert again["transcript"] == job["transcript"]
    assert local.post("/api/transcription/jobs/file", content=b"x", headers={**H, "Content-Type": "text/plain"}).status_code == 415
    assert local.post("/api/transcription/jobs/file", content=b"", headers={**H, "Content-Type": "audio/mpeg"}).status_code == 422
    assert local.post("/api/transcription/jobs/file?language=fr", content=b"x", headers={**H, "Content-Type": "audio/mpeg"}).status_code == 422
    assert local.post("/api/transcription/jobs/file", content=b"x", headers={"Content-Type": "audio/mpeg"}).status_code == 403  # sense client
    assert local.get("/api/transcription/jobs/no-existeix").status_code == 404


@respx.mock
def test_live_speechmatics_lifecycle(settings_env, tmp_path):
    run_migrations()
    s = live_settings(tmp_path)
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"ID3fake")
    create = respx.post(f"{SM}/jobs").mock(return_value=httpx.Response(201, json={"id": "smjob1"}))
    status = respx.get(f"{SM}/jobs/smjob1").mock(return_value=httpx.Response(200, json={"job": {"status": "running"}}))
    transcript = respx.get(f"{SM}/jobs/smjob1/transcript").mock(return_value=httpx.Response(200, json=JSON_V2))
    delete = respx.delete(f"{SM}/jobs/smjob1").mock(return_value=httpx.Response(200, json={}))
    with Session(get_engine()) as session:
        job = T.create_file_job(session, audio, "ca", s)
        sent = create.calls.last.request
        assert job.status == "running" and job.external_id == "smjob1"
        assert sent.headers["authorization"] == "Bearer " + "k" * 30
        assert b'"diarization": "speaker"' in sent.content and b'"language": "ca"' in sent.content and b'name="data_file"' in sent.content
        T.refresh(session, job, s)
        assert job.status == "running" and status.call_count == 1
        T.refresh(session, job, s)
        assert status.call_count == 1  # com a molt una consulta cada pocs segons
        job.checked_at = datetime.now(UTC) - timedelta(seconds=10)
        status.mock(return_value=httpx.Response(200, json={"job": {"status": "done"}}))
        T.refresh(session, job, s)
        assert job.status == "done" and "<v Parlant 2>No és cert." in job.result
        assert transcript.calls.last.request.url.params["format"] == "json-v2" and delete.call_count == 1  # esborrat a Speechmatics


@respx.mock
def test_live_speechmatics_rejection_and_auth_errors(settings_env, tmp_path):
    run_migrations()
    s = live_settings(tmp_path)
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"x")
    respx.post(f"{SM}/jobs").mock(return_value=httpx.Response(201, json={"id": "j2"}))
    respx.get(f"{SM}/jobs/j2").mock(return_value=httpx.Response(200, json={"job": {"status": "rejected", "errors": [{"message": "bad audio"}]}}))
    with Session(get_engine()) as session:
        job = T.refresh(session, T.create_file_job(session, audio, "es", s), s)
        assert job.status == "failed" and job.error == "bad audio"
    respx.post(f"{SM}/jobs").mock(return_value=httpx.Response(401))
    with Session(get_engine()) as session, pytest.raises(T.TranscriptionError, match="clau"):
        T.create_file_job(session, audio, "ca", s)
    with Session(get_engine()) as session, pytest.raises(T.TranscriptionError, match="SPEECHMATICS_API_KEY"):
        T.create_file_job(session, audio, "ca", Settings(_env_file=None, dada_mode="live", cache_dir=tmp_path / "c2"))


# --- C: enllaç → l'ordinador ------------------------------------------------------------------------------------------

def _w(token=WORKER):
    return {"Authorization": f"Bearer {token}"}


def test_worker_flow_claim_heartbeat_result(local):
    job = local.post("/api/transcription/jobs/url", json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}, headers=H).json()
    assert job["status"] == "queued" and job["backend"] == "worker" and job["transcript"] is None
    assert local.post("/api/transcription/worker/claim", headers=_w("x" * 32)).status_code == 401
    claimed = local.post("/api/transcription/worker/claim", headers=_w())
    assert claimed.status_code == 200 and claimed.json()["id"] == job["id"] and claimed.json()["url"].startswith("https://www.youtube")
    assert local.post("/api/transcription/worker/claim", headers=_w()).status_code == 204  # cua buida
    assert local.get(f"/api/transcription/jobs/{job['id']}").json()["status"] == "running"
    assert local.post(f"/api/transcription/worker/jobs/{job['id']}/heartbeat", headers=_w()).status_code == 204
    bad = local.post(f"/api/transcription/worker/jobs/{job['id']}/result", headers=_w(), json={"vtt": "WEBVTT\n\n\n\n\n"})
    assert bad.status_code == 422
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n<v SPEAKER_00>L'atur és del 14% el tercer trimestre del 2026.\n"
    assert local.post(f"/api/transcription/worker/jobs/{job['id']}/result", headers=_w(), json={"vtt": vtt}).status_code == 204
    done = local.get(f"/api/transcription/jobs/{job['id']}").json()
    assert done["status"] == "done" and done["speakers"] == 1 and done["transcript"] == vtt
    assert local.post(f"/api/transcription/worker/jobs/{job['id']}/result", headers=_w(), json={"vtt": vtt}).status_code == 409
    caps = local.get("/api/system/capabilities").json()["transcription"]
    assert caps["file"] and caps["url"] and caps["worker_seen_at"]


def test_worker_lease_expiry_requeues_then_fails(local):
    job_id = local.post("/api/transcription/jobs/url", json={"url": "https://x.example/v"}, headers=H).json()["id"]
    for attempt in range(1, T.MAX_ATTEMPTS + 1):
        assert local.post("/api/transcription/worker/claim", headers=_w()).json()["id"] == job_id
        with Session(get_engine()) as s:
            row = s.get(TranscriptionJob, job_id)
            assert row.attempts == attempt
            row.lease_until = datetime.now(UTC) - timedelta(seconds=1)
            s.add(row)
            s.commit()
    assert local.post("/api/transcription/worker/claim", headers=_w()).status_code == 204
    failed = local.get(f"/api/transcription/jobs/{job_id}").json()
    assert failed["status"] == "failed" and "intents" in failed["error"]


def test_worker_fail_and_url_validation(local):
    job_id = local.post("/api/transcription/jobs/url", json={"url": "https://x.example/v", "language": "es"}, headers=H).json()["id"]
    local.post("/api/transcription/worker/claim", headers=_w())
    assert local.post(f"/api/transcription/worker/jobs/{job_id}/fail", headers=_w(), json={"error": "yt-dlp: 403"}).status_code == 204
    assert "yt-dlp: 403" in local.get(f"/api/transcription/jobs/{job_id}").json()["error"]
    for bad in ("ftp://x.example/a", "javascript:alert(1)"):
        assert local.post("/api/transcription/jobs/url", json={"url": bad}, headers=H).status_code == 422
    assert local.post("/api/transcription/jobs/url", json={"url": "https://x.example", "extra": 1}, headers=H).status_code == 422


def test_worker_disabled_without_token(client):
    assert client.post("/api/transcription/worker/claim", headers=_w()).status_code == 404


def test_worker_token_must_differ_from_admin_and_be_long():
    with pytest.raises(ValueError):
        Settings(_env_file=None, worker_token="curt")
    with pytest.raises(ValueError):
        Settings(_env_file=None, worker_token="a" * 30, admin_token="a" * 30)


# --- retenció i remot -------------------------------------------------------------------------------------------------

def test_purge_clears_text_after_24h_and_rows_after_7_days(settings_env):
    run_migrations()
    now = datetime.now(UTC)
    with Session(get_engine()) as s:
        s.add(TranscriptionJob(id="a", kind="file", backend="demo", status="done", result="WEBVTT", created_at=now - timedelta(hours=25)))
        s.add(TranscriptionJob(id="b", kind="file", backend="demo", status="done", result="WEBVTT", created_at=now - timedelta(hours=1)))
        s.add(TranscriptionJob(id="c", kind="url", backend="worker", status="failed", created_at=now - timedelta(days=8)))
        s.commit()
        assert T.purge(s, dry_run=True) == {"transcription_texts": 1, "transcription_jobs": 1}
        from dada.compliance.retention import run_retention

        report = run_retention(s)
        assert report["deleted"]["transcription_texts"] == 1 and report["deleted"]["transcription_jobs"] == 1
        assert s.get(TranscriptionJob, "a").result is None and s.get(TranscriptionJob, "b").result == "WEBVTT"
        assert s.get(TranscriptionJob, "c") is None


def test_remote_requires_admin_for_transcription(tmp_path, monkeypatch):
    from tests.test_remote_deployment import ADMIN, HOST, _client_headers, _remote_env

    _remote_env(monkeypatch, tmp_path, WORKER_TOKEN=WORKER)
    from dada.main import create_app

    with TestClient(create_app(), base_url=f"https://{HOST}") as c:
        h = {**_client_headers(), "Content-Type": "audio/mpeg"}
        assert c.post("/api/transcription/jobs/file", content=b"x", headers=h).status_code == 401
        ok = c.post("/api/transcription/jobs/file", content=b"x", headers={**h, **ADMIN})
        assert ok.status_code == 200
        assert c.get(f"/api/transcription/jobs/{ok.json()['id']}").status_code == 401
        assert c.get(f"/api/transcription/jobs/{ok.json()['id']}", headers=ADMIN).status_code == 200
        assert c.post("/api/transcription/jobs/url", json={"url": "https://x.example/v"}, headers=_client_headers()).status_code == 401
        assert c.post("/api/transcription/worker/claim", headers=ADMIN).status_code == 401  # l'admin no és el treballador
    db_mod.get_engine().dispose()
    config_mod.get_settings.cache_clear()
    db_mod.reset_engine_cache()
