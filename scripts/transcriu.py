#!/usr/bin/env python3
"""Transcripció LOCAL amb parlants per al validador de DADA (opció A de l'ADR 0013).

Fitxer d'àudio/vídeo o URL (YouTube i altres xarxes, via yt-dlp) → faster-whisper (model AINA per al català) →
pyannote (qui parla quan) → WebVTT amb `<v SPEAKER_00>` i/o JSON. Després es puja a DADA (Validador → Vídeo → «Puja un fitxer…»)
i s'hi assigna cada parlant a una persona («SPEAKER_00 → Pedro Sánchez») abans de verificar.

Tot passa al teu ordinador: l'àudio no surt de la màquina (només es baixen els models de Hugging Face la primera vegada).
Dependències (NO són al backend ni a la imatge del servidor): `scripts/requirements-transcriu.txt`. Vegeu
`docs/transcripcio-local.md` per instal·lar-les en un venv a part, el token de Hugging Face i l'ús de la GPU.

    python scripts/transcriu.py debat.mp4
    python scripts/transcriu.py "https://www.youtube.com/watch?v=…" --idioma es --parlants 4
    python scripts/transcriu.py entrevista.m4a --sense-parlants --format json

Les funcions pures (repartiment de paraules entre parlants, sortida VTT/JSON) no importen cap paquet pesant: es proven al
backend (`backend/tests/test_transcriu_script.py`) sense instal·lar res.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

SAMPLE_RATE = 16_000
DIARIZATION_MODEL = "pyannote/speaker-diarization-community-1"
MODELS = {  # per idioma; qualsevol altre nom o camí de model de faster-whisper també val (--model)
    "ca": "projecte-aina/faster-whisper-large-v3-ca-3catparla",
    "es": "large-v3",
    "auto": "large-v3",
}
MAX_DADA_CHARS = 400_000  # límit del validador
MAX_SEGMENT_S = 30.0      # un tros de text no s'allarga més: els segons de l'informe han de ser precisos
GAP_S = 1.5               # silenci que talla un tros encara que parli la mateixa persona


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Turn:
    start: float
    end: float
    speaker: str


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: str | None = None
    words: list[Word] = field(default_factory=list, repr=False)


# --- funcions pures (provades sense dependències) ---------------------------------------------------------------------

def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def speaker_at(start: float, end: float, turns: list[Turn], tolerance: float = 1.0) -> str | None:
    """Parlant que més se solapa amb [start, end]; si cap no s'hi solapa, el torn més proper a menys de `tolerance` segons."""
    best, best_ov = None, 0.0
    for t in turns:
        ov = _overlap(start, end, t.start, t.end)
        if ov > best_ov:
            best, best_ov = t.speaker, ov
    if best is not None:
        return best
    mid = (start + end) / 2
    near = [(min(abs(mid - t.start), abs(mid - t.end)), t.speaker) for t in turns]
    near = [x for x in near if x[0] <= tolerance]
    return min(near)[1] if near else None


def split_by_speaker(segments: list[Segment], turns: list[Turn]) -> list[Segment]:
    """Reparteix cada paraula al seu parlant i talla els trossos on canvia qui parla (un segment de Whisper pot tenir dues veus).

    Sense marques per paraula, s'assigna el segment sencer. Sense torns (diarització desactivada), es deixa tal qual."""
    if not turns:
        return [Segment(s.start, s.end, s.text.strip(), s.speaker) for s in segments if s.text.strip()]
    out: list[Segment] = []
    for seg in segments:
        if not seg.words:
            if seg.text.strip():
                out.append(Segment(seg.start, seg.end, seg.text.strip(), speaker_at(seg.start, seg.end, turns)))
            continue
        current: Segment | None = None
        for w in seg.words:
            who = speaker_at(w.start, w.end, turns) or (current.speaker if current else None)
            if current is None or who != current.speaker:
                if current and current.text.strip():
                    out.append(current)
                current = Segment(w.start, w.end, "", who)
            current.text += w.text
            current.end = w.end
        if current and current.text.strip():
            out.append(current)
    for s in out:
        s.text = " ".join(s.text.split())
    return out


