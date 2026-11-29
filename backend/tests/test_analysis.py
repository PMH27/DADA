import csv
import io
import json
from collections import Counter, defaultdict
from datetime import timedelta

from sqlmodel import Session, col, func, select

from dada.core.bootstrap import bootstrap
from dada.core.db import get_engine
from dada.domain.models import AIDecisionLog, Article, ArticleAngle, ArticleFraming, Cluster, Outlet
from dada.modules.press.analysis import Snapshot, process_articles
from dada.modules.press.clustering import cluster_articles
from dada.modules.press.ingestion import title_hash


def _truth(settings):
    data = json.loads((settings.fixtures_dir / "headlines.json").read_text(encoding="utf-8"))
    return {(i["outlet"], title_hash(i["title"])): i["topic"] for i in data["items"]}


def test_clustering_recovers_the_seven_demo_topics(settings_env):
    bootstrap()
    truth = _truth(settings_env)
    with Session(get_engine()) as s:
        slug = {o.id: o.slug for o in s.exec(select(Outlet))}
        groups = defaultdict(list)
        for a in s.exec(select(Article)).all():
            assert a.cluster_id is not None
            groups[a.cluster_id].append(truth[(slug[a.outlet_id], a.title_hash)])
    # cap clúster barreja temes (puresa total) i hi ha com a molt 1 clúster de més per tema
    assert all(len(set(v)) == 1 for v in groups.values()), groups
    per_topic = Counter(v[0] for v in groups.values())
    assert set(per_topic) == {"rodalies", "habitatge", "seguretat", "sanitat", "atur", "energia", "financament"}
    assert sum(per_topic.values()) <= 9
    biggest = {t: max(len(v) for v in groups.values() if v[0] == t) for t in per_topic}
    assert biggest["atur"] == 12 and biggest["energia"] == 10 and biggest["habitatge"] == 9


