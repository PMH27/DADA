"""Arrencada: migracions, catàleg de mitjans i, en mode demo, dades de demostració."""

import logging

from sqlmodel import Session, func, select

from dada.core.config import get_settings
from dada.core.db import get_engine, run_migrations
from dada.domain.models import Actor, Article
from dada.modules.press.analysis import process_articles
from dada.modules.press.catalog import load_outlet_configs, sync_outlets
from dada.modules.press.ingestion import FixtureSource, ingest_all, rebase_demo_dates
from dada.modules.trackrecord.fixtures import load_actor_fixtures
from dada.modules.trackrecord.service import detect_contradictions

log = logging.getLogger(__name__)


def bootstrap(force_demo_data: bool = False) -> dict:
    """Idempotent. `force_demo_data` (scripts/seed.py) carrega fixtures encara que el mode sigui live."""
    settings = get_settings()
    run_migrations()
    result: dict = {}
    with Session(get_engine()) as session:
        configs = load_outlet_configs(settings.config_dir)
        result["outlets"] = sync_outlets(session, configs)

        if settings.is_demo or force_demo_data:
            has_articles = session.exec(select(func.count()).select_from(Article)).one() > 0
            if force_demo_data or not has_articles:
                result["ingest"] = ingest_all(session, FixtureSource(settings.fixtures_dir))
            has_actors = session.exec(select(func.count()).select_from(Actor)).one() > 0
            if force_demo_data or not has_actors:
                result["actors"] = load_actor_fixtures(session, settings.fixtures_dir)
            result["rebased_dates"] = rebase_demo_dates(session, settings.fixtures_dir)
        result["processing"] = process_articles(session)
        if settings.is_demo or force_demo_data:  # anàlisi d'IA fixa dels titulars sintètics (Cercador fora de línia)
            from dada.modules.search.angles import apply_demo_angles

            result["demo_angles"] = apply_demo_angles(session, settings.fixtures_dir)
        result["contradictions"] = detect_contradictions(session)  # només marca parells «pendent de revisió humana»  # clustering + framing dels articles nous
    log.info("Bootstrap complet (mode=%s): %s", settings.dada_mode, result)
    return result