def merge_turns(segments: list[Segment], max_s: float = MAX_SEGMENT_S, gap_s: float = GAP_S) -> list[Segment]:
    """Ajunta trossos seguits de la mateixa persona (frases tallades per Whisper) sense passar de `max_s` ni saltar silencis."""
    out: list[Segment] = []
    for s in segments:
        prev = out[-1] if out else None
        if prev and prev.speaker == s.speaker and s.start - prev.end <= gap_s and s.end - prev.start <= max_s:
            prev.text = f"{prev.text} {s.text}"
            prev.end = s.end
        else:
            out.append(Segment(s.start, s.end, s.text, s.speaker))
    return out


def rename_speakers(segments: list[Segment]) -> list[Segment]:
    """SPEAKER_00, SPEAKER_01… per ordre d'aparició (pyannote numera per ordre intern, no pel de la conversa)."""
    names: dict[str, str] = {}
    for s in segments:
        if s.speaker is not None and s.speaker not in names:
            names[s.speaker] = f"SPEAKER_{len(names):02d}"
    return [Segment(s.start, s.end, s.text, names.get(s.speaker) if s.speaker else None) for s in segments]


def vtt_time(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def _vtt_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_vtt(segments: list[Segment]) -> str:
    """WebVTT amb la veu de cada cue (`<v SPEAKER_00>`), el format que el validador de DADA llegeix."""
    lines = ["WEBVTT", ""]
    for s in segments:
        voice = f"<v {_vtt_escape(s.speaker).replace('>', '')}>" if s.speaker else ""
        lines += [f"{vtt_time(s.start)} --> {vtt_time(max(s.end, s.start))}", f"{voice}{_vtt_escape(s.text)}", ""]
    return "\n".join(lines)


def to_json(segments: list[Segment], meta: dict) -> str:
    return json.dumps({
        "generator": "DADA scripts/transcriu.py", **meta,
        "segments": [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text, "speaker": s.speaker} for s in segments],
    }, ensure_ascii=False, indent=1)


def default_model(language: str) -> str:
    return MODELS.get(language, MODELS["auto"])


def is_url(source: str) -> bool:
    return source.lower().startswith(("http://", "https://"))


# --- passos amb dependències (importació mandrosa) --------------------------------------------------------------------

def decode_audio_file(path: Path, sampling_rate: int = SAMPLE_RATE):
    """Àudio o vídeo → mostres float32 mono a 16 kHz, amb PyAV.

    No fem servir `faster_whisper.decode_audio`: passa `metadata_errors=` a `av.open`, una opció que les versions noves de PyAV
    (≥ 17) ja no accepten («open() got an unexpected keyword argument 'metadata_errors'»). Aquesta versió funciona amb totes."""
    import av
    import numpy as np

    chunks = []
    with av.open(str(path), mode="r") as container:
        if not container.streams.audio:
            raise SystemExit(f"El fitxer no té àudio: {path}")
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=sampling_rate)
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray())
        for out in resampler.resample(None):  # buida el que queda al remostrejador
            chunks.append(out.to_ndarray())
    if not chunks:
        raise SystemExit(f"No s'ha pogut llegir cap mostra d'àudio de {path}")
    return np.concatenate([c.reshape(-1) for c in chunks]).astype(np.float32) / 32768.0


COOKIE_BROWSERS = ("firefox", "chrome", "edge", "brave", "opera", "vivaldi", "chromium", "safari", "whale")
_ANSI = __import__("re").compile(r"\x1b\[[0-9;]*m")


def ytdlp_options(folder: Path, cookies_browser: str | None = None, cookies_file: str | None = None,
                  cookies_profile: str | None = None) -> dict:
    """Opcions de yt-dlp. YouTube de vegades demana «confirma que no ets un bot»: amb les galetes d'un navegador on tens la
    sessió de YouTube oberta (`--cookies-navegador firefox`) o un fitxer cookies.txt (`--cookies`) ho deixa baixar."""
    opts = {
        "format": "bestaudio/best", "outtmpl": str(folder / "audio.%(ext)s"), "noplaylist": True,
        "quiet": True, "no_warnings": True, "restrictfilenames": True,
        "color": {"stdout": "no_color", "stderr": "no_color"},  # sense codis de color als missatges que van a la web
    }
    if cookies_file:
        opts["cookiefile"] = cookies_file
    elif cookies_browser:
        # el perfil (nom o carpeta) és opcional: sense, yt-dlp agafa el perfil per defecte del navegador
        opts["cookiesfrombrowser"] = (cookies_browser, cookies_profile) if cookies_profile else (cookies_browser,)
    return opts


