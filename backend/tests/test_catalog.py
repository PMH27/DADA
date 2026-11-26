import pytest
from sqlmodel import Session, select

from dada.core.db import get_engine, run_migrations
from dada.domain.models import Outlet, OutletClassificationHistory
from dada.modules.press.catalog import OutletConfig, load_outlet_configs, sync_outlets


def test_catalog_has_20_valid_outlets(settings_env):
    configs = load_outlet_configs(settings_env.config_dir)
    assert len(configs) == 20
    for c in configs:
        assert c.eixos.esquerra_dreta and -3 <= c.eixos.esquerra_dreta.valor <= 3
        assert c.eixos.esquerra_dreta.justificacio  # tot valor és justificat (auditable)
        # Revisat per una persona (AI Act): cal revisor, data i, per a cada eix, almenys una font citada
        assert c.estat == "revisat" and c.revisor == "Pol" and str(c.revisat_el) == "2026-11-26"
        assert c.eixos.esquerra_dreta.fonts and c.eixos.nacional.fonts, c.slug
        assert not c.propietat.verificat or c.propietat.font, c.slug  # propietat «verificada» => amb font
        assert c.feeds or c.sense_rss, c.slug  # o té feed, o es documenta per què no


def test_axis_out_of_range_rejected():
    with pytest.raises(ValueError):
        OutletConfig.model_validate(
            {
                "slug": "x",
                "nom": "X",
                "eixos": {"esquerra_dreta": {"valor": 5, "justificacio": "no"}},
            }
        )


def test_sync_is_idempotent_and_records_history(settings_env):
    run_migrations()
    configs = load_outlet_configs(settings_env.config_dir)
    with Session(get_engine()) as s:
        first = sync_outlets(s, configs)
        assert first["created"] == 20
        second = sync_outlets(s, configs)
        assert second == {"created": 0, "updated": 0, "unchanged": 20, "deactivated": 0}
        assert len(s.exec(select(OutletClassificationHistory)).all()) == 20

        # Un canvi de classificació genera una nova fila d'historial
        changed = configs[0].model_copy(deep=True)
        changed.eixos.esquerra_dreta.valor = 3  # 3cat era 0
        stats = sync_outlets(s, [changed, *configs[1:]])
        assert stats["updated"] == 1
        assert len(s.exec(select(OutletClassificationHistory)).all()) == 21


def test_missing_outlet_is_deactivated(settings_env):
    run_migrations()
    configs = load_outlet_configs(settings_env.config_dir)
    with Session(get_engine()) as s:
        sync_outlets(s, configs)
        stats = sync_outlets(s, configs[1:])
        assert stats["deactivated"] == 1
        assert s.exec(select(Outlet).where(Outlet.slug == configs[0].slug)).one().active is False
