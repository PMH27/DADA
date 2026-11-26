"""Enfocament d'un titular (vista «Com s'explica»): classificació determinista per regles (`config/focus.yaml`).

Cap IA generativa: el mateix text dona sempre el mateix resultat, i es retornen els termes que han activat cada enfocament
(auditable). Són llistes de paraules: les etiquetes són APROXIMADES (veure docs/ai-act/com-s-explica.md).
"""

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel

from dada.core.config import get_settings
from dada.core.synonyms import Synonyms, synonyms
from dada.core.text import normalize, words

INDETERMINAT = "indeterminat"


class FocusOut(BaseModel):
    primary: str  # id de l'enfocament principal, o «indeterminat»
    primary_label: str
    secondary: list[str] = []  # ids d'altres enfocaments que també arriben al mínim
    scores: dict[str, float] = {}
    matched: dict[str, list[str]] = {}  # enfocament -> termes/expressions que l'han activat
    engine: str = "rules"
    approximate: bool = True


@dataclass(frozen=True)
class _Focus:
    id: str
    label: str
    description: str
    terms: frozenset[str]
    stems: tuple[str, ...]
    phrases: tuple[str, ...]
    patterns: tuple[tuple[str, re.Pattern[str]], ...]


@dataclass(frozen=True)
class FocusConfig:
    title_weight: float
    min_score: float
    priority: tuple[str, ...]
    focuses: dict[str, _Focus] = field(default_factory=dict)

    def label(self, focus_id: str) -> str:
        return self.focuses[focus_id].label if focus_id in self.focuses else "Sense enfocament clar"

    def labels(self) -> dict[str, str]:
        return {**{k: f.label for k, f in self.focuses.items()}, INDETERMINAT: "Sense enfocament clar"}

    def rank(self, focus_id: str) -> int:
        return self.priority.index(focus_id) if focus_id in self.priority else len(self.priority)


def build_focus_config(data: dict, syn: Synonyms) -> FocusConfig:
    focuses: dict[str, _Focus] = {}
    for fid, raw in (data.get("enfocaments") or {}).items():
        raw = raw or {}
        if not raw.get("etiqueta"):
            raise ValueError(f"focus.yaml: l'enfocament «{fid}» no té `etiqueta`")
        try:
            patterns = tuple((p["etiqueta"], re.compile(p["regex"], re.IGNORECASE)) for p in raw.get("patrons") or [])
        except (re.error, KeyError) as exc:
            raise ValueError(f"focus.yaml: patró invàlid a «{fid}»: {exc}") from exc
        focuses[fid] = _Focus(
            id=fid, label=raw["etiqueta"], description=raw.get("descripcio", ""),
            terms=frozenset(syn.canonical(normalize(t)) for t in raw.get("termes") or []),
            stems=tuple(normalize(s) for s in raw.get("arrels") or []),
            phrases=tuple(" ".join(normalize(p).split()) for p in raw.get("frases") or []),
            patterns=patterns,
        )
    priority = tuple(data.get("prioritat") or focuses)
    unknown = set(priority) - set(focuses)
    if unknown:
        raise ValueError(f"focus.yaml: prioritat fa referència a enfocaments inexistents: {sorted(unknown)}")
    return FocusConfig(
        title_weight=float(data.get("pes_titular", 2)), min_score=float(data.get("min_puntuacio", 2)),
        priority=priority, focuses=focuses,
    )


@lru_cache
def _load(path: str, mtime_ns: int, syn_mtime_ns: int) -> FocusConfig:
    return build_focus_config(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}, synonyms())


def focus_config() -> FocusConfig:
    """Config activa. La clau de la memòria cau inclou la data dels YAML: editar el lèxic té efecte sense reiniciar."""
    cfg_dir = get_settings().config_dir
    path = cfg_dir / "focus.yaml"
    return _load(str(path), path.stat().st_mtime_ns, (cfg_dir / "synonyms.yaml").stat().st_mtime_ns)


def reset_focus_cache() -> None:
    _load.cache_clear()


def _matches(focus: _Focus, text: str, syn: Synonyms) -> list[str]:
    """Termes/expressions DISTINTS d'`focus` presents a `text` (en l'ordre en què es troben)."""
    norm = normalize(text)
    toks = words(text)
    found: list[str] = []

    def add(x: str) -> None:
        if x not in found:
            found.append(x)

    for raw in toks:
        if syn.canonical(raw) in focus.terms:
            add(raw)
        elif any(raw.startswith(s) for s in focus.stems):
            add(raw)
    joined = " ".join(norm.split())
    for phrase in focus.phrases:
        if re.search(rf"\b{re.escape(phrase)}\b", joined):
            add(phrase)
    for label, pattern in focus.patterns:
        if pattern.search(norm):
            add(label)
    return found


def classify_focus(title: str, summary: str = "", cfg: FocusConfig | None = None, syn: Synonyms | None = None) -> FocusOut:
    cfg = cfg or focus_config()
    syn = syn or synonyms()
    scores: dict[str, float] = {}
    matched: dict[str, list[str]] = {}
    for fid, focus in cfg.focuses.items():
        in_title = _matches(focus, title, syn)
        in_summary = [m for m in _matches(focus, summary, syn) if m not in in_title] if summary else []
        score = len(in_title) * cfg.title_weight + len(in_summary)
        if score:
            scores[fid] = float(score)
            matched[fid] = in_title + in_summary
    qualified = sorted(
        (fid for fid, s in scores.items() if s >= cfg.min_score), key=lambda fid: (-scores[fid], cfg.rank(fid))
    )
    if not qualified:
        return FocusOut(primary=INDETERMINAT, primary_label=cfg.label(INDETERMINAT), scores=scores, matched=matched)
    return FocusOut(
        primary=qualified[0], primary_label=cfg.label(qualified[0]), secondary=qualified[1:], scores=scores, matched=matched
    )