class DownloadProblem(RuntimeError):
    """Error de baixada ja explicat en català: s'envia tal qual a la web."""


def explain_download_error(exc: BaseException) -> str:
    """Missatge curt i entenedor (va a la web, ≤ 300 caràcters) per als errors de baixada més habituals."""
    text = _ANSI.sub("", str(exc)).replace("ERROR: ", "").strip()
    low = text.lower()
    if "not a bot" in low or "sign in to confirm" in low:
        return ("YouTube demana iniciar sessió (detecció de bots). Engega el treballador amb -Cookies firefox (o chrome/edge), "
                "amb la sessió de YouTube oberta en aquest navegador; o puja el fitxer d'àudio. Vegeu docs/transcripcio-local.md.")
    if "could not find" in low and "cookies database" in low:
        browser = next((b for b in COOKIE_BROWSERS if b in low), "el navegador")
        return (f"No trobo les galetes de {browser} en aquest ordinador. Obre'l, inicia sessió a youtube.com i torna-ho a provar; "
                "o tria el navegador que fas servir (-Cookies edge/chrome), indica'n el perfil (-PerfilCookies) o usa -FitxerCookies.")
    if "could not copy chrome cookie database" in low or "failed to decrypt" in low or "dpapi" in low:
        return ("No s'han pogut llegir les galetes del navegador (Chrome/Edge les protegeixen a Windows). Tanca'l del tot i torna-ho a "
                "provar, o fes servir Firefox (-Cookies firefox) o un fitxer cookies.txt (-FitxerCookies).")
    return text


def download_audio(url: str, folder: Path, cookies_browser: str | None = None, cookies_file: str | None = None,
                   cookies_profile: str | None = None) -> tuple[Path, dict]:
    """Baixa només l'àudio amb yt-dlp (sense ffmpeg: PyAV, de faster-whisper, el descodifica)."""
    import yt_dlp

    opts = ytdlp_options(folder, cookies_browser, cookies_file, cookies_profile)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = Path(ydl.prepare_filename(info))
    except Exception as exc:  # noqa: BLE001 — DownloadError, galetes il·legibles…
        raise DownloadProblem(explain_download_error(exc)) from None
    meta = {"title": info.get("title"), "channel": info.get("uploader") or info.get("channel"), "video_url": info.get("webpage_url") or url}
    return path, meta


GPU_LIBRARY_HINTS = ("cublas", "cudnn", "cudart", "cuda driver", "cuda failed", "no cuda", "cuda error")
GPU_DLL_PATTERNS = ("cublas64_*.dll", "cudnn64_*.dll")


def gpu_library_dirs(torch_dir: Path | None = None, site_dirs: list[Path] | None = None) -> list[Path]:
    """Carpetes amb les DLL de CUDA 12 (cuBLAS, cuDNN) que porten els paquets pip: el PyTorch amb CUDA (`torch/lib`,
    `scripts/requirements-gpu.txt`) o els paquets `nvidia-*-cu12` (`nvidia/*/bin`). No importa torch (és lent)."""
    import importlib.util
    import site

    if torch_dir is None:
        spec = importlib.util.find_spec("torch")
        torch_dir = Path(spec.origin).parent if spec and spec.origin else None
    if site_dirs is None:
        site_dirs = [Path(d) for d in [*site.getsitepackages(), site.getusersitepackages()]]
    candidates = [torch_dir / "lib"] if torch_dir else []
    for root in site_dirs:
        candidates += sorted((root / "nvidia").glob("*/bin"))
    return [d for d in dict.fromkeys(candidates) if d.is_dir() and any(any(d.glob(pat)) for pat in GPU_DLL_PATTERNS)]


