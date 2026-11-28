"""Catàleg de mitjans: esquema YAML validat, càrrega i sincronització amb la BD (amb historial).

L'origen de veritat és `config/outlets/*.yaml`. Cada canvi en la classificació (eixos, propietat,
estat, revisor) genera una fila a `outlet_classification_history` (traçabilitat per a l'AI Act).
"""

import hashlib
import json
import logging
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from dada.domain.models import Outlet, OutletClassificationHistory, utcnow

log = logging.getLogger(__name__)


class FeedConfig(BaseModel):
    url: str
    seccio: str = "portada"
    # rss = feed RSS/Atom · portada_html = descobriment respectuós d'una portada pública (robots.txt + Crawl-delay; ADR 0009)
    tipus: Literal["rss", "portada_html"] = "rss"


class EixValor(BaseModel):
    """Valor en un eix ideològic/editorial, sempre amb justificació i fonts (auditable)."""

    valor: int = Field(ge=-3, le=3)
    justificacio: str
    fonts: list[str] = []


class Fiabilitat(BaseModel):
    valor: int = Field(ge=0, le=5)
    justificacio: str
    fonts: list[str] = []


class Eixos(BaseModel):
    esquerra_dreta: EixValor | None = None
    nacional: EixValor | None = None
    fiabilitat: Fiabilitat | None = None


class Propietat(BaseModel):
    grup: str | None = None
    propietaris: list[str] = []
    verificat: bool = False
    font: str | None = None


class OutletConfig(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]+$")
    nom: str
    pais: str = "ES"
    llengua: str = "ca"
    web: str | None = None
    wikidata: str | None = Field(None, pattern=r"^Q\d+$")  # element de Wikidata (per a la proposta automàtica, ADR 0014)
    feeds: list[FeedConfig] = []
    sense_rss: str | None = None  # motiu documentat quan el mitjà no té cap RSS públic accessible (feeds buit)
    eixos: Eixos = Eixos()
    propietat: Propietat = Propietat()
    estat: Literal["provisional", "revisat"] = "provisional"
    revisat_el: date | None = None
    revisor: str | None = None
    actiu: bool = True

    def classification_payload(self) -> dict:
        return {
            "eixos": self.eixos.model_dump(mode="json"),
            "propietat": self.propietat.model_dump(mode="json"),
            "estat": self.estat,
            "revisat_el": self.revisat_el.isoformat() if self.revisat_el else None,
            "revisor": self.revisor,
        }

    def content_hash(self) -> str:
        blob = json.dumps(self.classification_payload(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


def load_outlet_configs(config_dir: Path) -> list[OutletConfig]:
    """Carrega i valida tots els `config/outlets/*.yaml`. Falla amb un error clar si n'hi ha un d'invàlid."""
    outlets: list[OutletConfig] = []
    seen: set[str] = set()
    for path in sorted((config_dir / "outlets").glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        try:
            cfg = OutletConfig.model_validate(raw)
        except Exception as exc:
            raise ValueError(f"Mitjà invàlid a {path.name}: {exc}") from exc
        if cfg.slug in seen:
            raise ValueError(f"Slug duplicat '{cfg.slug}' a {path.name}")
        seen.add(cfg.slug)
        outlets.append(cfg)
    return outlets


def load_spectrum_axes(config_dir: Path) -> dict:
    return yaml.safe_load((config_dir / "spectrum_axes.yaml").read_text(encoding="utf-8"))


def sync_outlets(session: Session, configs: list[OutletConfig]) -> dict[str, int]:
    """Upsert per slug. Escriu historial quan canvia la classificació. Desactiva els absents."""
    stats = {"created": 0, "updated": 0, "unchanged": 0, "deactivated": 0}
    existing = {o.slug: o for o in session.exec(select(Outlet)).all()}

    for cfg in configs:
        payload = cfg.classification_payload()
        new_hash = cfg.content_hash()
        outlet = existing.get(cfg.slug)
        is_new = outlet is None
        if outlet is None:
            outlet = Outlet(slug=cfg.slug, name=cfg.nom)
            session.add(outlet)
            stats["created"] += 1
        elif outlet.content_hash != new_hash or not outlet.active:
            stats["updated"] += 1
        else:
            stats["unchanged"] += 1

        changed = is_new or outlet.content_hash != new_hash
        outlet.name = cfg.nom
        outlet.country = cfg.pais
        outlet.language = cfg.llengua
        outlet.homepage = cfg.web
        outlet.feeds = [f.model_dump() for f in cfg.feeds]
        outlet.spectrum = payload["eixos"]
        outlet.ownership = payload["propietat"]
        outlet.status = cfg.estat
        outlet.reviewed_at = cfg.revisat_el
        outlet.reviewer = cfg.revisor
        outlet.active = cfg.actiu
        outlet.content_hash = new_hash
        outlet.updated_at = utcnow()
        session.add(outlet)
        session.flush()  # assigna outlet.id

        if changed:
            session.add(
                OutletClassificationHistory(
                    outlet_id=outlet.id,
                    content_hash=new_hash,
                    spectrum=payload["eixos"],
                    ownership=payload["propietat"],
                    status=cfg.estat,
                    reviewer=cfg.revisor,
                    note="Alta inicial" if is_new else "Canvi de classificació",
                )
            )

    configured = {c.slug for c in configs}
    for slug, outlet in existing.items():
        if slug not in configured and outlet.active:
            outlet.active = False
            session.add(outlet)
            stats["deactivated"] += 1

    session.commit()
    log.info("Catàleg de mitjans sincronitzat: %s", stats)
    return stats
