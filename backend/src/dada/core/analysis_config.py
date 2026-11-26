"""Configuració dels anàlisis (clustering, blindspot, framing). Origen: `config/*.yaml`."""

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from dada.core.config import get_settings


class FramingWeights(BaseModel):
    clickbait: float = 0.35
    evaluative: float = 0.30
    emotional: float = 0.35


class FramingConfig(BaseModel):
    weights: FramingWeights = FramingWeights()
    # Saturació: valor a partir del qual cada component compta com a 1.0
    evaluative_saturation_ratio: float = 0.15  # adjectius valoratius / paraules de contingut
    emotional_saturation_hits: float = 2.0
    clickbait_saturation: float = 1.0
    # Etiquetes per puntuació (ordenades): (límit superior exclusiu, etiqueta)
    bands: list[tuple[float, str]] = [(15, "informatiu"), (40, "emfàtic"), (101, "alarmista / clickbait")]

    def label_for(self, score: float) -> str:
        for upper, label in self.bands:
            if score < upper:
                return label
        return self.bands[-1][1]


class ClusteringConfig(BaseModel):
    window_hours: int = 72
    similarity_threshold: float = 0.08
    min_shared_terms: int = 2
    char_ngram_weight: float = 0.3
    title_weight: int = 2  # el titular compta tantes vegades com això respecte a l'entradeta
    min_outlets_for_topic: int = 2
    label_terms: int = 4


class Band(BaseModel):
    id: str
    label: str
    min: int
    max: int


class BlindspotThresholds(BaseModel):
    high_coverage: float = 0.70
    low_coverage: float = 0.15
    min_articles: int = 4
    min_outlets: int = 3


class BlindspotConfig(BaseModel):
    bands: dict[str, list[Band]]
    compare: dict[str, tuple[str, str]]  # eix -> (banda A, banda B) extrems a comparar
    thresholds: BlindspotThresholds = Field(default_factory=BlindspotThresholds)


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


@lru_cache
def _framing(config_dir: str) -> FramingConfig:
    return FramingConfig.model_validate(_load(Path(config_dir) / "framing.yaml"))


@lru_cache
def _clustering(config_dir: str) -> ClusteringConfig:
    return ClusteringConfig.model_validate(_load(Path(config_dir) / "clustering.yaml"))


@lru_cache
def _blindspot(config_dir: str) -> BlindspotConfig:
    return BlindspotConfig.model_validate(_load(Path(config_dir) / "blindspot.yaml"))


def framing_config() -> FramingConfig:
    return _framing(str(get_settings().config_dir))


def clustering_config() -> ClusteringConfig:
    return _clustering(str(get_settings().config_dir))


def blindspot_config() -> BlindspotConfig:
    return _blindspot(str(get_settings().config_dir))