def enable_gpu_libraries() -> list[Path]:
    """A Windows, fa visibles les DLL de CUDA a CTranslate2 (faster-whisper) abans d'importar-lo: sense això, encara que
    hi siguin, surt «Library cublas64_12.dll is not found». A Linux/macOS no cal (no fa res)."""
    if os.name != "nt":
        return []
    dirs = gpu_library_dirs()
    for d in dirs:
        os.add_dll_directory(str(d))
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
    return dirs


def pick_device(requested: str) -> str:
    """`auto` → `cuda` si CTranslate2 veu una GPU de NVIDIA; si no, `cpu`."""
    if requested != "auto":
        return requested
    try:
        import ctranslate2

        return "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    except Exception:  # noqa: BLE001
        return "cpu"


def is_gpu_library_error(exc: BaseException) -> bool:
    """Error de les llibreries de NVIDIA (p. ex. «Library cublas64_12.dll is not found»): es pot continuar amb la CPU."""
    return any(h in str(exc).lower() for h in GPU_LIBRARY_HINTS)


def transcribe(audio, model_name: str, language: str, device: str, compute_type: str) -> tuple[list[Segment], str]:
    """Transcriu amb la GPU si es pot; si hi falten les llibreries de CUDA 12 (cuBLAS/cuDNN), continua amb la CPU."""
    try:
        return _transcribe_once(audio, model_name, language, device, compute_type)
    except Exception as exc:  # noqa: BLE001
        if device != "cuda" or not is_gpu_library_error(exc):
            raise
        print(f"\nLa GPU no es pot fer servir ({exc}). Continuo amb la CPU (més lent). Per fer servir la GPU, vegeu "
              "docs/transcripcio-local.md («GPU NVIDIA»).", file=sys.stderr, flush=True)
        return _transcribe_once(audio, model_name, language, "cpu", "int8")


def _transcribe_once(audio, model_name: str, language: str, device: str, compute_type: str) -> tuple[list[Segment], str]:
    from faster_whisper import WhisperModel

    print(f"Carregant el model {model_name} (la primera vegada es baixa: uns 3 GB, sense barra de progrés; pot trigar minuts)…",
          file=sys.stderr, flush=True)
    model = WhisperModel(model_name, device=device, compute_type=compute_type)
    segments, info = model.transcribe(
        audio, language=None if language == "auto" else language, vad_filter=True, word_timestamps=True, beam_size=5,
    )
    out = []
    for seg in segments:  # generador: la transcripció es fa aquí
        words = [Word(w.start, w.end, w.word) for w in (seg.words or [])]
        out.append(Segment(seg.start, seg.end, seg.text, None, words))
        print(f"\r  {vtt_time(seg.end)} transcrit", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    del model  # allibera la GPU abans de la diarització (4 GB de VRAM no donen per a tots dos models alhora)
    return out, info.language


def diarize(audio, device: str, num: int | None, min_n: int | None, max_n: int | None) -> list[Turn]:
    os.environ.setdefault("PYANNOTE_METRICS_ENABLED", "0")  # sense telemetria
    import torch
    from pyannote.audio import Pipeline

    token = os.environ.get("HF_TOKEN")
    if not token:
        try:  # també val el token desat amb «hf auth login»
            from huggingface_hub import get_token

            token = get_token()
        except Exception:  # noqa: BLE001
            token = None
    if not token:
        raise RuntimeError("Falta HF_TOKEN (token de lectura de Hugging Face, amb la llicència del model acceptada). "
                         "Vegeu docs/transcripcio-local.md o useu --sense-parlants.")
    pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL, token=token)
    if device in ("cuda", "auto") and torch.cuda.is_available():
        pipeline.to(torch.device("cuda"))
        where = "GPU"
    else:
        where = "CPU"
        if device == "cuda":  # el PyTorch per defecte de Windows és només CPU: cal el de CUDA (requirements-gpu.txt)
            print("  (pyannote va amb la CPU: aquest PyTorch no té CUDA; vegeu «GPU NVIDIA» a docs/transcripcio-local.md)",
                  file=sys.stderr, flush=True)
    print(f"Separant parlants amb pyannote ({where}; amb CPU pot trigar tant com la transcripció)…", file=sys.stderr, flush=True)
    kwargs = {k: v for k, v in {"num_speakers": num, "min_speakers": min_n, "max_speakers": max_n}.items() if v}
    waveform = {"waveform": torch.from_numpy(audio).unsqueeze(0), "sample_rate": SAMPLE_RATE}
    try:
        from pyannote.audio.pipelines.utils.hook import ProgressHook
    except ImportError:  # pragma: no cover - depèn de la versió de pyannote
        result = pipeline(waveform, **kwargs)
    else:
        with ProgressHook() as hook:
            result = pipeline(waveform, hook=hook, **kwargs)
    # pyannote 4: la versió «exclusiva» (un sol parlant alhora) encaixa millor amb les paraules de la transcripció
    annotation = getattr(result, "exclusive_speaker_diarization", None) or getattr(result, "speaker_diarization", result)
    return [Turn(t.start, t.end, str(spk)) for t, _, spk in annotation.itertracks(yield_label=True)]


