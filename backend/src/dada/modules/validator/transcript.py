"""Transcripcions amb marques de temps: parsers VTT / SRT / «m:ss text» fets a mà (sense dependències) i agrupació en segments.

La transcripció és contingut de tercers i DADES NO FIABLES: només viu en memòria durant la petició (mai no es desa).
"""

import html
import re
from dataclasses import dataclass

MAX_CUES = 20_000
TARGET_SEGMENT_CHARS = 700
MAX_SEGMENT_CHARS = 1200  # per sota dels 1500 del segmentador: un grup = un TextSegment
MAX_SEGMENT_SECONDS = 45.0

_TIME = r"(?:(\d{1,3}):)?(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?"
_TIMING_RE = re.compile(rf"^\s*{_TIME}\s*-->\s*{_TIME}")
_STAMP_ONLY_RE = re.compile(r"^\s*(?:(\d{1,3}):)?(\d{1,2}):(\d{2})\s*$")
_STAMP_TEXT_RE = re.compile(r"^\s*(?:\[|\()?(?:(\d{1,3}):)?(\d{1,2}):(\d{2})(?:\]|\))?\s+(\S.*)$")
_TAG_RE = re.compile(r"<[^>]{0,200}>")
_WS_RE = re.compile(r"\s+")
_NOISE_RE = re.compile(r"^\s*[\[(♪]\s*(música|musica|music|aplaudiments|aplausos|applause|riures|risas)\s*[\])♪]\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Cue:
    start_s: float | None
    text: str
    end_s: float | None = None


@dataclass(frozen=True)
class TimedSegment:
    """Un grup de cues consecutius que passa pel pipeline com un sol TextSegment."""

    start_s: float | None
    end_s: float | None
    text: str
    # (posició del caràcter on comença cada cue dins `text`, segon d'inici): serveix per datar una frase concreta del segment
    offsets: tuple[tuple[int, float | None], ...] = ()

    def cue_lines(self) -> list[tuple[float | None, str]]:
        """(segon, text) de cada cue original del segment: serveix per mostrar la transcripció amb una marca de temps per línia."""
        if not self.offsets:
            return [(self.start_s, self.text)]
        bounds = [off for off, _ in self.offsets] + [len(self.text) + 1]
        return [
            (start, self.text[bounds[i]:bounds[i + 1] - 1].strip())
            for i, (_, start) in enumerate(self.offsets)
            if self.text[bounds[i]:bounds[i + 1] - 1].strip()
        ]

    def start_at(self, sentence: str) -> float | None:
        """Segon on comença `sentence` dins aquest segment (el del segment si no se la troba)."""
        idx = self.text.find(sentence)
        if idx < 0:
            idx = self.text.find(sentence[:30])
        if idx < 0:
            return self.start_s
        at = self.start_s
        for off, start in self.offsets:
            if off <= idx and start is not None:
                at = start
        return at


def _secs(h: str | None, m: str, s: str, frac: str | None = None) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + (int((frac or "0").ljust(3, "0")[:3]) / 1000 if frac else 0.0)


def _clean(line: str) -> str:
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub("", line))).strip()


def parse_cues(text: str) -> list[Cue]:
    """VTT i SRT: cada línia amb `-->` obre una cue; el text és el que la segueix fins a una línia en blanc.

    Les «auto-captions» de YouTube repeteixen la línia anterior en cada cue (efecte de desplaçament): s'eliminen.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cues: list[Cue] = []
    prev_lines: list[str] = []
    i = 0
    while i < len(lines) and len(cues) < MAX_CUES:
        m = _TIMING_RE.match(lines[i])
        if not m:
            i += 1
            continue
        g = m.groups()
        start, end = _secs(*g[0:4]), _secs(*g[4:8])
        i += 1
        body: list[str] = []
        while i < len(lines) and lines[i].strip():
            line = _clean(lines[i])
            if line:
                body.append(line)
            i += 1
        fresh = [ln for ln in body if ln not in prev_lines]
        prev_lines = body or prev_lines
        joined = " ".join(fresh).strip()
        if joined and not _NOISE_RE.match(joined):
            cues.append(Cue(start, joined, end))
    return cues


def parse_timestamped_lines(text: str) -> list[Cue]:
    """Format copiat de YouTube («Mostra la transcripció»): `0:12 text` o la marca sola i el text a la línia següent."""
    cues: list[Cue] = []
    start: float | None = None
    buf: list[str] = []

    def flush() -> None:
        nonlocal start, buf
        joined = _clean(" ".join(buf))
        if start is not None and joined and not _NOISE_RE.match(joined):
            cues.append(Cue(start, joined))
        start, buf = None, []

    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if len(cues) >= MAX_CUES:
            break
        only = _STAMP_ONLY_RE.match(raw)
        inline = _STAMP_TEXT_RE.match(raw)
        if only and int(only.group(3)) < 60:
            flush()
            start = _secs(*only.groups(), None)
        elif inline and int(inline.group(3)) < 60:
            flush()
            start = _secs(*inline.groups()[:3], None)
            buf = [inline.group(4)]
        elif raw.strip() and start is not None:
            buf.append(raw)
    flush()
    return cues


def parse_plain(text: str) -> list[Cue]:
    """Text sense marques de temps: un paràgraf = una cue sense temps."""
    return [Cue(None, c) for p in re.split(r"\n\s*\n", text) if (c := _clean(p))][:MAX_CUES]


def parse_transcript(text: str) -> tuple[list[Cue], str]:
    """Detecta el format. Retorna (cues, format) amb format = vtt_srt | timestamped | plain."""
    if any(_TIMING_RE.match(ln) for ln in text.splitlines()):
        return parse_cues(text), "vtt_srt"
    stamped = parse_timestamped_lines(text)
    if len(stamped) >= 2:
        return stamped, "timestamped"
    return parse_plain(text), "plain"


def group_cues(cues: list[Cue]) -> list[TimedSegment]:
    """Agrupa cues consecutius en segments de ~700 caràcters / 45 s com a màxim. Sense temps: un segment per cue (agrupats per mida)."""
    out: list[TimedSegment] = []
    buf: list[str] = []
    starts: list[float | None] = []
    start: float | None = None
    last_end: float | None = None
    size = 0

    def flush() -> None:
        nonlocal buf, starts, start, last_end, size
        if buf:
            offsets, pos = [], 0
            for piece, st in zip(buf, starts, strict=True):
                offsets.append((pos, st))
                pos += len(piece) + 1
            out.append(TimedSegment(start, last_end, " ".join(buf), tuple(offsets)))
        buf, starts, start, last_end, size = [], [], None, None, 0

    for cue in cues:
        text = cue.text if len(cue.text) <= MAX_SEGMENT_CHARS else cue.text[:MAX_SEGMENT_CHARS].rsplit(" ", 1)[0]
        too_long = size + len(text) + 1 > MAX_SEGMENT_CHARS
        too_old = (
            buf and start is not None and cue.start_s is not None and cue.start_s - start > MAX_SEGMENT_SECONDS
        )
        if buf and (too_long or too_old or size >= TARGET_SEGMENT_CHARS):
            flush()
        if not buf:
            start = cue.start_s
        buf.append(text)
        starts.append(cue.start_s)
        size += len(text) + 1
        last_end = cue.end_s if cue.end_s is not None else cue.start_s
    flush()
    return out


def format_timestamp(seconds: float | None) -> str:
    if seconds is None:
        return ""
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"
