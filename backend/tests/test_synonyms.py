"""Sinònims i lematització ca/es (config/synonyms.yaml): unificació de tokens, temes d'afinitat i mètriques del RulesProvider."""

import pytest

from dada.ai.rules import lexicons as lx
from dada.ai.rules.provider import RulesProvider
from dada.core.config import ROOT
from dada.core.synonyms import build_synonyms, load_synonyms
from dada.core.text import content_tokens

SYN = load_synonyms(ROOT / "config" / "synonyms.yaml")


@pytest.mark.parametrize(
    "word",
    ["atur", "desocupacio", "desocupats", "desempleo", "paro", "desempleados"],
)
def test_unemployment_variants_share_one_canonical_form(word):
    assert SYN.canonical(word) == "paro"


@pytest.mark.parametrize("word", ["habitatge", "habitatges", "vivienda", "viviendas", "pisos", "pis"])
def test_housing_variants(word):
    assert SYN.canonical(word) == "vivienda"


def test_rent_is_not_housing_but_shares_the_topic():
    assert SYN.canonical("lloguer") == SYN.canonical("alquileres") == "alquiler"
    assert SYN.canonical("lloguer") != SYN.canonical("habitatge")
    assert "habitatge" in SYN.topics_of("alquiler") and "habitatge" in SYN.topics_of("vivienda")


@pytest.mark.parametrize(
    ("word", "expected"),
    [("vagues", "huelga"), ("huelgas", "huelga"), ("gobiernos", "gobierno"), ("alquileres", "alquiler")],
)
def test_basic_lemmatization_reaches_dictionary_forms(word, expected):
    assert SYN.canonical(word) == expected


def test_unknown_words_are_singularized_conservatively():
    assert SYN.canonical("tractors") == "tractor"
    assert SYN.canonical("crisis") == "crisis"  # -is no és plural
    assert SYN.canonical("virus") == "virus"
    assert SYN.canonical("mes") == "mes"  # arrel massa curta


def test_catalan_forms_are_flagged_for_labels():
    assert SYN.is_catalan("habitatge") and SYN.is_catalan("atur")
    assert not SYN.is_catalan("vivienda")


def test_topic_tags_make_related_stories_share_a_signal():
    ca = set(content_tokens("Els lloguers pugen un 8 % a Barcelona", topics=True))
    es = set(content_tokens("Nuevo plan de vivienda para jóvenes en Cataluña", topics=True))
    assert "#habitatge" in ca and "#habitatge" in es
    # les etiquetes no s'afegeixen si no es demanen (verdict_engine, stance...)
    assert not any(t.startswith("#") for t in content_tokens("Els lloguers pugen"))


def test_sector_strikes_do_not_share_a_topic():
    assert not SYN.topics_of("huelga")  # una vaga de rodalies i una de metges són temes diferents


def test_same_event_in_two_languages_gives_the_same_tokens():
    assert content_tokens("L'atur baixa al 10 %") == content_tokens("El paro baja al 10 %")


def test_word_in_two_groups_is_rejected():
    data = {"grups": [{"id": "a", "canonic": "x", "es": ["foo"]}, {"id": "b", "canonic": "y", "es": ["foo"]}]}
    with pytest.raises(ValueError, match="dos grups"):
        build_synonyms(data)


def test_every_metric_in_synonyms_exists_in_lexicon():
    assert set(SYN.metrics.values()) <= set(lx.METRIC_KEYWORDS)


@pytest.mark.parametrize(
    ("text", "metric"),
    [
        ("La desocupació va baixar al 11,5 % el 2025.", "atur"),
        ("El desempleo juvenil ronda el 25 %.", "atur"),
        ("El sueldo medio subió un 3 % en 2025.", "salari"),
        ("Els salaris han pujat un 3 % el 2025.", "salari"),
        ("Los alquileres suben un 8 % en Barcelona.", "lloguer"),
        ("Les deutes de l'Estat superen el 100 % del PIB.", "deute_public"),
    ],
)
def test_rules_provider_detects_metrics_through_synonyms(text, metric):
    assert RulesProvider().extract_slots(text).metric == metric


def test_rules_provider_flags_plural_factual_markers():
    claims = RulesProvider().classify_claims("Les xifres oficials mostren que l'atur ha baixat un 3 % el 2025.")
    assert claims and claims[0].kind == "factual" and claims[0].check_worthy
    # «xifres» no coincideix literalment amb cap marcador; el troba la forma canònica (cifra)
    assert any(r.startswith("marcadors factuals") and "cifra" in r for r in claims[0].reasons)


def test_ambiguous_forms_are_not_unified():
    # «ocupació» (feina / ocupació d'habitatges), «aturats» (persones / trens aturats), «parados»: no s'uneixen a «paro»
    for w in ("ocupacio", "aturats", "aturades", "parados"):
        assert SYN.canonical(w) != "paro" and SYN.canonical(w) != "empleo", w
    assert "treball" not in SYN.topics_of(SYN.canonical("ocupacio"))
    assert not SYN.topics_of("incendio")


def test_singular_and_plural_converge_for_short_words():
    assert SYN.canonical("centre") == SYN.canonical("centres") == "centro"
    assert SYN.canonical("pare") == "pare" and SYN.canonical("pares") == "pare"
    assert SYN.canonical("dona") == "dona" and SYN.canonical("dones") == "done"  # no inventa «don»
    assert SYN.canonical("pugen") == SYN.canonical("pujen") == "subir"


def test_config_dir_change_loads_another_dictionary(settings_env, tmp_path, monkeypatch):
    from dada.core import config as config_mod
    from dada.core.synonyms import reset_synonyms_cache, synonyms

    (tmp_path / "synonyms.yaml").write_text(
        """grups:
  - {id: x, canonic: foo, es: [foo, bar]}
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    config_mod.get_settings.cache_clear()
    try:
        assert synonyms().canonical("bar") == "foo"
    finally:
        monkeypatch.delenv("CONFIG_DIR")
        config_mod.get_settings.cache_clear()
        reset_synonyms_cache()
    assert synonyms().canonical("desempleo") == "paro"


def test_bilingual_place_names_and_regular_suffix_rule():
    assert SYN.canonical("eivissa") == SYN.canonical("ibiza")
    assert SYN.canonical("naufragi") == SYN.canonical("naufragio")
    assert SYN.canonical("universitat") == "universidad"  # regla -itat -> -idad (cap paraula castellana acaba en -itat)
    assert SYN.canonical("precio") == "precio"  # els -cio castellans no es toquen


def test_cluster_label_prefers_catalan_form_without_duplicates():
    from collections import Counter

    from dada.modules.press.clustering import _preferred_word

    assert _preferred_word(Counter({"Ibiza": 4, "Eivissa": 1})) == "Eivissa"