def diarize_or_skip(audio, device: str, args: argparse.Namespace, run=None) -> list[Turn]:
    """En mode treballador, un error de pyannote (token, llicència no acceptada, memòria…) no ha de llençar una
    transcripció que ja ha costat minuts: s'envia sense parlants i s'explica per què a la consola."""
    try:
        return (run or diarize)(audio, device, args.parlants, args.min_parlants, args.max_parlants)
    except Exception as exc:  # noqa: BLE001
        print(f"\n  ⚠ No s'han pogut separar els parlants ({type(exc).__name__}: {exc}). Envio la transcripció sense "
              "parlants. Comprova el token de Hugging Face i que has acceptat les condicions de "
              f"https://huggingface.co/{DIARIZATION_MODEL}", file=sys.stderr, flush=True)
        return []


# --- mode treballador: l'ordinador fa les feines que la web li encarrega (ADR 0015) -------------------------------------

class WorkerAPI:
    """Client mínim (només biblioteca estàndard) dels endpoints `/api/transcription/worker/*`. L'ordinador sempre inicia la
    connexió cap al servidor: no cal obrir cap port ni exposar res a Internet."""

    def __init__(self, server: str, token: str, opener=None):
        import urllib.request

        if not server.lower().startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise SystemExit("El servidor ha de ser https:// (o localhost per provar).")
        self.base = server.rstrip("/") + "/api/transcription/worker"
        self.token = token
        self._open = opener or urllib.request.urlopen

    def _post(self, path: str, body: dict | None = None) -> tuple[int, dict | None]:
        import urllib.error
        import urllib.request

        data = json.dumps(body or {}).encode()
        req = urllib.request.Request(self.base + path, data=data, method="POST", headers={
            "Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
            "User-Agent": "DADA-treballador/0.1 (transcripcio local)",
        })
        try:
            with self._open(req, timeout=60) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise SystemExit("El servidor ha rebutjat el token (DADA_WORKER_TOKEN).") from exc
            return exc.code, None

    def claim(self) -> dict | None:
        status, body = self._post("/claim")
        return body if status == 200 and body else None

    def heartbeat(self, job_id: str) -> None:
        self._post(f"/jobs/{job_id}/heartbeat")

    def result(self, job_id: str, vtt: str) -> int:
        return self._post(f"/jobs/{job_id}/result", {"vtt": vtt})[0]

    def fail(self, job_id: str, error: str) -> None:
        self._post(f"/jobs/{job_id}/fail", {"error": error[:300]})

    # --- feines d'IA local (ADR 0017): mateix token, ruta /api/ai/worker ---
    def _ai(self, path: str, body: dict | None = None) -> tuple[int, dict | None]:
        base = self.base
        self.base = base.replace("/api/transcription/worker", "/api/ai/worker")
        try:
            return self._post(path, body)
        finally:
            self.base = base

    def claim_ai(self) -> dict | None:
        status, body = self._ai("/claim")
        return body if status == 200 and body else None

    def ai_heartbeat(self, job_id: str) -> None:
        self._ai(f"/jobs/{job_id}/heartbeat")

    def ai_result(self, job_id: str, model: str, items: list[dict]) -> int:
        return self._ai(f"/jobs/{job_id}/result", {"model": model, "items": items})[0]

    def ai_fail(self, job_id: str, error: str) -> None:
        self._ai(f"/jobs/{job_id}/fail", {"error": error[:300]})


