"""Anàlisi comparada: temes (clústers), cobertura per eix, Blindspot Radar i termòmetre de framing."""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlmodel import Session, col, select

from dada.ai.audit import AuditedProvider
from dada.ai.base import AIProvider
from dada.ai.factory import get_provider
from dada.core.analysis_config import (
    Band,
    BlindspotConfig,
    blindspot_config,
    clustering_config,
    framing_config,
)
from dada.domain.models import Article, ArticleFraming, Cluster, Outlet
from dada.modules.press.clustering import cluster_articles

# ----------------------------------------------------------------------------- esquemes


class CoverageBand(BaseModel):
    id: str
    label: str
    total: int  # mitjans d'aquesta banda amb dades a la finestra
    covering: int
    pct: float | None
    covering_outlets: list[str]  # noms
    missing_outlets: list[str]


class AxisCoverage(BaseModel):
    axis: str
    bands: list[CoverageBand]


class BlindspotRef(BaseModel):
    axis: str
    covering_band: str
    ignoring_band: str


class FramingOut(BaseModel):
    score: float
    label: str
    clickbait: float
    evaluative: float
    emotional: float
    evaluative_ratio: float = 0.0
    matched_clickbait: list[str] = []
    matched_evaluative: list[str] = []
    matched_emotional: list[str] = []
    quoted_actors: list[str] = []
    quote_count: int = 0
    provider: str = "rules"


class TopicArticle(BaseModel):
    id: int
    outlet_slug: str
    outlet_name: str
    bands: dict[str, str | None]
    title: str
    summary: str
    url: str
    published_at: datetime
    is_synthetic: bool
    framing: FramingOut | None


class OutletInTopic(BaseModel):
    outlet_slug: str
    outlet_name: str
    bands: dict[str, str | None]
    articles: int
    score: float | None
    label: str | None
    clickbait: float | None
    evaluative: float | None
    emotional: float | None
    quoted_actors: list[str]


class TopicSummary(BaseModel):
    id: int
    label: str
    article_count: int
    outlet_count: int
    first_at: datetime
    last_at: datetime
    coverage: list[AxisCoverage]
    avg_framing: float | None
    blindspots: list[BlindspotRef]
    has_synthetic: bool


class TopicDetail(TopicSummary):
    articles: list[TopicArticle]
    outlet_framing: list[OutletInTopic]


class BlindspotSide(BaseModel):
    id: str
    label: str
    pct: float
    covering: int
    total: int


class BlindspotAlert(BaseModel):
    topic_id: int
    topic_label: str
    axis: str
    covering: BlindspotSide
    ignoring: BlindspotSide
    severity: float  # cobertura de qui cobreix - cobertura de qui ignora
    article_count: int
    outlet_count: int
    covering_outlets: list[str]
    ignoring_outlets: list[str]  # mitjans de la banda que ignora (amb dades)
    has_synthetic: bool


class ActorCount(BaseModel):
    name: str
    count: int


class OutletFraming(BaseModel):
    outlet_slug: str
    outlet_name: str
    bands: dict[str, str | None]
    articles: int
    avg_score: float
    label: str
    clickbait: float
    evaluative: float
    emotional: float
    quote_count: int
    top_actors: list[ActorCount]


# ----------------------------------------------------------------------------- càlcul


def band_for(value: int | None, bands: list[Band]) -> str | None:
    if value is None:
        return None
    for b in bands:
        if b.min <= value <= b.max:
            return b.id
    return None


def outlet_bands(outlet: Outlet, cfg: BlindspotConfig, published: dict | None = None) -> dict[str, str | None]:
    """Banda de cada eix amb el valor que fa servir el producte: el de la classificació automàtica publicada (ADR 0016) o, si no
    n'hi ha, el de la revisió humana."""
    from dada.modules.press.auto_classification import effective_value

    return {axis: band_for(effective_value(outlet, axis, published or {}), bands) for axis, bands in cfg.bands.items()}


def _framing_out(f: ArticleFraming) -> FramingOut:
    m = f.matched or {}
    return FramingOut(
        score=f.score, label=f.label, clickbait=f.clickbait, evaluative=f.evaluative, emotional=f.emotional,
        evaluative_ratio=f.evaluative_ratio, matched_clickbait=m.get("clickbait", []),
        matched_evaluative=m.get("evaluative", []), matched_emotional=m.get("emotional", []),
        quoted_actors=f.quoted_actors or [], quote_count=f.quote_count, provider=f.provider,
    )


