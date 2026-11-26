from datetime import UTC, date, datetime

import pytest

from dada.ai.schemas import Slots
from dada.connectors.official.base import DataPoint, IndicatorDef, NormRecord, NormResult, SeriesResult
from dada.core.analysis_config import VerdictRules
from dada.pipeline.slot_extractor import NormRef
from dada.pipeline.verdict_engine import fmt, judge_norm, judge_series, judge_unverifiable

RULES = VerdictRules()
NOW = datetime(2026, 11, 26, tzinfo=UTC)

RATE = IndicatorDef(id="atur", name="Taxa d'atur", metric="atur", territory="Espanya", source="ine", series_id="X",
                    unit="%", kind="rate", frequency="quarterly", human_url="https://x")
LEVEL = IndicatorDef(id="pob", name="Població", metric="poblacio", territory="Espanya", source="ine", series_id="Y",
                     unit="persones", kind="level", frequency="quarterly", human_url="https://y")
ANNUAL = LEVEL.model_copy(update={"id": "pobcat", "frequency": "annual"})


def series(ind, rows):
    return SeriesResult(indicator_id=ind.id, source=ind.source, series_id=ind.series_id, name=ind.name, unit=ind.unit,
                        frequency=ind.frequency, points=[DataPoint(period=p, value=v) for p, v in rows], api_url="u",
                        human_url=ind.human_url, queried_at=NOW)


ATUR = series(RATE, [("2026T1", 11.8), ("2026T2", 11.4), ("2026T3", 10.9)])
POB = series(LEVEL, [("2026T1", 49_000_000), ("2026T2", 49_500_000), ("2026T3", 50_000_000)])


def j(slots, ser=ATUR, ind=RATE, **kw):
    return judge_series(slots, ser, ind, RULES, **kw)


@pytest.mark.parametrize(("claimed", "label"), [
    (10.9, "Verdader"), (10.8, "Verdader"), (11.05, "Verdader"),     # dins ±0,15 pp
    (11.3, "Dada imprecisa"), (10.0, "Dada imprecisa"), (11.9, "Dada imprecisa"),   # fins a 1 pp
    (12.0, "Enganyós"), (14.0, "Enganyós"), (5.0, "Enganyós"),
])
def test_rate_tolerances(claimed, label):
    r = j(Slots(metric="atur", value=claimed, unit="%", period="2026T3"))
    assert r.label == label
    assert r.official_value == 10.9 and r.official_period == "2026T3" and r.difference_kind == "pp"


def test_rate_boundaries_are_inclusive():
    assert j(Slots(value=10.9 + 0.15, unit="%", period="2026T3")).label == "Verdader"
    assert j(Slots(value=10.9 + 0.16, unit="%", period="2026T3")).label == "Dada imprecisa"
    assert j(Slots(value=10.9 + 1.0, unit="%", period="2026T3")).label == "Dada imprecisa"
    assert j(Slots(value=10.9 + 1.01, unit="%", period="2026T3")).label == "Enganyós"


@pytest.mark.parametrize(("claimed", "unit", "label"), [
    (50_000_000, None, "Verdader"), (49_500_000, None, "Verdader"),      # ±2% (1.000.000 de 50M)
    (48_000_000, None, "Dada imprecisa"), (44_000_000, None, "Enganyós"),
    (50, "milions", "Verdader"), (49.5, "milions", "Verdader"), (40, "milions", "Enganyós"),
])
def test_level_tolerances_and_unit_conversion(claimed, unit, label):
    r = j(Slots(metric="poblacio", value=claimed, unit=unit, period="2026T3"), POB, LEVEL)
    assert r.label == label and r.difference_kind == "%"


def test_incompatible_unit_is_unverifiable():
    r = j(Slots(value=1100, unit="euros", period="2026T3"), POB, LEVEL)
    assert r.label == "No verificable" and "euros" in r.rationale
    assert j(Slots(value=10.9, unit="milions", period="2026T3")).label == "No verificable"


def test_missing_period_downgrades_true_to_context_but_not_false():
    r = j(Slots(value=10.9, unit="%"))
    assert r.label == "Falta context" and "no precisa el període" in r.rationale and r.needs_review
    assert j(Slots(value=14.0, unit="%")).label == "Enganyós"           # una xifra errònia segueix sent errònia
    assert judge_series(Slots(value=10.9, unit="%"), ATUR, RATE, VerdictRules(downgrade_true_without_period=False)).label == "Verdader"


def test_assumed_territory_downgrades_true():
    r = j(Slots(value=10.9, unit="%", period="2026T3"), assumed_territory=True)
    assert r.label == "Falta context" and "territori" in r.rationale


def test_period_granularity_mismatch_and_not_found():
    r = j(Slots(value=10.9, unit="%", period="2026"))               # any vs sèrie trimestral
    assert r.label == "Falta context" and "trimestral" in r.rationale
    r = j(Slots(value=10.9, unit="%", period="2019T1"))
    assert r.label == "No verificable" and "2026T1" in r.rationale   # diu el rang disponible
    annual = series(ANNUAL, [("2024", 8_000_000), ("2025", 8_100_000)])
    assert j(Slots(value=8.1, unit="milions", period="2025"), annual, ANNUAL).label == "Verdader"


