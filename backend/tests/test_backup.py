"""Còpies de seguretat de la BD: consistència, rotació, noms segurs i accés només per a l'administrador."""

import gzip
import sqlite3
import stat
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from dada.core import config as config_mod
from dada.core import db as db_mod
from dada.core.backup import backup_dir, backup_file, create_backup, list_backups
from dada.core.config import Settings

TOKEN = "t" * 32


def test_backup_is_consistent_compressed_and_private(client, settings_env, tmp_path):
    info = create_backup()
    assert info and info["name"].endswith(".db.gz") and info["removed"] == 0
    path = backup_dir(settings_env) / info["name"]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    restored = tmp_path / "restaurada.db"
    restored.write_bytes(gzip.decompress(path.read_bytes()))
    con = sqlite3.connect(restored)
    try:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("SELECT count(*) FROM article").fetchone()[0] == 60
        assert con.execute("SELECT count(*) FROM outlet").fetchone()[0] == 20
    finally:
        con.close()
    assert not [f for f in backup_dir(settings_env).iterdir() if not f.name.startswith("dada-")]  # cap temporal


def test_rotation_keeps_the_newest(client, settings_env, monkeypatch):
    monkeypatch.setattr(settings_env, "backup_keep", 2)
    base = datetime(2026, 11, 28, 3, 45, tzinfo=UTC)
    names = [create_backup(settings_env, now=base + timedelta(days=d))["name"] for d in range(3)]
    kept = [b["name"] for b in list_backups(settings_env)]
    assert kept == [names[2], names[1]]


def test_backup_file_only_accepts_exact_names(client, settings_env):
    info = create_backup()
    assert backup_file(info["name"]) is not None
    for bad in ["../dada.db", "dada.db", "dada-20261128-034500.db.gz/../x", "x/" + info["name"], ""]:
        assert backup_file(bad) is None


def test_non_sqlite_database_is_skipped():
    s = Settings(_env_file=None, database_url="postgresql+psycopg://u:p@localhost/dada")
    assert create_backup(s) is None and list_backups(s) == []


def test_admin_endpoints_require_the_token(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'adm.db').as_posix()}")
    monkeypatch.setenv("DADA_MODE", "demo")
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    config_mod.get_settings.cache_clear()
    db_mod.reset_engine_cache()
    from dada.main import create_app

    try:
        with TestClient(create_app()) as c:
            assert c.post("/api/admin/backups").status_code == 401
            assert c.get("/api/admin/backups").status_code == 401
            auth = {"Authorization": f"Bearer {TOKEN}"}
            made = c.post("/api/admin/backups", headers=auth).json()
            listed = c.get("/api/admin/backups", headers=auth).json()
            assert [b["name"] for b in listed] == [made["name"]]
            assert c.get(f"/api/admin/backups/{made['name']}").status_code == 401
            dl = c.get(f"/api/admin/backups/{made['name']}", headers=auth)
            assert dl.status_code == 200 and dl.content[:2] == b"\x1f\x8b"  # gzip
            assert c.get("/api/admin/backups/dada.db", headers=auth).status_code == 404
    finally:
        db_mod.get_engine().dispose()
        config_mod.get_settings.cache_clear()
        db_mod.reset_engine_cache()
