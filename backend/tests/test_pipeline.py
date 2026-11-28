from datetime import date

import pytest
from sqlmodel import Session, select

from dada.ai.rules.provider import RulesProvider
from dada.ai.schemas import Slots
from dada.connectors.official.registry import load_indicators
from dada.core.db import get_engine, run_migrations
from dada.domain.models import TextSegment
from dada.pipeline.checkworthiness import MAX_CLAIMS_PER_SEGMENT, find_claims
from dada.pipeline.matcher import match_indicator
from dada.pipeline.segmenter import create_segments, detect_language, split_into_segments
from dada.pipeline.slot_extractor import extract_dates, extract_norm_refs

P = RulesProvider()


# ----------------------------------------------------------------------------- segmentació


def test_language_detection_ca_es():
    assert detect_language("Els sindicats i les patronals no han arribat a un acord, però també s'ha avançat.") == "ca"
    assert detect_language("Los sindicatos y las patronales no han llegado a un acuerdo, pero también se ha avanzado.") == "es"


def test_split_into_segments_respects_limits():
    para = "Aquesta és una frase de prova amb contingut. " * 10
    text = "\n\n".join([para.strip()] * 6)
    segs = split_into_segments(text, max_chars=900)
    assert len(segs) > 1 and all(len(s) <= 900 for s in segs)
    huge = ("Una frase llarga que es repeteix. " * 200).strip()      # un sol paràgraf enorme
    parts = split_into_segments(huge, max_chars=500)
    assert len(parts) > 5 and all(len(p) <= 500 for p in parts)
    assert split_into_segments("   \n\n  ") == []


def test_create_segments_persists_with_language_and_source(settings_env):
    run_migrations()
    with Session(get_engine()) as s:
        segs = create_segments(s, "Els preus han pujat molt.\n\nLos precios han subido mucho.", source_ref="test")
        s.commit()
        rows = s.exec(select(TextSegment)).all()
    assert len(segs) == 1 and rows[0].source_type == "pasted_text" and rows[0].source_ref == "test"


# ----------------------------------------------------------------------------- afirmacions (ca + es)


@pytest.mark.parametrize(("text", "kind", "check_worthy"), [
    ("Segons l'INE, l'atur ha baixat al 10,9% el tercer trimestre del 2026.", "factual", True),
    ("Según el INE, el paro bajó al 10,9% en el tercer trimestre de 2026.", "factual", True),
    ("La Llei 12/2023 va ser aprovada el 24 de maig de 2023.", "factual", True),
    ("El Gobierno aprobó el decreto en 2025 con 150 votos a favor.", "factual", True),
    ("Crec que el Govern hauria de fer molt més per l'habitatge.", "opinion", False),
    ("Creo que el Gobierno debería hacer mucho más por la vivienda.", "opinion", False),
    ("Aquesta política és una vergonya absoluta i un fracàs.", "opinion", False),
    ("Es un escándalo vergonzoso lo que ha hecho la ministra.", "opinion", False),
    ("Els ministres es reuniran demà a la sala gran del palau.", "unknown", False),
])
def test_claim_classification_bilingual(text, kind, check_worthy):
    c = P.classify_claims(text)[0]
    assert (c.kind, c.check_worthy) == (kind, check_worthy), c.reasons


@pytest.mark.parametrize(("text", "expected"), [
    ("Según el INE, el paro en España fue del 10,9% en el tercer trimestre de 2026",
     dict(metric="atur", territory="Espanya", period="2026T3", value=10.9, unit="%")),
    ("El IPC subió un 2,4% en España en 2026", dict(metric="ipc", territory="Espanya", period="2026", value=2.4, comparator=None)),  # «subió UN 2,4 %» és la variació, no una tendència
    ("La població de Catalunya supera els 8 milions d'habitants", dict(metric="poblacio", territory="Catalunya", value=8.0, unit="milions", comparator="more_than")),
    ("El deute públic d'Espanya és del 101,2% del PIB", dict(metric="deute_public", value=101.2)),   # el PIB és el denominador
    ("Hi ha 1.200 milions d'euros en inversions", dict(value=1200.0, unit="milions")),
])
def test_slots_bilingual(text, expected):
    s = P.extract_slots(text)
    for k, v in expected.items():
        assert getattr(s, k) == v, (k, s)


