"""Segmentació: tota entrada (titular, text enganxat, URL, transcripció, àudio) esdevé TextSegment."""

import re

from sqlmodel import Session

from dada.core.text import split_sentences
from dada.domain.enums import SegmentSource
from dada.domain.models import TextSegment

MAX_SEGMENT_CHARS = 1500

_CA = (" els ", " les ", " amb ", " què ", " i ", " és ", " això ", " dels ", " seva ", " molt ", " però ", " també ", "ç", "ny ", "l·l", " l'", " d'", " s'", " ha de ", " segons ")
_ES = (" los ", " las ", " con ", " qué ", " y ", " es ", " esto ", " pero ", " también ", " muy ", " sus ", "ñ", " según ", " también ")


def detect_language(text: str) -> str:
    """Heurística ca/es per marcadors freqüents (suficient per etiquetar; no és un detector general)."""
    t = f" {text.lower()} "
    ca = sum(t.count(m) for m in _CA)
    es = sum(t.count(m) for m in _ES)
    return "ca" if ca >= es else "es"


def split_into_segments(text: str, max_chars: int = MAX_SEGMENT_CHARS) -> list[str]:
    """Paràgrafs agrupats fins a `max_chars`; un paràgraf massa llarg es parteix per frases."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    pieces: list[str] = []
    for p in paragraphs:
        if len(p) <= max_chars:
            pieces.append(p)
            continue
        buf = ""
        for sent in split_sentences(p):
            if buf and len(buf) + len(sent) + 1 > max_chars:
                pieces.append(buf)
                buf = ""
            buf = f"{buf} {sent}".strip()
        if buf:
            pieces.append(buf)
    merged: list[str] = []
    for piece in pieces:
        if merged and len(merged[-1]) + len(piece) + 2 <= max_chars:
            merged[-1] = f"{merged[-1]}\n\n{piece}"
        else:
            merged.append(piece)
    return merged


def create_segments(
    session: Session, text: str, source_type: SegmentSource = SegmentSource.PASTED_TEXT, source_ref: str | None = None
) -> list[TextSegment]:
    """Desa els segments (la purga per retenció els elimina passat el termini: poden contenir dades personals)."""
    segments = []
    for piece in split_into_segments(text):
        seg = TextSegment(
            source_type=str(source_type), source_ref=source_ref, text=piece, language=detect_language(piece)
        )
        session.add(seg)
        segments.append(seg)
    session.flush()
    return segments
