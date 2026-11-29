"""Angle d'un titular per REGLES (`config/angles.yaml`), amb el mateix motor que l'enfocament de «Com s'explica»
(`modules/press/focus.py`). És la capa instantània: la IA en segon pla (`scheduler.py`) la refina i hi afegeix els eixos."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import yaml
from sqlmodel import Session, col, select

from dada.core.synonyms import synonyms
from dada.domain.models import Article, ArticleAngle
from dada.modules.press.focus import INDETERMINAT, FocusConfig, build_focus_config, classify_focus

log = logging.getLogger(__name__)

ANGLE_LABELS: dict[str, str] = {
    "economic": "Econòmic", "social": "Social", "politic": "Polític / partidista", "judicial": "Judicial / legal",
    "institucional": "Institucional", "identitari": "Identitari / nacional", "seguretat": "Seguretat / ordre públic",
    "internacional": "Internacional", "huma": "Humà / testimonial", INDETERMINAT: "Sense angle clar",
}
ANGLES = tuple(k for k in ANGLE_LABELS if k != INDETERMINAT)
AngleConfig = FocusConfig


def load_angle_config(config_dir: Path) -> AngleConfig:
    data = yaml.safe_load((config_dir / "angles.yaml").read_text(encoding="utf-8")) or {}
    cfg = build_focus_config(data, synonyms())
    if set(cfg.focuses) != set(ANGLES):
        raise ValueError(f"angles.yaml: calen exactament els angles {sorted(ANGLES)}; hi ha {sorted(cfg.focuses)}")
    return cfg


def classify_angles(title: str, summary: str, cfg: AngleConfig) -> list[str]:
    """Angle principal i, si n'hi ha, un de secundari; `["indeterminat"]` si cap arriba al mínim."""
    out = classify_focus(title, summary or "", cfg)
    if out.primary == INDETERMINAT:
        return [INDETERMINAT]
    return [out.primary, *out.secondary[:1]]


def compute_rule_angles(session: Session, cfg: AngleConfig | None = None) -> int:
    """Crea l'anàlisi per regles dels titulars que encara no en tenen. Idempotent."""
    from dada.core.config import get_settings

    cfg = cfg or load_angle_config(get_settings().config_dir)
    done = select(ArticleAngle.article_id)
    pending = session.exec(select(Article).where(col(Article.id).not_in(done))).all()
    for art in pending:
        session.add(ArticleAngle(article_id=art.id, angles=classify_angles(art.title, art.summary, cfg)))
    if pending:
        session.commit()
    return len(pending)


def apply_demo_angles(session: Session, fixtures_dir: Path) -> int:
    """Mode demo: anàlisi d'IA FIXA per a uns quants titulars sintètics, perquè el Cercador funcioni fora de línia."""
    path = fixtures_dir / "angles" / "demo.json"
    if not path.exists():
        return 0
    items = {i["title"]: i for i in json.loads(path.read_text(encoding="utf-8")).get("items", [])}
    n = 0
    for art in session.exec(select(Article).where(col(Article.title).in_(list(items)))).all():
        it = items[art.title]
        row = session.get(ArticleAngle, art.id) or ArticleAngle(article_id=art.id)
        row.angles, row.esquerra_dreta, row.nacional = it["angles"], it["esquerra_dreta"], it["nacional"]
        row.evidence, row.engine, row.model, row.prompt_version = it["evidence"], "demo", "demo", "angle-v1"
        session.add(row)
        n += 1
    session.commit()
    return n