def test_find_claims_dedupes_and_caps():
    text = "L'atur és del 10,9% a Espanya. L'atur és del 10,9% a Espanya. L'atur és del 11% a Espanya."
    assert len(find_claims(P, text)) == 2
    many = " ".join(f"L'atur és del {i},5% a Espanya el 2026." for i in range(100))
    assert len(find_claims(P, many)) == MAX_CLAIMS_PER_SEGMENT


# ----------------------------------------------------------------------------- normes


def test_norm_refs_ca_es_and_dates():
    refs = extract_norm_refs("La Llei 12/2023, de 24 de maig, i el Reial decret-llei 8/2023 estan en vigor.")
    assert [(r.rank, r.number) for r in refs] == [("Llei", "12/2023"), ("Reial decret-llei", "8/2023")]
    assert refs[0].claimed_date == date(2023, 5, 24) and refs[0].claimed_status == "in_force"
    es = extract_norm_refs("La Ley Orgánica 3/2018, de 5 de diciembre de 2018, fue derogada.")[0]
    assert es.rank == "Ley Orgánica" and es.claimed_date == date(2018, 12, 5) and es.claimed_status == "repealed"
    assert extract_norm_refs("Hi havia 12/2023 visitants") == []                 # sense rang no és una norma
    assert len(extract_norm_refs("La Llei 1/2022 i la Llei 1/2022 altre cop")) == 1


def test_extract_dates_default_year_and_invalid():
    assert extract_dates("el 3 de març del 2022") == [date(2022, 3, 3)]
    assert extract_dates("el 3 de març", default_year=2022) == [date(2022, 3, 3)]
    assert extract_dates("el 31 de febrer del 2022") == []                       # data impossible
    assert extract_dates("el 3 de març") == []


# ----------------------------------------------------------------------------- matcher


def test_matcher_picks_by_metric_and_territory():
    cat = load_indicators()
    m = match_indicator(Slots(metric="atur", territory="Catalunya"), cat)
    assert m.indicator.id == "atur_catalunya" and not m.assumed_territory
    m = match_indicator(Slots(metric="atur"), cat)                                # diversos territoris: ambigu
    assert m.indicator.id == "atur_espanya" and m.assumed_territory and "UE-27" in m.reason
    m = match_indicator(Slots(metric="deute_public"), cat)                        # només una sèrie: no és ambigu
    assert m.indicator.id == "deute_public_espanya" and not m.assumed_territory
    m = match_indicator(Slots(metric="ipc"), cat)                                 # Espanya per defecte (Catalunya també hi és)
    assert m.indicator.id == "ipc_espanya" and m.assumed_territory


def test_matcher_explains_why_nothing_matches():
    cat = load_indicators()
    assert "per a Barcelona" in match_indicator(Slots(metric="atur", territory="Barcelona"), cat).reason
    assert match_indicator(Slots(metric="salari"), cat).indicator is None
    assert "identificar" in match_indicator(Slots(), cat).reason


def test_uncatalogued_metric_is_unverifiable_not_misleading(settings_env):
    """Una xifra d'una mètrica sense sèrie oficial al catàleg és «No verificable», mai un veredicte contra una altra sèrie."""
    from sqlmodel import Session

    from dada.core.db import get_engine, run_migrations
    from dada.pipeline.service import verify_text

    run_migrations()
    with Session(get_engine()) as s:
        report = verify_text(s, "La renta real de los hogares ha subido un 10 % por encima de la inflación en ocho años.")
    verdicts = [c.verdict.label for c in report.claims if c.verdict]
    assert verdicts == ["No verificable"]


