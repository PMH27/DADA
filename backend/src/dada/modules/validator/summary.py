"""Resum extractiu determinista (TextRank) sense IA generativa.

Es trien les frases més centrals del text (graf de similitud TF-IDF + PageRank) i es mostren LITERALS, en l'ordre original,
amb la puntuació. No s'escriu res de nou: no hi pot haver al·lucinacions. Màxim 3 frases curtes (cita acotada, drets d'autor).
Usa scikit-learn i numpy, que ja són dependències fixades del projecte.
"""

import re
from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from dada.core.text import content_tokens, normalize, split_sentences

MIN_SENTENCE_CHARS = 40
MAX_SENTENCE_CHARS = 300
DAMPING = 0.85
MAX_ITER = 100
TOLERANCE = 1e-9
MAX_CANDIDATES = 400


@dataclass(frozen=True)
class SummarySentence:
    text: str
    start_s: float | None
    score: float


def _candidates(items: list[tuple[str, float | None]]) -> list[tuple[str, float | None]]:
    seen: set[str] = set()
    out: list[tuple[str, float | None]] = []
    for text, start in items:
        for sent in split_sentences(text):
            sent = re.sub(r"\s+", " ", sent).strip()
            key = normalize(sent)
            if MIN_SENTENCE_CHARS <= len(sent) <= MAX_SENTENCE_CHARS and key not in seen:
                seen.add(key)
                out.append((sent, start))
                if len(out) >= MAX_CANDIDATES:
                    return out
    return out


def textrank_scores(sentences: list[str]) -> list[float]:
    """PageRank sobre el graf de similitud cosinus TF-IDF entre frases. Determinista."""
    n = len(sentences)
    if n == 0:
        return []
    try:
        x = TfidfVectorizer(analyzer=lambda s: content_tokens(s), norm="l2").fit_transform(sentences)
    except ValueError:  # cap paraula de contingut (vocabulari buit)
        return [1.0 / n] * n
    sim = (x @ x.T).toarray()
    np.fill_diagonal(sim, 0.0)
    rows = sim.sum(axis=1, keepdims=True)
    w = np.divide(sim, rows, out=np.full_like(sim, 1.0 / n), where=rows > 0)  # fila sense veïns: salt uniforme
    r = np.full(n, 1.0 / n)
    for _ in range(MAX_ITER):
        nxt = (1 - DAMPING) / n + DAMPING * (w.T @ r)
        done = float(np.abs(nxt - r).sum()) < TOLERANCE
        r = nxt
        if done:
            break
    return [float(v) for v in r]


def summarize(items: list[tuple[str, float | None]], n: int = 3) -> list[SummarySentence]:
    """`items`: (text, segon d'inici o None). Retorna fins a `n` frases literals en l'ordre original."""
    cands = _candidates(items)
    if not cands:
        return []
    scores = textrank_scores([c[0] for c in cands])
    top = sorted(range(len(cands)), key=lambda i: (-round(scores[i], 12), i))[:n]
    return [SummarySentence(cands[i][0], cands[i][1], round(scores[i], 4)) for i in sorted(top)]
