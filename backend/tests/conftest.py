import pytest
from fastapi.testclient import TestClient

from dada.core import config as config_mod
from dada.core import db as db_mod


@pytest.fixture(autouse=True)
def _no_real_ingest_on_startup(monkeypatch):
    """Cap test no ha de llegir feeds reals: en live, l'app faria la primera ingesta en arrencar."""
    monkeypatch.setenv("INGEST_ON_STARTUP", "false")


@pytest.fixture
def settings_env(tmp_path, monkeypatch):
    """BD SQLite temporal i mode demo; neteja les caches de configuració i motor."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setenv("DADA_MODE", "demo")
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))
    config_mod.get_settings.cache_clear()
    db_mod.reset_engine_cache()
    yield config_mod.get_settings()
    db_mod.get_engine().dispose()
    config_mod.get_settings.cache_clear()
    db_mod.reset_engine_cache()


@pytest.fixture
def client(settings_env):
    from dada.main import create_app

    with TestClient(create_app()) as c:  # el lifespan fa bootstrap (migracions + demo)
        yield c
