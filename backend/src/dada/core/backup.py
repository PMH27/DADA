"""Còpies de seguretat de la BD SQLite (ADR 0012).

- Còpia **consistent** amb l'API de backup de SQLite (funciona amb WAL i amb l'app en marxa), comprovada amb
  `PRAGMA integrity_check` i comprimida amb gzip. S'escriu a un fitxer temporal i es reanomena: mai no queda una còpia a mitges.
- Es fa cada dia **després** de la purga de retenció: una còpia no conté res que la política ja hagi esborrat, i com a molt
  allarga `BACKUP_KEEP` dies la vida de les dades purgades (documentat a docs/rgpd/retencio.md).
- Es guarden les `BACKUP_KEEP` més recents al mateix volum (protegeix d'errors, migracions o purges equivocades). Per protegir
  també de la pèrdua del volum, l'administrador les pot descarregar (`/api/admin/backups/{nom}`) i Railway fa còpies del volum.
- Amb PostgreSQL (`DATABASE_URL` no SQLite) no es fa res: cal el `pg_dump` o les còpies del proveïdor.
"""

import gzip
import logging
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from dada.core.config import Settings, get_settings

log = logging.getLogger(__name__)

NAME_RE = re.compile(r"^dada-\d{8}-\d{6}\.db\.gz$")


def sqlite_path(settings: Settings) -> Path | None:
    url = settings.database_url
    if not url.startswith("sqlite"):
        return None
    path = url.split(":///", 1)[1] if ":///" in url else ""
    return Path(path) if path and path != ":memory:" else None


def backup_dir(settings: Settings) -> Path | None:
    if settings.backup_dir is not None:
        return settings.backup_dir
    db = sqlite_path(settings)
    return db.parent / "backups" if db else None


def list_backups(settings: Settings | None = None) -> list[dict]:
    s = settings or get_settings()
    folder = backup_dir(s)
    if folder is None or not folder.exists():
        return []
    files = sorted((f for f in folder.iterdir() if NAME_RE.match(f.name)), reverse=True)
    return [
        {"name": f.name, "bytes": f.stat().st_size,
         "created_at": datetime.strptime(f.name[5:20], "%Y%m%d-%H%M%S").replace(tzinfo=UTC)}
        for f in files
    ]


def create_backup(settings: Settings | None = None, *, now: datetime | None = None) -> dict | None:
    """Fa una còpia i esborra les que sobren. Retorna la còpia nova (nom i mida) o None si la BD no és un fitxer SQLite."""
    s = settings or get_settings()
    src_path, folder = sqlite_path(s), backup_dir(s)
    if src_path is None or folder is None or not src_path.exists():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now(UTC)
    final = folder / f"dada-{now:%Y%m%d-%H%M%S}.db.gz"

    fd, tmp_db = tempfile.mkstemp(suffix=".db", dir=folder)
    os.close(fd)
    tmp_gz = Path(tmp_db + ".gz")
    try:
        src = sqlite3.connect(src_path)
        dst = sqlite3.connect(tmp_db)
        try:
            src.backup(dst)
            ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            dst.close()
            src.close()
        if ok != "ok":
            raise RuntimeError(f"la còpia no ha passat integrity_check: {ok}")
        with open(tmp_db, "rb") as fin, gzip.open(tmp_gz, "wb", compresslevel=6) as fout:
            shutil.copyfileobj(fin, fout)
        os.chmod(tmp_gz, 0o600)
        os.replace(tmp_gz, final)
    finally:
        for leftover in (Path(tmp_db), tmp_gz):
            leftover.unlink(missing_ok=True)

    removed = 0
    for old in list_backups(s)[s.backup_keep:]:
        (folder / old["name"]).unlink(missing_ok=True)
        removed += 1
    info = {"name": final.name, "bytes": final.stat().st_size, "removed": removed}
    log.info("Còpia de seguretat feta: %s (%s bytes; %s antigues esborrades)", final.name, info["bytes"], removed)
    return info


def backup_file(name: str, settings: Settings | None = None) -> Path | None:
    """Camí d'una còpia pel seu nom, només si el nom té el format exacte (res de camins arbitraris)."""
    s = settings or get_settings()
    folder = backup_dir(s)
    if folder is None or not NAME_RE.match(name):
        return None
    path = folder / name
    return path if path.is_file() else None
