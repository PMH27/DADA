"""Vídeos de YouTube: identificació estricta de l'enllaç i adaptadors de transcripció.

Per defecte (`YOUTUBE_TRANSCRIPT_BACKEND=none`) DADA NO baixa res de YouTube: la transcripció la facilita la persona
(enganxada o pujada com a .vtt/.srt/text) i, en mode demo, un adaptador `mock` serveix transcripcions de fixtures.
Un adaptador automàtic exigiria passar per `guardian` i un ADR nou (l'única biblioteca revisada, `youtube-transcript-api`,
s'identifica com a client Android de YouTube i accepta el consentiment de cookies per l'usuari: veredicte GROC, no instal·lada).
"""

import json
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from dada.core.config import Settings
from dada.modules.validator.transcript import Cue, parse_transcript

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_DEMO_ID_RE = re.compile(r"^demo-[a-z0-9-]{1,40}$")
_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"}
_SHORT_HOSTS = {"youtu.be"}


class TranscriptUnavailable(Exception):
    """No hi ha transcripció automàtica disponible (el missatge és per a la persona)."""


@dataclass
class VideoTranscript:
    video_id: str
    cues: list[Cue]
    title: str = ""
    channel: str | None = None
    language: str | None = None
    origin: str = "mock"  # mock | uploaded | pasted


def parse_video_id(url: str) -> str | None:
    """Id de vídeo d'una URL de YouTube (allowlist estricta de dominis). None si no ho és. En demo, accepta `demo-…` com a id."""
    url = (url or "").strip()
    if _DEMO_ID_RE.match(url):
        return url
    if len(url) > 500:
        return None
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or parts.username or parts.password:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    host = host[4:] if host.startswith("www.") else host
    candidate: str | None = None
    if host in _SHORT_HOSTS:
        candidate = parts.path.strip("/").split("/")[0]
    elif host in _HOSTS:
        segs = [s for s in parts.path.split("/") if s]
        if parts.path.rstrip("/") == "/watch":
            candidate = (parse_qs(parts.query).get("v") or [""])[0]
        elif len(segs) >= 2 and segs[0] in {"embed", "shorts", "live", "v"}:
            candidate = segs[1]
    return candidate if candidate and _VIDEO_ID_RE.match(candidate) else None


def watch_url(video_id: str, start_s: float | None = None) -> str | None:
    """Enllaç per obrir el vídeo al segon indicat (es mostra com a enllaç; mai no es carrega cap script de YouTube)."""
    if not _VIDEO_ID_RE.match(video_id):
        return None
    suffix = f"&t={int(start_s)}s" if start_s else ""
    return f"https://www.youtube.com/watch?v={video_id}{suffix}"


class MockTranscriptAdapter:
    """Mode demo: transcripcions sintètiques de `data/fixtures/validator/` (cap petició a Internet)."""

    def __init__(self, settings: Settings):
        self._dir = settings.fixtures_dir / "validator"
        try:
            self._index = json.loads((self._dir / "index.json").read_text(encoding="utf-8")).get("videos", {})
        except (OSError, ValueError):
            self._index = {}

    def fetch(self, video_id: str) -> VideoTranscript:
        entry = self._index.get(video_id)
        if not entry:
            raise TranscriptUnavailable(
                "Mode demo: només hi ha transcripcions d'exemple. Enganxa o puja la transcripció (.vtt, .srt o text amb marques de temps)."
            )
        cues, _fmt = parse_transcript((self._dir / entry["file"]).read_text(encoding="utf-8"))
        return VideoTranscript(
            video_id=video_id, cues=cues, title=entry.get("title", ""), channel=entry.get("channel"),
            language=entry.get("language"), origin="mock",
        )


class ManualOnlyAdapter:
    """`YOUTUBE_TRANSCRIPT_BACKEND=none`: DADA no baixa transcripcions de YouTube."""

    def fetch(self, video_id: str) -> VideoTranscript:  # noqa: ARG002
        raise TranscriptUnavailable(
            "DADA no baixa subtítols de YouTube automàticament. A YouTube, obre «Mostra la transcripció», copia-la i enganxa-la "
            "aquí (amb les marques de temps), o puja un fitxer .vtt/.srt. Així l'anàlisi és sobre el text que tu has obtingut."
        )


def get_transcript_adapter(settings: Settings) -> MockTranscriptAdapter | ManualOnlyAdapter:
    return MockTranscriptAdapter(settings) if settings.is_demo else ManualOnlyAdapter()
