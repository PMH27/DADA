"""Operacions d'administració (cal `Authorization: Bearer <ADMIN_TOKEN>`): còpies de seguretat de la BD."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from dada.core.backup import backup_file, create_backup, list_backups
from dada.core.guards import require_admin

router = APIRouter(prefix="/api/admin", tags=["administració"], dependencies=[Depends(require_admin)])


class BackupOut(BaseModel):
    name: str
    bytes: int
    created_at: datetime


@router.get("/backups", response_model=list[BackupOut])
def backups() -> list[dict]:
    """Còpies disponibles, de la més nova a la més antiga."""
    return list_backups()


@router.post("/backups")
def backup_now() -> dict:
    """Fa una còpia ara (p. ex. abans d'una migració o d'un canvi de mode)."""
    info = create_backup()
    if info is None:
        raise HTTPException(409, "Les còpies només es fan amb una BD SQLite en fitxer")
    return info


@router.get("/backups/{name}")
def download_backup(name: str) -> FileResponse:
    """Descarrega una còpia (SQLite comprimit amb gzip) per guardar-la fora del servidor."""
    path = backup_file(name)
    if path is None:
        raise HTTPException(404, "Còpia no trobada")
    return FileResponse(path, media_type="application/gzip", filename=name)
