from enum import StrEnum


class VerdictLabel(StrEnum):
    VERDADER = "Verdader"
    ENGANYOS = "Enganyós"
    FALTA_CONTEXT = "Falta context"
    DADA_IMPRECISA = "Dada imprecisa"
    NO_VERIFICABLE = "No verificable"


class SegmentSource(StrEnum):
    """Origen d'un TextSegment. Les fases 2 i 3 només afegeixen valors aquí."""

    RSS_HEADLINE = "rss_headline"
    PASTED_TEXT = "pasted_text"
    BROWSER_CAPTURE = "browser_capture"  # metadades capturades pel bookmarklet des del navegador de l'usuari
    ARTICLE_URL = "article_url"  # Fase 2
    VIDEO_TRANSCRIPT = "video_transcript"  # Fase 2
    LIVE_AUDIO = "live_audio"  # Fase 3


class StatementKind(StrEnum):
    STATEMENT = "statement"
    VOTE = "vote"
