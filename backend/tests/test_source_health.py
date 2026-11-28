"""Estat de les fonts en live: errors seguits, avís als logs, recuperació i endpoint."""

import logging

import httpx
import respx
from sqlmodel import Session, select

from dada.core.db import get_engine, run_migrations
from dada.domain.models import Outlet, SourceHealth
from dada.modules.press.api import source_status
from dada.modules.press.catalog import load_outlet_configs, sync_outlets
from dada.modules.press.ingestion import FAILING_AFTER, LiveRssSource, ingest_outlet

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Titular real</title><link>https://ara.example/a</link><description>Entradeta</description>
<pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>"""


def _outlet(session: Session, settings) -> Outlet:  # noqa: ANN001
    sync_outlets(session, load_outlet_configs(settings.config_dir))
    outlet = session.exec(select(Outlet).where(Outlet.slug == "ara")).one()
    outlet.feeds = [{"url": "https://ara.example/rss", "seccio": "portada"}]
    session.add(outlet)
    session.commit()
    return outlet


@respx.mock
def test_failing_feed_is_marked_down_and_recovers(settings_env, caplog):
    run_migrations()
    route = respx.get("https://ara.example/rss").mock(return_value=httpx.Response(503))
    source = LiveRssSource(settings_env)
    with Session(get_engine()) as s, caplog.at_level(logging.WARNING):
        outlet = _outlet(s, settings_env)
        for _ in range(FAILING_AFTER):
            ingest_outlet(s, outlet, source)
        health = s.get(SourceHealth, outlet.id)
        assert health.consecutive_failures == FAILING_AFTER
        assert health.last_error == "HTTP 503" and health.last_success_at is None
        assert source_status(health) == "caiguda"
        assert sum("FONT CAIGUDA: ara" in r.message for r in caplog.records) == 1  # un sol avís, no un per passada
        assert "ara.example" not in health.last_error  # cap URL ni text de tercers

        route.mock(return_value=httpx.Response(200, content=RSS))
        stats = ingest_outlet(s, outlet, source)
        s.refresh(health)
        assert stats["new"] == 1
        assert health.consecutive_failures == 0 and health.last_error is None and health.last_items == 1
        assert source_status(health) == "ok"


@respx.mock
def test_network_error_and_empty_feed_count_as_failures(settings_env):
    run_migrations()
    respx.get("https://ara.example/rss").mock(side_effect=httpx.ConnectTimeout("timeout"))
    source = LiveRssSource(settings_env)
    with Session(get_engine()) as s:
        outlet = _outlet(s, settings_env)
        ingest_outlet(s, outlet, source)
        health = s.get(SourceHealth, outlet.id)
        assert health.last_error == "ConnectTimeout" and source_status(health) == "intermitent"

        respx.get("https://ara.example/rss").mock(return_value=httpx.Response(200, content=b"<html>no</html>"))
        ingest_outlet(s, outlet, source)
        s.refresh(health)
        assert health.last_error == "feed sense entrades" and health.consecutive_failures == 2


def test_sources_health_endpoint_and_health_summary(client):
    rows = client.get("/api/sources/health").json()
    assert len(rows) == 20
    by_slug = {r["outlet_slug"]: r["status"] for r in rows}
    assert by_slug.pop("el-periodico") == "sense_feed"  # només captura des del navegador (WAF)
    assert set(by_slug.values()) == {"ok"}  # demo: les fixtures sempre responen
    assert {"outlet_slug", "last_success_at", "consecutive_failures", "last_error"} <= set(rows[0])
    assert client.get("/api/health").json()["sources_failing"] == 0


def test_source_status_without_attempts_is_pending():
    assert source_status(None) == "pendent"
    assert source_status(SourceHealth(outlet_id=1)) == "pendent"


def test_live_schedules_first_ingest_at_startup_unless_disabled(tmp_path, monkeypatch):
    import time

    from fastapi.testclient import TestClient

    from dada.core import config as config_mod
    from dada.core import db as db_mod

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'live.db').as_posix()}")
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("DADA_MODE", "live")
    calls: list[int] = []
    monkeypatch.setattr("dada.main._scheduled_ingest", lambda: calls.append(1))  # cap petició real
    for on_startup, expected in (("true", 1), ("false", 0)):
        calls.clear()
        monkeypatch.setenv("INGEST_ON_STARTUP", on_startup)
        config_mod.get_settings.cache_clear()
        db_mod.reset_engine_cache()
        from dada.main import create_app

        app = create_app()
        with TestClient(app):
            deadline = time.monotonic() + 3
            while expected and not calls and time.monotonic() < deadline:
                time.sleep(0.05)
            assert len(calls) == expected
            assert app.state.scheduler.get_job("rss-ingest") is not None
        db_mod.get_engine().dispose()
    config_mod.get_settings.cache_clear()
    db_mod.reset_engine_cache()


def test_recluster_rebuilds_topics_from_scratch(client, settings_env):
    from dada.domain.models import Article, Cluster
    from dada.modules.press.clustering import recluster_window

    with Session(get_engine()) as s:
        before = {a.id: a.cluster_id for a in s.exec(select(Article))}
        stats = recluster_window(s)
        after = s.exec(select(Article)).all()
        assert stats["assigned"] == len(before) and all(a.cluster_id is not None for a in after)
        assert len({a.cluster_id for a in after}) == s.exec(select(Cluster)).all().__len__()  # cap tema orfe
    resp = client.post("/api/admin/recluster")  # en local sense token: permès
    assert resp.status_code == 200 and resp.json()["assigned"] == len(before)