def test_new_indicators_pib_housing_and_catalan_cpi(settings_env):
    """Indicadors afegits el 2026-11-28 (en demo, amb dades simulades): PIB, preu de l'habitatge i IPC de Catalunya."""
    from sqlmodel import Session

    from dada.core.db import get_engine, run_migrations
    from dada.pipeline.service import verify_text

    run_migrations()
    cases = {
        "La economía española crece un 2,3 % en el tercer trimestre de 2026.": ("pib_espanya", "Verdader"),
        "El precio de la vivienda en Cataluña sube un 9,4 % en el segundo trimestre de 2026.": ("habitatge_catalunya", "Verdader"),
        "La inflación en Cataluña fue del 4,4 % en octubre de 2026.": ("ipc_catalunya", "Verdader"),
        "El precio de la vivienda ha subido un 20 % en el segundo trimestre de 2026.": ("habitatge_espanya", "Enganyós"),
    }
    with Session(get_engine()) as s:
        for text, (indicator, label) in cases.items():
            claims = [c for c in verify_text(s, text).claims if c.verdict]
            assert claims and claims[0].indicator_id == indicator and claims[0].verdict.label == label, (text, claims[0])


def test_new_indicators_income_rent_foreigners_and_employment(settings_env):
    """2a tanda (2026-11-28, en demo amb dades simulades): renda, lloguer, població estrangera, nascuts a l'estranger i ocupats."""
    from sqlmodel import Session

    from dada.core.db import get_engine, run_migrations
    from dada.pipeline.service import verify_text

    run_migrations()
    cases = {
        "La renta neta media por persona en España es de 15.500 euros en 2025.": ("renda_espanya", "Verdader"),
        "La renda mitjana per llar a Catalunya és de 43.600 euros el 2025.": ("renda_llar_catalunya", "Verdader"),
        "La renda mitjana a Catalunya és de 25.000 euros el 2025.": ("renda_catalunya", "Enganyós"),
        "El lloguer a Catalunya ha pujat un 2,1 % l'octubre de 2026.": ("lloguer_catalunya", "Verdader"),
        "El alquiler en España sube un 2,6 % en octubre de 2026.": ("lloguer_espanya", "Verdader"),
        "La població estrangera a Catalunya és d'1,598 milions de persones el tercer trimestre de 2026.": ("immigracio_catalunya", "Verdader"),
        "En España hay 7,45 millones de extranjeros en el tercer trimestre de 2026.": ("immigracio_espanya", "Verdader"),
        "A Espanya hi ha 10,38 milions de persones nascudes a l'estranger el tercer trimestre de 2026.": ("nascuts_estranger_espanya", "Verdader"),
        "España tiene 22,8 millones de ocupados en el tercer trimestre de 2026.": ("ocupacio_espanya", "Verdader"),
    }
    with Session(get_engine()) as s:
        for text, (indicator, label) in cases.items():
            claims = [c for c in verify_text(s, text).claims if c.verdict]
            assert claims and claims[0].indicator_id == indicator and claims[0].verdict.label == label, (text, claims and claims[0])


def test_euros_only_match_series_in_euros(settings_env):
    """Una xifra en euros no es compara mai amb una sèrie de persones; i una de % no es compara amb una renda en euros."""
    from sqlmodel import Session

    from dada.core.db import get_engine, run_migrations
    from dada.pipeline.service import verify_text

    run_migrations()
    with Session(get_engine()) as s:
        pop = [c for c in verify_text(s, "La població d'Espanya és de 49.935.642 euros el tercer trimestre de 2026.").claims if c.verdict]
        assert pop[0].verdict.label != "Verdader"
        pct = [c for c in verify_text(s, "La renta media por persona en España ha subido un 5 % en 2025.").claims if c.verdict]
        assert pct[0].verdict.label in ("Falta context", "No verificable")


def test_real_income_is_unverifiable_and_population_is_not_foreigners():
    p = RulesProvider()
    assert p.extract_slots("El poder adquisitivo de los salarios ha crecido un 4 %.").metric == "renda_real"
    assert p.extract_slots("La renta real de los hogares ha subido un 10 %.").metric == "renda_real"
    assert p.extract_slots("La població estrangera de Catalunya és d'1,6 milions.").metric == "immigracio"
    assert p.extract_slots("La població de Catalunya és de 8,2 milions.").metric == "poblacio"
    assert p.extract_slots("Hi ha 2,5 milions de desocupats.").metric == "atur"  # «ocupats» no casa dins «desocupats»
    assert p.extract_slots("L'atur dels estrangers ha baixat.").metric == "atur"
