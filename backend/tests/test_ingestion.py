from sqlmodel import Session, func, select

from dada.core.db import get_engine, run_migrations
from dada.domain.models import Article, Outlet
from dada.modules.press.catalog import load_outlet_configs, sync_outlets
from dada.modules.press.ingestion import (
    FixtureSource,
    canonicalize_url,
    clean_text,
    ingest_all,
    ingest_outlet,
    parse_feed,
    title_hash,
)

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>  Titular &amp; prova </title><link>https://x.example/a?utm_source=tw&amp;id=3#frag</link>
<description>&lt;p&gt;Entradeta &lt;b&gt;neta&lt;/b&gt;&lt;/p&gt;</description>
<pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title></title><link>https://x.example/sense-titol</link></item>
</channel></rss>"""


def test_canonicalize_url_strips_tracking_and_fragment():
    assert (
        canonicalize_url("HTTPS://X.example/a/?utm_source=tw&id=3&fbclid=z#frag")
        == "https://x.example/a?id=3"
    )


def test_title_hash_ignores_case_accents_punctuation():
    assert title_hash("L'atur BAIXA, a Catalunya!") == title_hash("l atur baixa a catalunya")


def test_clean_text_strips_html_and_truncates():
    assert clean_text("<p>Hola   <b>món</b></p>") == "Hola món"
    assert len(clean_text("a" * 1000, 400)) == 400


def test_parse_feed_skips_items_without_title_and_cleans_html():
    items = parse_feed(RSS)
    assert len(items) == 1
    assert items[0].title == "Titular & prova"
    assert items[0].summary == "Entradeta neta"
    assert items[0].published_at.year == 2026


def test_demo_ingest_loads_60_headlines_and_is_idempotent(settings_env):
    run_migrations()
    with Session(get_engine()) as s:
        sync_outlets(s, load_outlet_configs(settings_env.config_dir))
        src = FixtureSource(settings_env.fixtures_dir)
        first = ingest_all(s, src)["totals"]
        assert first["new"] == 60
        second = ingest_all(s, src)["totals"]
        assert second["new"] == 0 and second["duplicates"] == 60
        assert s.exec(select(func.count()).select_from(Article)).one() == 60
        assert all(a.is_synthetic for a in s.exec(select(Article)).all())


def test_fixture_outlets_all_exist_in_catalog(settings_env):
    import json

    slugs = {c.slug for c in load_outlet_configs(settings_env.config_dir)}
    data = json.loads((settings_env.fixtures_dir / "headlines.json").read_text(encoding="utf-8"))
    assert {i["outlet"] for i in data["items"]} <= slugs


def test_ingest_outlet_survives_source_errors(settings_env):
    run_migrations()

    class Boom:
        def fetch(self, outlet):
            raise RuntimeError("xarxa caiguda")

    with Session(get_engine()) as s:
        sync_outlets(s, load_outlet_configs(settings_env.config_dir))
        outlet = s.exec(select(Outlet)).first()
        stats = ingest_outlet(s, outlet, Boom())
        assert stats["error"] == 1 and stats["new"] == 0
