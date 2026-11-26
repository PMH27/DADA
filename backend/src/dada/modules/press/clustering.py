"""Agrupació temàtica d'articles: TF-IDF (paraules + n-grames de caràcters) i assignació incremental.

- Només s'agrupen articles de la finestra (`window_hours`, 72 h per defecte).
- Els articles ja assignats conserven el clúster (estabilitat); els nous s'assignen cronològicament
  al clúster amb el centroide més similar si superen el llindar; si no, en creen un de nou.
- Català i castellà es comparen amb sinònims, lematització i temes d'afinitat (`config/synonyms.yaml`, `core.synonyms`) i arrels de 6 lletres.
- L'etiqueta del clúster surt dels termes de més pes del centroide (res de generatiu).
"""

import logging
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize as l2_normalize
from sqlalchemy import delete
from sqlmodel import Session, col, func, select

from dada.core.analysis_config import ClusteringConfig, clustering_config
from dada.core.synonyms import synonyms
from dada.core.text import STOPWORDS, content_tokens, normalize, stem
from dada.domain.models import Article, Cluster, utcnow

log = logging.getLogger(__name__)


def _doc(a: Article, cfg: ClusteringConfig) -> str:
    title = content_tokens(a.title, topics=True)
    return " ".join(title * cfg.title_weight + content_tokens(a.summary, topics=True))


def _vectorize(docs: list[str], cfg: ClusteringConfig):
    word = TfidfVectorizer(
        tokenizer=str.split, token_pattern=None, lowercase=False, ngram_range=(1, 2), sublinear_tf=True
    )
    xw = word.fit_transform(docs)
    parts = [xw]
    if cfg.char_ngram_weight > 0:
        char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, lowercase=False)
        parts.append(char.fit_transform(docs) * cfg.char_ngram_weight)
    x = l2_normalize(sparse.hstack(parts).tocsr())
    return x, word.get_feature_names_out(), xw.shape[1]


def _display_words(arts: list[Article]) -> dict[str, Counter]:
    """Per cada arrel unificada, les paraules originals (amb accents) més freqüents."""
    shown: dict[str, Counter] = defaultdict(Counter)
    syn = synonyms()
    for a in arts:
        for raw in re.findall(r"[\wÀ-ú]+", f"{a.title} {a.summary}".lower()):
            norm = normalize(raw)
            if norm in STOPWORDS or len(norm) < 3 or norm.isdigit():
                continue
            shown[stem(syn.canonical(norm))][raw] += 1
    return shown


def _preferred_word(counter: Counter) -> str:
    """Per a l'etiqueta: la forma catalana si algun mitjà l'ha fet servir; si no, la més freqüent."""
    syn = synonyms()
    catalan = Counter({w: n for w, n in counter.items() if syn.is_catalan(normalize(w))})
    return (catalan or counter).most_common(1)[0][0]


def make_label(centroid_row, features, n_word_feats: int, arts: list[Article], n_terms: int) -> str:
    weights = np.asarray(centroid_row[:, :n_word_feats].todense()).ravel()
    shown = _display_words(arts)
    terms: list[str] = []
    for idx in np.argsort(-weights):
        if weights[idx] <= 0 or len(terms) >= n_terms:
            break
        feat = features[idx]
        if " " in feat or feat.startswith("#"):  # només unigrames; les etiquetes de tema no són paraules
            continue
        word = _preferred_word(shown[feat]) if feat in shown else feat
        if word not in terms:
            terms.append(word)
    return " · ".join(terms) if terms else "(sense etiqueta)"


def cluster_articles(session: Session, now: datetime | None = None, cfg: ClusteringConfig | None = None) -> dict:
    cfg = cfg or clustering_config()
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(hours=cfg.window_hours)
    arts = list(
        session.exec(select(Article).where(Article.published_at >= cutoff).order_by(col(Article.published_at))).all()
    )
    stats = {"articles": len(arts), "assigned": 0, "new_clusters": 0, "clusters": 0}
    if not arts:
        return stats

    docs = [_doc(a, cfg) for a in arts]
    x, features, n_word = _vectorize(docs, cfg)
    # Les etiquetes #tema donen senyal al TF-IDF però NO compten com a termes compartits (min_shared_terms)
    term_sets = [{t for t in d.split() if not t.startswith("#")} for d in docs]
    cluster_terms: dict[int, set[str]] = defaultdict(set)

    sums: dict[int, sparse.csr_matrix] = {}
    members: dict[int, list[int]] = defaultdict(list)
    todo: list[int] = []
    for i, a in enumerate(arts):
        if a.cluster_id is not None:
            members[a.cluster_id].append(i)
            sums[a.cluster_id] = sums[a.cluster_id] + x[i] if a.cluster_id in sums else x[i]
        else:
            todo.append(i)
    cents = {cid: l2_normalize(s) for cid, s in sums.items()}
    for cid, idxs in members.items():
        for k in idxs:
            cluster_terms[cid] |= term_sets[k]
    # Files ja assignades i el seu clúster (per a la similitud amb el membre més proper)
    row_cluster: dict[int, int] = {i: cid for cid, idxs in members.items() for i in idxs}

    touched: set[int] = set()
    for i in todo:  # ja ordenats cronològicament
        best_id, best_sim = None, 0.0
        if row_cluster:
            rows = np.fromiter(row_cluster.keys(), dtype=int)
            sims = (x[i] @ x[rows].T).toarray().ravel()
            per_cluster: dict[int, float] = {}
            for r, sim in zip(rows, sims, strict=True):
                cid = row_cluster[int(r)]
                if sim > per_cluster.get(cid, 0.0):
                    per_cluster[cid] = float(sim)
            # Enllaç al membre més proper, però el centroide dona suport a temes amb vocabulari divers
            for cid, sim in per_cluster.items():
                sim = max(sim, float((x[i] @ cents[cid].T).toarray()[0, 0]))
                # Evita fusions per un sol terme comú: calen `min_shared_terms` arrels compartides
                if len(term_sets[i] & cluster_terms[cid]) < cfg.min_shared_terms:
                    continue
                if sim > best_sim:
                    best_id, best_sim = cid, sim
        if best_id is not None and best_sim >= cfg.similarity_threshold:
            cid = best_id
        else:
            cluster = Cluster(label="", created_at=utcnow(), updated_at=utcnow())
            session.add(cluster)
            session.flush()
            cid = cluster.id
            stats["new_clusters"] += 1
        arts[i].cluster_id = cid
        session.add(arts[i])
        members[cid].append(i)
        row_cluster[i] = cid
        cluster_terms[cid] |= term_sets[i]
        sums[cid] = sums[cid] + x[i] if cid in sums else x[i]
        cents[cid] = l2_normalize(sums[cid])
        touched.add(cid)
        stats["assigned"] += 1

    for cid in touched:
        idxs = members[cid]
        label = make_label(cents[cid], features, n_word, [arts[k] for k in idxs], cfg.label_terms)
        cluster = session.get(Cluster, cid)
        cluster.label, cluster.updated_at = label, utcnow()
        session.add(cluster)

    # Clústers sense cap article (p. ex. purgats per retenció)
    session.flush()
    used = select(Article.cluster_id).where(col(Article.cluster_id).is_not(None))
    session.exec(delete(Cluster).where(col(Cluster.id).not_in(used)))
    session.commit()
    stats["clusters"] = session.exec(select(func.count()).select_from(Cluster)).one()
    log.info("Clustering: %s", stats)
    return stats
