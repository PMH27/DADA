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


_WORD_RE = re.compile(r"[\wÀ-ú·'’-]+")


def _strip_ignored(text: str, ignored: frozenset[str]) -> str:
    """Treu les paraules de `ignore_terms` (comparades normalitzades: sense accents ni majúscules)."""
    if not ignored:
        return text
    return _WORD_RE.sub(lambda m: " " if normalize(m.group(0)) in ignored else m.group(0), text)


def _ignored(cfg: ClusteringConfig) -> frozenset[str]:
    return frozenset(normalize(w) for w in cfg.ignore_terms)


def _doc(a: Article, cfg: ClusteringConfig, ignored: frozenset[str] = frozenset()) -> str:
    title = content_tokens(_strip_ignored(a.title, ignored), topics=True)
    return " ".join(title * cfg.title_weight + content_tokens(_strip_ignored(a.summary, ignored), topics=True))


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

    ignored = _ignored(cfg)
    docs = [_doc(a, cfg, ignored) for a in arts]
    x, features, n_word = _vectorize(docs, cfg)
    # Les etiquetes #tema donen senyal al TF-IDF però NO compten com a termes compartits (min_shared_terms)
    term_sets = [{t for t in d.split() if not t.startswith("#")} for d in docs]
    cluster_terms: dict[int, set[str]] = defaultdict(set)

    # Una sola multiplicació dispersa per article nou: com que les files de `x` tenen norma L2 = 1,
    # x_i·centroide_c = (Σ_{k∈c} x_i·x_k) / ‖Σ_{k∈c} x_k‖, i ‖·‖² s'actualitza en afegir un membre
    # (‖s + x_i‖² = ‖s‖² + 2·x_i·s + x_i·x_i). Abans es feia una multiplicació per clúster i article (O(n·clústers)).
    members: dict[int, list[int]] = defaultdict(list)
    todo: list[int] = []
    for i, a in enumerate(arts):
        if a.cluster_id is not None:
            members[a.cluster_id].append(i)
        else:
            todo.append(i)
    order: list[int] = list(members)  # índex intern k -> id del clúster (ordre estable)
    kpos: dict[int, int] = {cid: k for k, cid in enumerate(order)}
    row_k = np.full(len(arts), -1, dtype=np.int64)  # clúster intern de cada fila ja assignada
    norm2: list[float] = []
    for cid in order:
        idxs = members[cid]
        row_k[idxs] = kpos[cid]
        s = x[idxs].sum(axis=0)
        norm2.append(float(np.multiply(s, s).sum()))
        for k in idxs:
            cluster_terms[cid] |= term_sets[k]

    touched: set[int] = set()
    for i in todo:  # ja ordenats cronològicament
        sims = (x[i] @ x.T).toarray().ravel()
        n_k = len(order)
        best_id, best_sim, best_dot = None, 0.0, 0.0
        if n_k:
            rows = np.flatnonzero(row_k >= 0)
            ks, sv = row_k[rows], sims[rows]
            nearest = np.zeros(n_k)
            np.maximum.at(nearest, ks, sv)  # similitud amb el membre més proper
            dots = np.bincount(ks, weights=sv, minlength=n_k)
            norms = np.sqrt(np.asarray(norm2))
            cent = np.divide(dots, norms, out=np.zeros(n_k), where=norms > 0)
            # Enllaç al membre més proper, però el centroide dona suport a temes amb vocabulari divers
            for k in np.flatnonzero(nearest > 0):
                cid = order[k]
                # Evita fusions per un sol terme comú: calen `min_shared_terms` arrels compartides
                if len(term_sets[i] & cluster_terms[cid]) < cfg.min_shared_terms:
                    continue
                sim = max(float(nearest[k]), float(cent[k]))
                if sim > best_sim:
                    best_id, best_sim, best_dot = cid, sim, float(dots[k])
        if best_id is not None and best_sim >= cfg.similarity_threshold:
            cid = best_id
            k = kpos[cid]
            norm2[k] += 2 * best_dot + float(sims[i])
        else:
            cluster = Cluster(label="", created_at=utcnow(), updated_at=utcnow())
            session.add(cluster)
            session.flush()
            cid = cluster.id
            k = len(order)
            order.append(cid)
            kpos[cid] = k
            norm2.append(float(sims[i]))
            stats["new_clusters"] += 1
        arts[i].cluster_id = cid
        session.add(arts[i])
        members[cid].append(i)
        row_k[i] = k
        cluster_terms[cid] |= term_sets[i]
        touched.add(cid)
        stats["assigned"] += 1

    for cid in touched:
        idxs = members[cid]
        centroid = l2_normalize(sparse.csr_matrix(x[idxs].sum(axis=0)))
        label = make_label(centroid, features, n_word, [arts[k] for k in idxs], cfg.label_terms)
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


def recluster_window(session: Session, now: datetime | None = None, cfg: ClusteringConfig | None = None) -> dict:
    """Torna a agrupar des de zero els articles de la finestra (després de canviar el calibratge). Els temes que quedin buits s'esborren."""
    cfg = cfg or clustering_config()
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(hours=cfg.window_hours)
    arts = session.exec(select(Article).where(Article.published_at >= cutoff)).all()
    for a in arts:
        a.cluster_id = None
        session.add(a)
    session.flush()
    return cluster_articles(session, now=now, cfg=cfg)