def test_clustering_is_stable_and_incremental(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        before = {a.id: a.cluster_id for a in s.exec(select(Article)).all()}
        stats = cluster_articles(s)
        assert stats["assigned"] == 0 and stats["new_clusters"] == 0
        assert {a.id: a.cluster_id for a in s.exec(select(Article)).all()} == before
        # un titular nou sobre el mateix tema entra al clúster existent
        ara = s.exec(select(Outlet).where(Outlet.slug == "ara")).one()
        paro = max(set(before.values()), key=list(before.values()).count)
        ref = s.exec(select(Article).where(Article.cluster_id == paro)).first()
        new = Article(
            outlet_id=ara.id, url="https://demo.dada.invalid/ara/extra", title=ref.title + " (ampliació)",
            summary=ref.summary, published_at=ref.published_at + timedelta(minutes=5), title_hash="extra",
            is_synthetic=True,
        )
        s.add(new)
        s.commit()
        cluster_articles(s)
        s.refresh(new)
        assert new.cluster_id == paro


def test_window_excludes_old_articles(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        old = s.exec(select(Article).order_by(col(Article.published_at))).first()
        old.published_at = old.published_at - timedelta(days=30)
        old.cluster_id = None
        s.add(old)
        s.commit()
        cluster_articles(s)
        s.refresh(old)
        assert old.cluster_id is None


def test_empty_clusters_are_removed(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        s.add(Cluster(label="òrfena"))
        s.commit()
        cluster_articles(s)
        assert s.exec(select(func.count()).select_from(Cluster).where(Cluster.label == "òrfena")).one() == 0


def test_framing_computed_once_and_logged(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        n = s.exec(select(func.count()).select_from(ArticleFraming)).one()
        assert n == 60
        again = process_articles(s)
        assert again["framing_computed"] == 0
        logs = s.exec(select(AIDecisionLog).where(AIDecisionLog.task == "score_framing")).all()
        assert len(logs) == 60 and not any(x.ai_assisted for x in logs) and logs[0].provider == "rules"


def test_blindspot_alerts_match_designed_demo(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        alerts = Snapshot(s).blindspots()
    got = {(a.topic_label.split(" · ")[0], a.axis, a.covering.id, a.ignoring.id) for a in alerts}
    assert len(alerts) == 4
    axes = Counter((a.axis, a.covering.id, a.ignoring.id) for a in alerts)
    assert axes == Counter({
        ("esquerra_dreta", "esquerra", "dreta"): 2,       # habitatge i sanitat: només esquerra
        ("esquerra_dreta", "dreta", "esquerra"): 1,       # seguretat: només dreta
        ("nacional", "sobiranista", "centralista"): 1,    # finançament: només mitjans sobiranistes
    }), got
    assert alerts == sorted(alerts, key=lambda a: -a.severity)
    for a in alerts:
        assert a.covering.pct >= 0.70 and a.ignoring.pct <= 0.15 and a.covering.total > 0


def test_blindspot_ignores_outlets_without_data(settings_env):
    """Un mitjà sense articles a la finestra (feed caigut) no compta com a «que ignora» el tema."""
    bootstrap()
    with Session(get_engine()) as s:
        before = {a.topic_id for a in Snapshot(s).blindspots()}
        gone = s.exec(select(Article).join(Outlet).where(Outlet.slug.in_(["abc", "la-razon", "okdiario"]))).all()
        for a in gone:
            s.delete(s.get(ArticleFraming, a.id))
            if (angle := s.get(ArticleAngle, a.id)) is not None:  # l'anàlisi del Cercador també penja de l'article
                s.delete(angle)
        s.flush()
        for a in gone:
            s.delete(a)
        s.commit()
        snap = Snapshot(s)
        totals = {b: len(v) for b, v in snap.band_totals["esquerra_dreta"].items()}
        assert totals["dreta"] == 4  # 7 mitjans de dreta amb dades (El Español no en té a la demo) - 3
        assert before  # el càlcul continua funcionant sense aquests mitjans


def test_topics_api(client):
    topics = client.get("/api/topics").json()
    assert len(topics) == 7 and all(t["outlet_count"] >= 2 for t in topics)
    assert topics == sorted(topics, key=lambda t: (-t["outlet_count"], -t["id"]))
    t = next(t for t in topics if t["blindspots"] and t["blindspots"][0]["axis"] == "nacional")
    nat = next(a for a in t["coverage"] if a["axis"] == "nacional")
    sob = next(b for b in nat["bands"] if b["id"] == "sobiranista")
    assert sob["pct"] == 1.0 and sob["covering"] == sob["total"] == 5
    assert "Ara" in sob["covering_outlets"]
    assert all(t["has_synthetic"] for t in topics)

    detail = client.get(f"/api/topics/{t['id']}").json()
    assert len(detail["articles"]) == t["article_count"]
    assert all(a["framing"] is not None for a in detail["articles"])
    scores = [o["score"] for o in detail["outlet_framing"]]
    assert scores == sorted(scores, reverse=True)
    assert client.get("/api/topics/99999").status_code == 404


def test_blindspots_and_framing_api(client):
    alerts = client.get("/api/blindspots").json()
    assert len(alerts) == 4 and {"covering", "ignoring", "severity", "covering_outlets"} <= set(alerts[0])
    rows = client.get("/api/framing/outlets").json()
    assert len(rows) == 19 and rows == sorted(rows, key=lambda r: -r["avg_score"])
    assert all(0 <= r["avg_score"] <= 100 for r in rows)
    assert rows[0]["avg_score"] > rows[-1]["avg_score"]  # hi ha variació entre mitjans (19: El Español no té titulars a la demo)


def test_process_endpoint_is_idempotent(client):
    r = client.post("/api/press/process").json()
    assert r["clustering"]["assigned"] == 0 and r["framing_computed"] == 0


def test_compliance_status_and_exports(client):
    st = client.get("/api/compliance/ai-status").json()
    assert st["effective"] == "rules" and st["generative"] is False and st["decisions_logged"] >= 60  # 60 de framing + les de stance de la hemeroteca
    assert client.get("/api/health").json()["ai_effective"] == "rules"

    js = client.get("/api/compliance/ai-decisions", params={"limit": 5}).json()
    assert len(js) == 5 and {"provider", "model", "prompt_version", "task", "input_text", "output"} <= set(js[0])

    r = client.get("/api/compliance/ai-decisions", params={"format": "csv", "task": "score_framing", "limit": 100})
    assert r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert len(rows) == 60 and rows[0]["provider"] == "rules"
    assert json.loads(rows[0]["output"])["engines"] == ["rules"]
    assert client.get("/api/compliance/ai-decisions", params={"ai_assisted": True}).json() == []


def test_demo_dates_are_rebased_on_restart(settings_env):
    bootstrap()
    with Session(get_engine()) as s:
        for a in s.exec(select(Article)).all():
            a.published_at = a.published_at - timedelta(days=10)  # l'app «torna» 10 dies després
            a.cluster_id = None
            s.add(a)
        s.commit()
    result = bootstrap()
    assert result["rebased_dates"] == 60
    with Session(get_engine()) as s:
        assert len(Snapshot(s).topic_ids()) == 7  # la finestra de 72 h torna a incloure-ho tot


def test_topic_tags_alone_do_not_merge_clusters(settings_env):
    """Dos titulars del mateix tema (#habitatge) però d'esdeveniments diferents no s'han d'unir només per l'etiqueta."""
    from datetime import UTC, datetime

    from dada.core.db import run_migrations

    run_migrations()
    now = datetime.now(UTC)
    with Session(get_engine()) as s:
        o1, o2 = Outlet(slug="o1", name="O1", language="ca"), Outlet(slug="o2", name="O2", language="es")
        s.add(o1)
        s.add(o2)
        s.commit()
        pairs = [
            (o1, "Els lloguers pugen un vuit per cent a Barcelona", "Informe del sector immobiliari"),
            (o2, "Desahucios récord en Andalucía durante el último trimestre", "Datos judiciales publicados"),
        ]
        for i, (o, title, summary) in enumerate(pairs):
            s.add(Article(outlet_id=o.id, url=f"https://x.invalid/{i}", title=title, summary=summary,
                          published_at=now - timedelta(minutes=i), title_hash=f"h{i}"))
        s.commit()
        cluster_articles(s)
        ids = {a.cluster_id for a in s.exec(select(Article)).all()}
        assert len(ids) == 2


def test_ignore_terms_drop_calendar_words_but_keep_names():
    from dada.core.analysis_config import ClusteringConfig
    from dada.modules.press.clustering import _ignored, _strip_ignored

    ignored = _ignored(ClusteringConfig(ignore_terms=["novembre", "días", "jornada", "millones"]))
    out = _strip_ignored("Les pensions pugen al novembre; Días de JORNADA electoral y 3 millones", ignored)
    assert "novembre" not in out and "Días" not in out and "JORNADA" not in out and "millones" not in out
    assert "pensions" in out and "electoral" in out
    assert _strip_ignored("Marc Márquez anuncia la retirada", ignored) == "Marc Márquez anuncia la retirada"
    assert _strip_ignored("text intacte", frozenset()) == "text intacte"