class Snapshot:
    """Dades de la finestra carregades un cop: articles, mitjans, framing i clústers."""

    def __init__(self, session: Session, now: datetime | None = None):
        self.cfg_b = blindspot_config()
        self.cfg_c = clustering_config()
        self.now = now or datetime.now(UTC)
        cutoff = self.now - timedelta(hours=self.cfg_c.window_hours)
        rows = session.exec(
            select(Article, Outlet)
            .join(Outlet, Outlet.id == Article.outlet_id)
            .where(Article.published_at >= cutoff, col(Outlet.active).is_(True))
        ).all()
        self.articles: list[Article] = [a for a, _ in rows]
        self.outlets: dict[int, Outlet] = {o.id: o for _, o in rows}
        from dada.modules.press.auto_classification import published_map

        published = published_map(session)
        self.bands_by_outlet = {oid: outlet_bands(o, self.cfg_b, published) for oid, o in self.outlets.items()}
        ids = [a.id for a in self.articles]
        self.framing: dict[int, ArticleFraming] = (
            {f.article_id: f for f in session.exec(select(ArticleFraming).where(col(ArticleFraming.article_id).in_(ids)))}
            if ids else {}
        )
        self.clusters: dict[int, Cluster] = {c.id: c for c in session.exec(select(Cluster)).all()}
        self.by_cluster: dict[int, list[Article]] = defaultdict(list)
        for a in self.articles:
            if a.cluster_id is not None:
                self.by_cluster[a.cluster_id].append(a)
        # Mitjans amb dades a la finestra, per banda i eix (denominador de la cobertura)
        self.band_totals: dict[str, dict[str, set[int]]] = {
            axis: defaultdict(set) for axis in self.cfg_b.bands
        }
        for oid, b in self.bands_by_outlet.items():
            for axis, band_id in b.items():
                if band_id:
                    self.band_totals[axis][band_id].add(oid)
        self._coverage: dict[int, list[AxisCoverage]] = {}  # summary() i blindspots_for() la necessiten totes dues

    # -- temes
    def topic_ids(self, min_outlets: int | None = None) -> list[int]:
        n = min_outlets if min_outlets is not None else self.cfg_c.min_outlets_for_topic
        ids = [cid for cid, arts in self.by_cluster.items() if len({a.outlet_id for a in arts}) >= n]
        return sorted(ids, key=lambda cid: (-len({a.outlet_id for a in self.by_cluster[cid]}), -cid))

    def coverage(self, cid: int) -> list[AxisCoverage]:
        if cid in self._coverage:
            return self._coverage[cid]
        covering_ids = {a.outlet_id for a in self.by_cluster[cid]}
        result = []
        for axis, bands in self.cfg_b.bands.items():
            out_bands = []
            for b in bands:
                members = self.band_totals[axis].get(b.id, set())
                got = members & covering_ids
                out_bands.append(
                    CoverageBand(
                        id=b.id, label=b.label, total=len(members), covering=len(got),
                        pct=round(len(got) / len(members), 3) if members else None,
                        covering_outlets=sorted(self.outlets[o].name for o in got),
                        missing_outlets=sorted(self.outlets[o].name for o in members - got),
                    )
                )
            result.append(AxisCoverage(axis=axis, bands=out_bands))
        self._coverage[cid] = result
        return result

    def blindspots_for(self, cid: int) -> list[tuple[str, CoverageBand, CoverageBand]]:
        """(eix, banda que cobreix, banda que ignora) per a un tema."""
        th = self.cfg_b.thresholds
        arts = self.by_cluster[cid]
        if len(arts) < th.min_articles or len({a.outlet_id for a in arts}) < th.min_outlets:
            return []
        found = []
        for ax in self.coverage(cid):
            pair = self.cfg_b.compare.get(ax.axis)
            if not pair:
                continue
            a, b = (next(x for x in ax.bands if x.id == pair[0]), next(x for x in ax.bands if x.id == pair[1]))
            if a.pct is None or b.pct is None:
                continue
            if a.pct >= th.high_coverage and b.pct <= th.low_coverage:
                found.append((ax.axis, a, b))
            elif b.pct >= th.high_coverage and a.pct <= th.low_coverage:
                found.append((ax.axis, b, a))
        return found

    def summary(self, cid: int) -> TopicSummary:
        arts = self.by_cluster[cid]
        scores = [self.framing[a.id].score for a in arts if a.id in self.framing]
        return TopicSummary(
            id=cid, label=self.clusters[cid].label, article_count=len(arts),
            outlet_count=len({a.outlet_id for a in arts}),
            first_at=min(a.published_at for a in arts), last_at=max(a.published_at for a in arts),
            coverage=self.coverage(cid),
            avg_framing=round(sum(scores) / len(scores), 1) if scores else None,
            blindspots=[BlindspotRef(axis=ax, covering_band=c.id, ignoring_band=i.id) for ax, c, i in self.blindspots_for(cid)],
            has_synthetic=any(a.is_synthetic for a in arts),
        )

    def detail(self, cid: int) -> TopicDetail:
        arts = sorted(self.by_cluster[cid], key=lambda a: a.published_at)
        cfg_f = framing_config()
        topic_articles = []
        per_outlet: dict[int, list[Article]] = defaultdict(list)
        for a in arts:
            o = self.outlets[a.outlet_id]
            per_outlet[a.outlet_id].append(a)
            f = self.framing.get(a.id)
            topic_articles.append(
                TopicArticle(
                    id=a.id, outlet_slug=o.slug, outlet_name=o.name, bands=self.bands_by_outlet[o.id],
                    title=a.title, summary=a.summary, url=a.url, published_at=a.published_at,
                    is_synthetic=a.is_synthetic, framing=_framing_out(f) if f else None,
                )
            )
        outlet_rows = []
        for oid, oarts in per_outlet.items():
            fs = [self.framing[a.id] for a in oarts if a.id in self.framing]
            o = self.outlets[oid]

            def avg(attr: str, fs=fs) -> float | None:
                return round(sum(getattr(f, attr) for f in fs) / len(fs), 3) if fs else None

            score = round(sum(f.score for f in fs) / len(fs), 1) if fs else None
            actors: list[str] = []
            for f in fs:
                actors += [x for x in (f.quoted_actors or []) if x not in actors]
            outlet_rows.append(
                OutletInTopic(
                    outlet_slug=o.slug, outlet_name=o.name, bands=self.bands_by_outlet[oid], articles=len(oarts),
                    score=score, label=cfg_f.label_for(score) if score is not None else None,
                    clickbait=avg("clickbait"), evaluative=avg("evaluative"), emotional=avg("emotional"),
                    quoted_actors=actors,
                )
            )
        outlet_rows.sort(key=lambda r: -(r.score or 0))
        return TopicDetail(**self.summary(cid).model_dump(), articles=topic_articles, outlet_framing=outlet_rows)

    # -- blindspot
    def blindspots(self) -> list[BlindspotAlert]:
        alerts = []
        for cid in self.topic_ids():
            arts = self.by_cluster[cid]
            for axis, cover, ignore in self.blindspots_for(cid):
                alerts.append(
                    BlindspotAlert(
                        topic_id=cid, topic_label=self.clusters[cid].label, axis=axis,
                        covering=BlindspotSide(id=cover.id, label=cover.label, pct=cover.pct or 0,
                                               covering=cover.covering, total=cover.total),
                        ignoring=BlindspotSide(id=ignore.id, label=ignore.label, pct=ignore.pct or 0,
                                               covering=ignore.covering, total=ignore.total),
                        severity=round((cover.pct or 0) - (ignore.pct or 0), 3), article_count=len(arts),
                        outlet_count=len({a.outlet_id for a in arts}), covering_outlets=cover.covering_outlets,
                        ignoring_outlets=ignore.covering_outlets + ignore.missing_outlets,
                        has_synthetic=any(a.is_synthetic for a in arts),
                    )
                )
        return sorted(alerts, key=lambda al: -al.severity)

    # -- framing per mitjà
    def outlet_framing(self) -> list[OutletFraming]:
        cfg_f = framing_config()
        per_outlet: dict[int, list[ArticleFraming]] = defaultdict(list)
        for a in self.articles:
            if a.id in self.framing:
                per_outlet[a.outlet_id].append(self.framing[a.id])
        rows = []
        for oid, fs in per_outlet.items():
            o = self.outlets[oid]
            n = len(fs)
            score = sum(f.score for f in fs) / n
            actors = Counter(a for f in fs for a in (f.quoted_actors or []))
            rows.append(
                OutletFraming(
                    outlet_slug=o.slug, outlet_name=o.name, bands=self.bands_by_outlet[oid], articles=n,
                    avg_score=round(score, 1), label=cfg_f.label_for(score),
                    clickbait=round(sum(f.clickbait for f in fs) / n, 3),
                    evaluative=round(sum(f.evaluative for f in fs) / n, 3),
                    emotional=round(sum(f.emotional for f in fs) / n, 3),
                    quote_count=sum(f.quote_count for f in fs),
                    top_actors=[ActorCount(name=k, count=v) for k, v in actors.most_common(5)],
                )
            )
        return sorted(rows, key=lambda r: -r.avg_score)


