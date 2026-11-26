"""Sinònims, lematització bàsica i temes d'afinitat ca/es (`config/synonyms.yaml`). 100 % determinista, sense LLM.

- `canonical(paraula)`: forma canònica del grup de sinònims (atur/desocupació/paro -> «paro»); si la paraula no és al
  diccionari, prova els candidats de lema (plurals i derivats regulars) i, si cap no hi és, la forma singular «segura».
- `topics_of(canònica)`: temes d'afinitat (habitatge, treball...) per afegir una etiqueta `#tema` al clustering.
- `metric_of(canònica)`: indicador oficial lligat al grup (per al RulesProvider).
Totes les paraules van en minúscules i sense accents (com `core.text.normalize`).
"""

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from dada.core.config import get_settings
from dada.core.text import normalize


@dataclass(frozen=True)
class SuffixRule:
    sufix: str
    canvi: str
    min_arrel: int = 3
    arrel_re: re.Pattern | None = None
    excepte_re: re.Pattern | None = None
    segur: bool = False

    def apply(self, word: str) -> str | None:
        if not word.endswith(self.sufix):
            return None
        root = word[: len(word) - len(self.sufix)]
        if len(root) < self.min_arrel:
            return None
        if self.arrel_re and not self.arrel_re.search(root):
            return None
        if self.excepte_re and self.excepte_re.search(word):
            return None
        return root + self.canvi


@dataclass
class Synonyms:
    forms: dict[str, str] = field(default_factory=dict)  # forma -> canònica
    catalan: set[str] = field(default_factory=set)  # formes que són catalanes (i no coincideixen amb el castellà)
    metrics: dict[str, str] = field(default_factory=dict)  # canònica -> clau de mètrica
    topic_terms: dict[str, tuple[str, ...]] = field(default_factory=dict)  # canònica -> ids de tema
    rules: tuple[SuffixRule, ...] = ()

    # ---- lematització ----
    def lemma_candidates(self, word: str) -> list[str]:
        return [c for r in self.rules if (c := r.apply(word)) is not None]

    def _fallback_singular(self, word: str) -> str:
        for r in self.rules:
            if r.segur and (c := r.apply(word)) is not None:
                return c
        return word

    def canonical(self, word: str) -> str:
        """Forma canònica d'una paraula ja normalitzada (sense accents, minúscules)."""
        if word in self.forms:
            return self.forms[word]
        for cand in self.lemma_candidates(word):
            if cand in self.forms:
                return self.forms[cand]
        singular = self._fallback_singular(word)
        return self.forms.get(singular, singular)

    def is_catalan(self, word: str) -> bool:
        return word in self.catalan

    def metric_of(self, canon: str) -> str | None:
        return self.metrics.get(canon)

    def topics_of(self, canon: str) -> tuple[str, ...]:
        return self.topic_terms.get(canon, ())


def _rule(raw: dict) -> SuffixRule:
    return SuffixRule(
        sufix=raw["sufix"], canvi=raw.get("canvi", ""), min_arrel=int(raw.get("min_arrel", 3)),
        arrel_re=re.compile(raw["arrel_re"]) if raw.get("arrel_re") else None,
        excepte_re=re.compile(raw["excepte_re"]) if raw.get("excepte_re") else None,
        segur=bool(raw.get("segur", False)),
    )


def build_synonyms(data: dict) -> Synonyms:
    syn = Synonyms(rules=tuple(_rule(r) for r in (data.get("lematitzacio") or {}).get("regles", [])))
    for g in data.get("grups", []):
        canon = normalize(g["canonic"])
        es = {normalize(w) for w in g.get("es", [])} | {canon}
        ca = {normalize(w) for w in g.get("ca", [])}
        for w in es | ca:
            if syn.forms.setdefault(w, canon) != canon:
                raise ValueError(f"synonyms.yaml: «{w}» és a dos grups ({syn.forms[w]} i {canon})")
        syn.catalan |= ca - es
        if g.get("metrica"):
            syn.metrics[canon] = g["metrica"]
    topics: dict[str, list[str]] = {}
    for t in data.get("temes", []):
        for term in t.get("termes", []):
            canon = syn.canonical(normalize(term))
            if t["id"] not in topics.setdefault(canon, []):
                topics[canon].append(t["id"])
    syn.topic_terms = {k: tuple(v) for k, v in topics.items()}
    return syn


def load_synonyms(path: Path) -> Synonyms:
    return build_synonyms(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


@lru_cache
def _load_cached(path: str, mtime_ns: int) -> Synonyms:
    return load_synonyms(Path(path))


def synonyms() -> Synonyms:
    """Diccionari actiu (memòria cau per ruta i data de modificació: canviar `config_dir` o editar el YAML el recarrega)."""
    path = get_settings().config_dir / "synonyms.yaml"
    return _load_cached(str(path), path.stat().st_mtime_ns)


def reset_synonyms_cache() -> None:
    _load_cached.cache_clear()