@pytest.mark.parametrize(("comp", "claimed", "label"), [
    ("more_than", 10.0, "Verdader"), ("more_than", 10.9, "Dada imprecisa"), ("more_than", 12.0, "Enganyós"),
    ("less_than", 12.0, "Verdader"), ("less_than", 10.0, "Dada imprecisa"), ("less_than", 8.0, "Enganyós"),
])
def test_more_less_than(comp, claimed, label):
    assert j(Slots(value=claimed, unit="%", period="2026T3", comparator=comp)).label == label


def test_about_uses_wider_tolerance():
    assert j(Slots(value=11.2, unit="%", period="2026T3")).label == "Dada imprecisa"
    assert j(Slots(value=11.2, unit="%", period="2026T3", comparator="about")).label == "Verdader"   # 0,15 x 2,5 = 0,375


def test_trend_direction():
    down = j(Slots(value=10.9, unit="%", period="2026T3", comparator="down"))
    assert down.label == "Verdader" and any(c.name == "tendència" and c.passed for c in down.checks)
    up = j(Slots(value=10.9, unit="%", period="2026T3", comparator="up"))
    assert up.label == "Enganyós" and "tendència" in up.rationale
    only_trend = j(Slots(period="2026T3", comparator="down"))                # sense xifra
    assert only_trend.label == "Verdader"
    first = j(Slots(period="2026T1", comparator="up"))                       # sense període anterior
    assert first.label == "No verificable"


def test_no_value_nor_trend_is_unverifiable():
    r = j(Slots(metric="atur", period="2026T3"))
    assert r.label == "No verificable"


def test_confidence_and_review_flags():
    sure = j(Slots(value=10.9, unit="%", period="2026T3"))
    assert sure.confidence == 0.9 and not sure.needs_review
    llm = j(Slots(value=10.9, unit="%", period="2026T3", engine="llm"))
    assert llm.confidence == 0.75 and not llm.needs_review                   # penalització per LLM
    shaky = j(Slots(value=10.9, unit="%", engine="llm"))
    assert shaky.label == "Falta context" and shaky.needs_review
    assert judge_unverifiable("sense font", RULES).needs_review


def test_catalan_number_format():
    assert fmt(10.9, "%") == "10,9 %" and fmt(49_805_419) == "49.805.419" and fmt(1100.0) == "1.100" and fmt(0.15) == "0,15"


# ------------------------------------------------------------------------------ normes

LAW_A = NormRecord(source="boe", identifier="BOE-A-2023-12203", rank="Ley", number="12/2023",
                   title="Ley 12/2023, de 24 de mayo, por el derecho a la vivienda.", date="2023-05-24", in_force=True, url="u1")
LAW_B = NormRecord(source="boe", identifier="BOE-A-2023-26637", rank="Ley", number="12/2023",
                   title="Ley 12/2023, de 23 de noviembre, de los servicios de prevención y extinción de incendios.",
                   date="2023-11-23", in_force=True, url="u2")


def norm(recs):
    return NormResult(query="q", records=recs, api_urls=["a"], queried_at=NOW)


def jn(ref, text, recs):
    return judge_norm(ref, text, norm(recs), RULES)


def test_norm_not_found_is_unverifiable():
    r = jn(NormRef("Ley", "99/2099"), "La Ley 99/2099 regula tot.", [])
    assert r.label == "No verificable" and r.needs_review


def test_norm_date_matching_uses_candidates_to_disambiguate():
    ref = NormRef("Ley", "12/2023", claimed_date=date(2023, 5, 24))
    r = jn(ref, "La Ley 12/2023, de 24 de mayo", [LAW_A, LAW_B])
    assert r.label == "Verdader" and r.official_period == "2023-05-24"
    wrong_day = jn(NormRef("Ley", "12/2023", claimed_date=date(2023, 5, 25)), "x", [LAW_A])
    assert wrong_day.label == "Dada imprecisa" and "24 de maig de 2023" in wrong_day.rationale
    wrong_year = jn(NormRef("Ley", "12/2023", claimed_date=date(2021, 5, 24)), "x", [LAW_A])
    assert wrong_year.label == "Enganyós"


def test_norm_ambiguous_without_date_needs_context():
    r = jn(NormRef("Ley", "12/2023"), "La Ley 12/2023 és important", [LAW_A, LAW_B])
    assert r.label == "Falta context" and "2 normes" in r.rationale


def test_norm_status_and_topic_checks():
    repealed = jn(NormRef("Ley", "12/2023", claimed_status="repealed"), "La Ley 12/2023 està derogada", [LAW_A])
    assert repealed.label == "Enganyós" and "vigent" in repealed.rationale
    in_force = jn(NormRef("Ley", "12/2023", claimed_status="in_force"), "La Ley 12/2023 està vigente", [LAW_A])
    assert in_force.label == "Verdader"
    on_topic = jn(NormRef("Ley", "12/2023"), "La Ley 12/2023 garantiza el derecho a la vivienda", [LAW_A])
    assert on_topic.label == "Verdader"
    off_topic = jn(NormRef("Ley", "12/2023"), "La Ley 12/2023 prohíbe los coches diésel", [LAW_A])
    assert off_topic.label == "Falta context"