# ----------------------------------------------------------------------------- procés


def compute_framing(session: Session, provider: AIProvider | None = None) -> int:
    """Calcula el framing dels articles que encara no en tenen. Cada decisió queda a ai_decision_log."""
    provider = provider or get_provider()
    audited = AuditedProvider(provider, session)
    missing = session.exec(
        select(Article).where(col(Article.id).not_in(select(ArticleFraming.article_id)))
    ).all()
    for a in missing:
        r = audited.score_framing(a.title, a.summary)
        session.add(
            ArticleFraming(
                article_id=a.id, score=r.score, label=r.label, clickbait=r.clickbait, evaluative=r.evaluative,
                emotional=r.emotional, evaluative_ratio=r.evaluative_ratio,
                matched={"clickbait": r.matched_clickbait, "evaluative": r.matched_evaluative,
                         "emotional": r.matched_emotional},
                quoted_actors=r.quoted_actors, quote_count=r.quote_count, provider=provider.name,
            )
        )
    session.commit()
    return len(missing)


def process_articles(session: Session, provider: AIProvider | None = None, now: datetime | None = None) -> dict:
    """Clustering + framing dels articles nous. Idempotent."""
    clusters = cluster_articles(session, now=now)
    framed = compute_framing(session, provider)
    # import tardà: el Cercador depèn de la premsa, no al revés
    from dada.modules.search.angles import compute_rule_angles

    angled = compute_rule_angles(session)
    return {"clustering": clusters, "framing_computed": framed, "angles_computed": angled}