OLLAMA = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
DEFAULT_AI_MODEL = os.environ.get("DADA_OLLAMA_MODEL", "qwen3:4b-instruct")


def ollama_ready(host: str = OLLAMA, opener=None) -> bool:
    import urllib.request

    try:
        with (opener or urllib.request.urlopen)(f"{host}/api/tags", timeout=3) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def ollama_json(system: str, user: str, schema: dict, model: str, host: str = OLLAMA, opener=None) -> dict:
    """Una crida a Ollama amb sortida JSON restringida a l'esquema i temperatura 0 (reproduïble)."""
    import urllib.request

    body = {"model": model, "stream": False, "format": schema, "options": {"temperature": 0},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    req = urllib.request.Request(f"{host}/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with (opener or urllib.request.urlopen)(req, timeout=300) as r:
        return json.loads(json.loads(r.read())["message"]["content"])


def run_ai_job(api: WorkerAPI, job: dict, model: str, call=None) -> int:
    """Fa tots els elements d'una feina d'IA i envia els resultats; un element que falla s'envia buit (el servidor el descarta)."""
    call = call or (lambda system, user, schema: ollama_json(system, user, schema, model))
    out = []
    for item in job.get("items", []):
        try:
            out.append({"id": item["id"], "output": call(job["system"], item["user"], job["schema"])})
        except Exception as exc:  # noqa: BLE001
            print(f"  · element {item.get('id')}: {exc}", file=sys.stderr)
            out.append({"id": item["id"], "output": None})
    return api.ai_result(job["id"], model, out)


def transcribe_to_vtt(source: str, language: str, args: argparse.Namespace) -> tuple[str, dict]:
    """Tot el procés local per a una font (fitxer o URL): retorna (WebVTT amb parlants, metadades)."""

    device = pick_device(args.dispositiu)
    compute = args.precisio or ("int8_float16" if device == "cuda" else "int8")
    model_name = args.model or default_model(language)
    with tempfile.TemporaryDirectory(prefix="dada-transcriu-") as tmp:
        if is_url(source):
            print("  Baixant l'àudio…", file=sys.stderr, flush=True)
            path, meta = download_audio(source, Path(tmp), args.cookies_navegador, args.cookies, args.perfil_cookies)
        else:
            path = Path(source)
            if not path.is_file():
                raise SystemExit(f"No existeix el fitxer: {path}")
            meta = {"title": path.stem}
        audio = decode_audio_file(path)
    print(f"  Transcrivint {vtt_time(len(audio) / SAMPLE_RATE)} d'àudio amb {model_name} ({device}, {compute})…",
          file=sys.stderr, flush=True)
    segments, detected = transcribe(audio, model_name, language, device, compute)
    turns = [] if args.sense_parlants else diarize_or_skip(audio, device, args)
    final = rename_speakers(merge_turns(split_by_speaker(segments, turns)))
    meta |= {"language": detected, "model": model_name, "diarization": DIARIZATION_MODEL if turns else None}
    return to_vtt(final), meta


def send_with_retry(send, *, attempts: int = 4, wait_s: float = 15.0, sleep=None) -> int | None:
    """Una transcripció de mitja hora no s'ha de perdre per un tall de xarxa en enviar-la: es reprova uns quants cops."""
    import time

    sleep = sleep or time.sleep
    for i in range(attempts):
        try:
            return send()
        except OSError as exc:
            print(f"  (no s'ha pogut enviar: {exc}; reprovo…)", file=sys.stderr)
            if i < attempts - 1:
                sleep(wait_s)
    return None


def run_worker(api: WorkerAPI, args: argparse.Namespace, *, once: bool = False, sleep=None, work=None) -> int:
    """Bucle: demana feina, la fa, retorna el resultat. `work` i `sleep` es poden substituir als tests."""
    import threading
    import time

    sleep = sleep or time.sleep
    work = work or (lambda job: transcribe_to_vtt(job["url"], job.get("language", "ca"), args)[0])
    done = 0
    print(f"Treballador connectat a {api.base} (Ctrl+C per aturar).", file=sys.stderr)
    while True:
        try:
            job = api.claim()
        except OSError as exc:  # sense xarxa, servidor reiniciant-se…: s'espera i es torna a provar, no s'atura
            print(f"Sense connexió amb el servidor ({exc}); torno a provar d'aquí a {args.interval:.0f} s…", file=sys.stderr)
            if once:
                return done
            sleep(args.interval)
            continue
        if job is None:
            if not getattr(args, "sense_ia", True) and ollama_ready():
                ai_job = api.claim_ai()
                if ai_job is not None:
                    print(f"Feina d'IA {ai_job['id'][:8]} ({ai_job['kind']}, {len(ai_job.get('items', []))} elements)", file=sys.stderr)
                    try:
                        print(f"  → enviada (HTTP {run_ai_job(api, ai_job, args.model_ia)})", file=sys.stderr)
                    except Exception as exc:  # noqa: BLE001
                        api.ai_fail(ai_job["id"], f"{type(exc).__name__}: {exc}")
                    continue
            if once:
                return done
            sleep(args.interval)
            continue
        print(f"Feina {job['id'][:8]}: {job['url']}", file=sys.stderr)
        stop = threading.Event()

        def beat(job_id: str = job["id"], stop: threading.Event = stop) -> None:
            while not stop.wait(60):
                try:
                    api.heartbeat(job_id)
                except OSError:  # un tall de xarxa no ha d'aturar el senyal: es reprova al minut següent
                    pass

        threading.Thread(target=beat, daemon=True).start()
        try:
            vtt = work(job)
        except Exception as exc:  # noqa: BLE001 — qualsevol error es retorna al servidor i el bucle continua
            try:
                msg = str(exc) if isinstance(exc, DownloadProblem) else f"{type(exc).__name__}: {exc}"
                api.fail(job["id"], _ANSI.sub("", msg))
            except OSError:
                pass  # si no es pot avisar, la feina torna a la cua sola quan caduca el termini
            print(f"  → error: {exc}", file=sys.stderr)
        else:
            status = send_with_retry(lambda job_id=job["id"], text=vtt: api.result(job_id, text), sleep=sleep)
            print(f"  → enviada (HTTP {status})" if status else "  → no s'ha pogut enviar (sense connexió)", file=sys.stderr)
            done += 1 if status and status < 300 else 0
        finally:
            stop.set()
        if once:
            return done


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Transcripció local amb parlants per al validador de DADA.")
    p.add_argument("font", nargs="?", help="fitxer d'àudio/vídeo o URL (YouTube, X, TikTok…); no cal amb --treballador")
    p.add_argument("--treballador", action="store_true",
                   help="fes les feines que encarrega la web (cal --servidor i la variable DADA_WORKER_TOKEN)")
    p.add_argument("--servidor", help="adreça de l'API de DADA, p. ex. https://dada-api-production-d32d48d7.up.railway.app")
    p.add_argument("--interval", type=float, default=15.0, help="segons entre consultes quan no hi ha feina")
    p.add_argument("--sense-ia", action="store_true", help="no facis les feines d'IA local (matís de context i enfocament)")
    p.add_argument("--model-ia", default=DEFAULT_AI_MODEL, help="model d'Ollama per a les feines d'IA (per defecte qwen3:4b-instruct; "
                   "un cop entrenat, dada-context)")
    p.add_argument("--idioma", default="ca", help="ca (per defecte), es, auto o un codi de Whisper")
    p.add_argument("--model", help="model de faster-whisper (per defecte: AINA per al català, large-v3 per a la resta)")
    p.add_argument("--parlants", type=int, help="nombre exacte de parlants, si se sap (millora la diarització)")
    p.add_argument("--min-parlants", type=int)
    p.add_argument("--max-parlants", type=int)
    p.add_argument("--sense-parlants", action="store_true", help="no separa parlants (no cal token de Hugging Face)")
    p.add_argument("--format", choices=["vtt", "json", "tots"], default="vtt")
    p.add_argument("--sortida", type=Path, default=Path("."), help="carpeta on es desa el resultat")
    p.add_argument("--dispositiu", choices=["auto", "cuda", "cpu"], default="auto")
    p.add_argument("--cookies-navegador", choices=COOKIE_BROWSERS, default=os.environ.get("DADA_COOKIES_NAVEGADOR") or None,
                   help="llegeix les galetes de YouTube d'aquest navegador (si YouTube demana «confirma que no ets un bot»)")
    p.add_argument("--perfil-cookies", default=os.environ.get("DADA_COOKIES_PERFIL") or None,
                   help="perfil del navegador (nom o carpeta) d'on es llegeixen les galetes; per defecte, el principal")
    p.add_argument("--cookies", default=os.environ.get("DADA_COOKIES_FITXER") or None,
                   help="fitxer cookies.txt (format Netscape) amb les galetes de YouTube; té prioritat sobre --cookies-navegador")
    p.add_argument("--precisio", default=None, help="compute_type de faster-whisper (per defecte int8_float16 a GPU, int8 a CPU)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # Windows sense mode desenvolupador: avís inofensiu
    if args.dispositiu != "cpu":
        for d in enable_gpu_libraries():
            print(f"Llibreries de CUDA: {d}", file=sys.stderr)
    if args.treballador:
        token = os.environ.get("DADA_WORKER_TOKEN", "")
        if not args.servidor or len(token) < 24:
            raise SystemExit("Mode treballador: cal --servidor i la variable DADA_WORKER_TOKEN (≥ 24 caràcters).")
        return run_worker(WorkerAPI(args.servidor, token), args)
    if not args.font:
        raise SystemExit("Indica un fitxer o una URL (o usa --treballador).")

    device = pick_device(args.dispositiu)
    compute = args.precisio or ("int8_float16" if device == "cuda" else "int8")
    model_name = args.model or default_model(args.idioma)

    with tempfile.TemporaryDirectory(prefix="dada-transcriu-") as tmp:
        meta: dict = {}
        if is_url(args.font):
            print("Baixant l'àudio (només per a ús personal de verificació; respecta les condicions de la plataforma)…", file=sys.stderr)
            path, meta = download_audio(args.font, Path(tmp), args.cookies_navegador, args.cookies, args.perfil_cookies)
        else:
            path = Path(args.font)
            if not path.is_file():
                raise SystemExit(f"No existeix el fitxer: {path}")
            meta = {"title": path.stem}
        audio = decode_audio_file(path)

    print(f"Transcrivint amb {model_name} ({device}, {compute})…", file=sys.stderr)
    segments, language = transcribe(audio, model_name, args.idioma, device, compute)
    turns: list[Turn] = []
    if not args.sense_parlants:
        turns = diarize(audio, device, args.parlants, args.min_parlants, args.max_parlants)
    final = rename_speakers(merge_turns(split_by_speaker(segments, turns)))

    meta |= {"language": language, "model": model_name, "diarization": None if args.sense_parlants else DIARIZATION_MODEL}
    args.sortida.mkdir(parents=True, exist_ok=True)
    stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in (meta.get("title") or "transcripcio"))[:60] or "transcripcio"
    written = []
    if args.format in ("vtt", "tots"):
        written.append(args.sortida / f"{stem}.dada.vtt")
        written[-1].write_text(to_vtt(final), encoding="utf-8")
    if args.format in ("json", "tots"):
        written.append(args.sortida / f"{stem}.dada.json")
        written[-1].write_text(to_json(final, meta), encoding="utf-8")
    speakers = sorted({s.speaker for s in final if s.speaker})
    print(f"Fet: {len(final)} trossos, {len(speakers)} parlants ({', '.join(speakers) or '—'}).", file=sys.stderr)
    for w in written:
        size = len(w.read_text(encoding="utf-8"))
        warn = f"  ⚠ més de {MAX_DADA_CHARS:,} caràcters: DADA no l'acceptarà sencer, talla'l" if size > MAX_DADA_CHARS else ""
        print(f"  → {w}{warn}", file=sys.stderr)
    if meta.get("video_url"):
        print(f"  Enllaç del vídeo per a DADA: {meta['video_url']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
