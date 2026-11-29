"""`scripts/transcriu.py` (transcripció local, ADR 0013): parts pures, sense instal·lar faster-whisper, pyannote ni yt-dlp.

La sortida ha de ser exactament el que llegeix el validador (WebVTT amb <v> i JSON), amb els parlants ben repartits."""

import importlib.util
import sys
from pathlib import Path

import pytest

from dada.modules.validator.transcript import group_cues, parse_transcript, speakers_in

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "transcriu.py"


@pytest.fixture(scope="module")
def tr():
    spec = importlib.util.spec_from_file_location("dada_transcriu", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["dada_transcriu"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_import_does_not_pull_heavy_dependencies(tr):
    for heavy in ("faster_whisper", "pyannote", "torch", "yt_dlp"):
        assert heavy not in sys.modules


def test_words_are_split_where_the_speaker_changes(tr):
    W = tr.Word
    seg = tr.Segment(0.0, 6.0, "", words=[
        W(0.0, 0.5, " L'atur"), W(0.5, 1.0, " baixa."), W(3.1, 3.5, " No"), W(3.5, 4.0, " és"), W(4.0, 4.5, " cert."),
    ])
    turns = [tr.Turn(0.0, 2.0, "B"), tr.Turn(3.0, 5.0, "A")]
    out = tr.split_by_speaker([seg], turns)
    assert [(s.speaker, s.text, s.start, s.end) for s in out] == [("B", "L'atur baixa.", 0.0, 1.0), ("A", "No és cert.", 3.1, 4.5)]
    renamed = tr.rename_speakers(out)  # per ordre d'aparició, no pel nom intern de pyannote
    assert [s.speaker for s in renamed] == ["SPEAKER_00", "SPEAKER_01"]


def test_speaker_at_uses_overlap_then_nearby_turn(tr):
    turns = [tr.Turn(0.0, 2.0, "A"), tr.Turn(2.0, 10.0, "B")]
    assert tr.speaker_at(1.5, 3.0, turns) == "B"           # 1 s amb B > 0,5 s amb A
    assert tr.speaker_at(10.4, 10.6, turns) == "B"         # silenci curt: el torn més proper
    assert tr.speaker_at(30.0, 31.0, turns) is None        # massa lluny: sense parlant
    seg = tr.Segment(0.0, 1.0, " Hola ")
    assert tr.split_by_speaker([seg], [])[0].speaker is None  # --sense-parlants


def test_merge_keeps_speakers_apart_and_respects_gaps(tr):
    S = tr.Segment
    segs = [S(0, 2, "Hola,", "A"), S(2.2, 4, "bona nit.", "A"), S(4.1, 6, "Gràcies.", "B"), S(9, 10, "Seguim.", "B")]
    merged = tr.merge_turns(segs)
    assert [(s.speaker, s.text) for s in merged] == [("A", "Hola, bona nit."), ("B", "Gràcies."), ("B", "Seguim.")]
    long = [S(i * 10.0, i * 10.0 + 9.5, f"tros {i}", "A") for i in range(5)]
    assert all(s.end - s.start <= tr.MAX_SEGMENT_S for s in tr.merge_turns(long))


def test_vtt_and_json_are_read_by_the_validator_with_speakers(tr):
    S = tr.Segment
    segs = [
        S(1.0, 6.0, "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.", "SPEAKER_00"),
        S(7.25, 12.0, "Fals: és del 14% <i>i</i> & més.", "SPEAKER_01"),
        S(13.0, 14.0, "Gràcies.", "SPEAKER_00"),
    ]
    vtt = tr.to_vtt(segs)
    assert vtt.startswith("WEBVTT") and "00:00:07.250 --> 00:00:12.000" in vtt and "&lt;i&gt;" in vtt
    cues, fmt = parse_transcript(vtt)
    assert fmt == "vtt_srt" and [c.speaker for c in cues] == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"]
    assert cues[1].text == "Fals: és del 14% <i>i</i> & més." and cues[1].start_s == 7.25
    assert [g.speaker for g in group_cues(cues)] == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"]

    cues, fmt = parse_transcript(tr.to_json(segs, {"language": "ca", "model": "m"}))
    assert fmt == "json" and speakers_in(cues) == [("SPEAKER_00", 2), ("SPEAKER_01", 1)]


def test_cli_defaults(tr):
    a = tr.parse_args(["debat.mp4"])
    assert a.idioma == "ca" and a.format == "vtt" and not a.sense_parlants and a.dispositiu == "auto"
    assert tr.default_model("ca") == "projecte-aina/faster-whisper-large-v3-ca-3catparla"
    assert tr.default_model("es") == tr.default_model("fr") == "large-v3"
    assert tr.is_url("https://www.youtube.com/watch?v=x") and not tr.is_url("C:\\videos\\debat.mp4")
    assert tr.vtt_time(3725.5) == "01:02:05.500"


class FakeAPI:
    def __init__(self, jobs):
        self.jobs, self.results, self.failures, self.base = list(jobs), [], [], "https://dada.example/api/transcription/worker"

    def claim(self):
        return self.jobs.pop(0) if self.jobs else None

    def heartbeat(self, job_id):
        pass

    def result(self, job_id, vtt):
        self.results.append((job_id, vtt))
        return 204

    def fail(self, job_id, error):
        self.failures.append((job_id, error))


def test_worker_loop_sends_results_and_reports_errors(tr):
    args = tr.parse_args(["--treballador", "--servidor", "https://dada.example"])
    api = FakeAPI([{"id": "a1", "url": "https://youtu.be/x", "language": "ca"}, {"id": "b2", "url": "https://bad", "language": "es"}])

    def work(job):
        if job["id"] == "b2":
            raise RuntimeError("yt-dlp: HTTP 403")
        return "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v SPEAKER_00>Hola.\n"

    assert tr.run_worker(api, args, once=True, work=work) == 1
    assert tr.run_worker(api, args, once=True, work=work) == 0
    assert api.results[0][0] == "a1" and api.failures == [("b2", "RuntimeError: yt-dlp: HTTP 403")]
    assert tr.run_worker(api, args, once=True, work=work) == 0  # cua buida: torna sense esperar


def test_worker_api_refuses_plain_http_servers(tr):
    with pytest.raises(SystemExit):
        tr.WorkerAPI("http://dada.example", "t" * 30)
    assert tr.WorkerAPI("https://dada.example/", "t" * 30).base == "https://dada.example/api/transcription/worker"


def test_worker_api_posts_with_bearer_token(tr):
    import io

    seen = []

    class Resp(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout):
        seen.append((req.full_url, req.get_header("Authorization"), req.data))
        return Resp(b'{"id": "j", "url": "https://youtu.be/x", "language": "ca", "lease_s": 60}')

    api = tr.WorkerAPI("https://dada.example", "t" * 30, opener=opener)
    assert api.claim()["id"] == "j"
    assert seen[0][0].endswith("/worker/claim") and seen[0][1] == "Bearer " + "t" * 30


def test_ai_job_runs_each_item_and_reports_failures_as_empty(tr):
    sent = {}

    class API:
        def ai_result(self, job_id, model, items):
            sent.update(job=job_id, model=model, items=items)
            return 200

    job = {"id": "j1", "kind": "claim_context", "system": "S", "schema": {"type": "object"},
           "items": [{"id": "1", "user": "u1"}, {"id": "2", "user": "u2"}]}

    def call(system, user, schema):
        if user == "u2":
            raise TimeoutError("ollama lent")
        return {"nuance": "cap", "system": system}

    assert tr.run_ai_job(API(), job, "dada-context", call=call) == 200
    assert sent["model"] == "dada-context" and sent["items"] == [{"id": "1", "output": {"nuance": "cap", "system": "S"}}, {"id": "2", "output": None}]


def test_ollama_json_builds_a_deterministic_schema_request(tr):
    import io
    import json as _json

    seen = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout):
        seen["body"] = _json.loads(req.data)
        return Resp(_json.dumps({"message": {"content": '{"nuance": "cap"}'}}).encode())

    assert tr.ollama_json("S", "U", {"type": "object"}, "m", host="http://localhost:11434", opener=opener) == {"nuance": "cap"}
    assert seen["body"]["format"] == {"type": "object"} and seen["body"]["options"]["temperature"] == 0 and not seen["body"]["stream"]
    assert tr.parse_args(["--treballador"]).model_ia == tr.DEFAULT_AI_MODEL


def test_decode_audio_file_uses_pyav_without_metadata_errors(tr, monkeypatch, tmp_path):
    """faster_whisper.decode_audio passa `metadata_errors=` a av.open i PyAV ≥ 17 el rebutja: decodifiquem nosaltres."""
    import types

    import numpy as np

    calls = {}

    class Frame:
        def __init__(self, data):
            self.data = data

        def to_ndarray(self):
            return np.array([self.data], dtype=np.int16)  # format s16 mono empaquetat: forma (1, n)

    class Resampler:
        def __init__(self, format, layout, rate):
            calls["resampler"] = (format, layout, rate)

        def resample(self, frame):
            return [Frame([16384, -16384])] if frame is None else [Frame(frame)]

    class Container:
        streams = types.SimpleNamespace(audio=["a0"])

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def decode(self, stream):
            assert stream == "a0"
            return [[0, 32767], [-32768]]

    def fake_open(path, **kwargs):
        calls["open"] = kwargs
        return Container()

    monkeypatch.setitem(sys.modules, "av", types.SimpleNamespace(open=fake_open, AudioResampler=Resampler))
    audio = tr.decode_audio_file(tmp_path / "x.mp3")
    assert calls["open"] == {"mode": "r"}  # cap `metadata_errors`
    assert calls["resampler"] == ("s16", "mono", 16000)
    assert audio.dtype == np.float32 and audio.tolist() == [0.0, 32767 / 32768, -1.0, 0.5, -0.5]


def test_gpu_library_error_falls_back_to_cpu(tr, monkeypatch):
    calls = []

    def once(audio, model, language, device, compute):
        calls.append((device, compute))
        if device == "cuda":
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return ["seg"], "ca"

    monkeypatch.setattr(tr, "_transcribe_once", once)
    assert tr.transcribe(None, "m", "ca", "cuda", "int8_float16") == (["seg"], "ca")
    assert calls == [("cuda", "int8_float16"), ("cpu", "int8")]
    assert tr.is_gpu_library_error(RuntimeError("Could not load library cudnn_ops64_9.dll"))

    def broken(*a):
        raise ValueError("fitxer d'àudio malmès")

    monkeypatch.setattr(tr, "_transcribe_once", broken)
    with pytest.raises(ValueError):  # els altres errors no s'amaguen
        tr.transcribe(None, "m", "ca", "cuda", "int8_float16")


def test_gpu_library_dirs_find_cuda_dlls_from_torch_or_nvidia_wheels(tr, tmp_path):
    torch_dir = tmp_path / "torch"
    (torch_dir / "lib").mkdir(parents=True)
    (torch_dir / "lib" / "cublas64_12.dll").write_bytes(b"")
    site_dir = tmp_path / "site"
    (site_dir / "nvidia" / "cudnn" / "bin").mkdir(parents=True)
    (site_dir / "nvidia" / "cudnn" / "bin" / "cudnn64_9.dll").write_bytes(b"")
    (site_dir / "nvidia" / "altres" / "bin").mkdir(parents=True)  # sense DLL de CUDA: no compta
    assert tr.gpu_library_dirs(torch_dir, [site_dir]) == [torch_dir / "lib", site_dir / "nvidia" / "cudnn" / "bin"]
    assert tr.gpu_library_dirs(tmp_path / "no-hi-es", []) == []
    assert tr.pick_device("cpu") == "cpu" and tr.pick_device("cuda") == "cuda"
    assert tr.pick_device("auto") == "cpu"  # aquí no hi ha CTranslate2 ni GPU


def test_worker_survives_network_errors(tr):
    args = tr.parse_args(["--treballador", "--servidor", "https://dada.example"])

    class Flaky(FakeAPI):
        def __init__(self):
            super().__init__([{"id": "a1", "url": "https://youtu.be/x", "language": "ca"}])
            self.claims = self.sends = 0

        def claim(self):
            self.claims += 1
            if self.claims == 1:
                raise OSError("connexió refusada")  # p. ex. el servidor s'està redesplegant
            return super().claim()

        def result(self, job_id, vtt):
            self.sends += 1
            if self.sends < 3:
                raise OSError("timed out")
            return super().result(job_id, vtt)

    api, waits = Flaky(), []
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHola.\n"
    assert tr.run_worker(api, args, once=True, work=lambda job: vtt, sleep=waits.append) == 0  # no peta: torna a provar
    assert tr.run_worker(api, args, once=True, work=lambda job: vtt, sleep=waits.append) == 1
    assert api.results == [("a1", vtt)] and api.sends == 3 and len(waits) == 2
    assert tr.send_with_retry(lambda: (_ for _ in ()).throw(OSError("x")), attempts=2, sleep=waits.append) is None


def test_worker_sends_transcript_without_speakers_if_diarization_fails(tr):
    args = tr.parse_args(["--treballador", "--servidor", "https://dada.example"])

    def no_license(*a):
        raise RuntimeError("401 Client Error: gated repo pyannote/speaker-diarization-community-1")

    assert tr.diarize_or_skip(None, "cpu", args, run=no_license) == []
    turns = [tr.Turn(0, 1, "SPEAKER_00")]
    assert tr.diarize_or_skip(None, "cpu", args, run=lambda *a: turns) == turns


def test_youtube_bot_check_gives_a_clear_message_and_cookies_are_passed(tr, tmp_path, monkeypatch):
    raw = ("\x1b[0;31mERROR:\x1b[0m [youtube] I5bj2PS7Di0: Sign in to confirm you’re not a bot. Use --cookies-from-browser or "
           "--cookies for the authentication.")
    msg = tr.explain_download_error(RuntimeError(raw))
    assert msg.startswith("YouTube demana iniciar sessió") and "-Cookies firefox" in msg and len(msg) <= 300
    assert "\x1b" not in tr.explain_download_error(RuntimeError("\x1b[0;31mERROR:\x1b[0m Video unavailable"))
    assert "Firefox" in tr.explain_download_error(RuntimeError("Could not copy Chrome cookie database"))
    assert tr.ytdlp_options(tmp_path, "firefox")["cookiesfrombrowser"] == ("firefox",)
    both = tr.ytdlp_options(tmp_path, "firefox", "C:/galetes.txt")
    assert both["cookiefile"] == "C:/galetes.txt" and "cookiesfrombrowser" not in both
    assert "cookiesfrombrowser" not in tr.ytdlp_options(tmp_path) and "cookiefile" not in tr.ytdlp_options(tmp_path)
    assert tr.parse_args(["x", "--cookies-navegador", "edge"]).cookies_navegador == "edge"
    monkeypatch.setenv("DADA_COOKIES_NAVEGADOR", "firefox")
    assert tr.parse_args(["x"]).cookies_navegador == "firefox"

    # al treballador, l'error explicat arriba a la web sense el nom de l'excepció ni codis de color
    args = tr.parse_args(["--treballador", "--servidor", "https://dada.example"])
    api = FakeAPI([{"id": "y1", "url": "https://youtu.be/x", "language": "ca"}])

    def work(job):
        raise tr.DownloadProblem(msg)

    tr.run_worker(api, args, once=True, work=work)
    assert api.failures == [("y1", msg)]


def test_missing_browser_cookies_and_explicit_profile(tr, tmp_path):
    raw = ("could not find firefox cookies database in 'C:\\\\Users\\\\x\\\\AppData\\\\Roaming\\\\Mozilla\\\\Firefox\\\\Profiles', "
           "'C:\\\\Users\\\\x\\\\AppData\\\\Local\\\\Packages\\\\Mozilla.Firefox_n80bbvh6b1yt2\\\\LocalCache\\\\Roaming\\\\Mozilla\\\\Firefox\\\\Profiles'")
    msg = tr.explain_download_error(RuntimeError(raw))
    assert msg.startswith("No trobo les galetes de firefox") and "-PerfilCookies" in msg and len(msg) + 36 <= 300
    profile = "C:\\Users\\x\\AppData\\Roaming\\Mozilla\\Firefox\\Profiles\\abcd.default-release"
    assert tr.ytdlp_options(tmp_path, "firefox", None, profile)["cookiesfrombrowser"] == ("firefox", profile)
    assert tr.parse_args(["x", "--cookies-navegador", "firefox", "--perfil-cookies", profile]).perfil_cookies == profile
