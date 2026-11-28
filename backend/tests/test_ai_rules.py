import pytest

from dada.ai.rules.provider import RulesProvider


@pytest.fixture(scope="module")
def p():
    return RulesProvider()


def test_framing_separates_neutral_from_alarmist(p):
    calm = p.score_framing("Presentat el pla de millora de Rodalies: calendari i principals obres")
    loud = p.score_framing("Alarma en los barrios: se disparan los robos y el Gobierno mira hacia otro lado")
    assert calm.score == 0 and calm.label == "informatiu"
    assert loud.score > 25 and "alarma" in loud.matched_emotional
    assert loud.emotional == 1.0


def test_framing_clickbait_signals(p):
    r = p.score_framing("¡NO VAS A CREER lo que ha pasado con el paro!")
    assert r.clickbait >= 1.0 and {"exclamació", "MAJÚSCULES"} <= set(r.matched_clickbait)
    assert p.score_framing("10 claves para entender la subida del alquiler").clickbait >= 0.5
    # les sigles curtes (INE, PIB) no compten com a MAJÚSCULES
    assert "MAJÚSCULES" not in p.score_framing("L'INE publica l'IPC i el PIB").matched_clickbait


def test_framing_breakdown_is_exposed_and_bounded(p):
    r = p.score_framing("Escandalosa crisis: el caos histórico que nadie esperaba!")
    assert 0 <= r.score <= 100
    assert r.matched_evaluative and r.matched_emotional
    assert r.score == pytest.approx(100 * (0.35 * r.clickbait + 0.30 * r.evaluative + 0.35 * r.emotional), abs=0.2)


def test_framing_is_deterministic(p):
    t = "Los alcaldes reclaman más policías ante el aumento de delitos"
    assert p.score_framing(t) == p.score_framing(t)


def test_quoted_actors(p):
    r = p.score_framing("El Govern exigeix una fiscalitat pròpia en la negociació del finançament")
    assert r.quoted_actors == ["Govern"]
    r = p.score_framing("Els metges tornen al carrer", "Els col·lectius mèdics acusen l'administració. «Ens estan empenyent cap a la privatització»")
    assert r.quote_count == 1
    r = p.score_framing("Reforma fiscal", "Segons el ministre Montero, la mesura és urgent")
    assert any("Montero" in a for a in r.quoted_actors)
    r = p.score_framing("Els sindicats xifren el seguiment en més del 70%")
    assert r.quoted_actors == ["sindicats"]
    # sense duplicats per majúscules/minúscules
    assert len(p.score_framing("Vecinos denuncian robos", "Los vecinos denuncian más robos").quoted_actors) == 1


def test_claims_factual_vs_opinion(p):
    text = (
        "Segons l'INE, l'atur ha baixat al 10,9% el 2026. Crec que el Govern hauria de fer més. "
        "És una vergonya absoluta. Hola."
    )
    claims = p.classify_claims(text)
    assert [c.kind for c in claims] == ["factual", "opinion", "opinion"]  # «Hola.» és massa curta
    assert claims[0].check_worthy and not claims[1].check_worthy
    assert all(c.text in text for c in claims)  # frases literals


def test_claims_neutral_sentence_is_unknown(p):
    c = p.classify_claims("Els ministres es reuniran demà a la sala gran del palau.")[0]
    assert c.kind == "unknown" and not c.check_worthy


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("L'atur a Catalunya és del 10,9% el tercer trimestre del 2026",
         dict(metric="atur", territory="Catalunya", period="2026T3", value=10.9, unit="%")),
        ("El preu mitjà del lloguer a Barcelona supera els 1.100 euros",
         dict(metric="lloguer", territory="Barcelona", value=1100.0, unit="euros", comparator="more_than")),
        ("En 2025 el deuda pública de España fue del 101,2% del PIB",
         dict(metric="deute_public", territory="Espanya", period="2025", value=101.2, unit="%")),
        ("La inflació va baixar al 2,4% a Espanya", dict(metric="ipc", value=2.4, comparator="down")),
    ],
)
def test_slots(p, text, expected):
    s = p.extract_slots(text)
    for k, v in expected.items():
        assert getattr(s, k) == v, (k, s)


def test_slots_year_is_not_a_value(p):
    s = p.extract_slots("El 2026 l'atur va ser del 8,7%")
    assert s.value == 8.7 and s.period == "2026"


def test_stance_contradiction_needs_review(p):
    r = p.stance(
        "Els topalls als lloguers són l'única solució a l'emergència habitacional.",
        "Els topalls als lloguers han reduït l'oferta i són contraproduents.",
    )
    assert r.relation == "contradictory" and r.needs_review
    assert p.stance("Plou molt avui a la ciutat", "Els topalls als lloguers són contraproduents").relation == "unrelated"


def test_periods_months_and_reference_dates():
    """Errors trobats amb declaracions reals (28-11-2026): el mes és el període; les dates de referència no ho són."""
    from dada.ai.rules.provider import RulesProvider

    p = RulesProvider()
    cases = {
        "La inflación en octubre de 2026 fue del 4,9 %.": ("ipc", "2026-10", 4.9),
        "L'IPC de març de 2026 va ser del 3,4 %.": ("ipc", "2026-03", 3.4),
        "La inflación está en el 4,9 %, la más alta desde febrero de 2023.": ("ipc", None, 4.9),
        "L'atur va ser del 10,18 % el tercer trimestre de 2026, respecte al 2025.": ("atur", "2026T3", 10.18),
        "El paro bajó al 9,9 % en 2025 frente a 2024.": ("atur", "2025", 9.9),
        "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.": ("atur", "2026T3", 10.9),
    }
    for text, (metric, period, value) in cases.items():
        s = p.extract_slots(text)
        assert (s.metric, s.period, s.value) == (metric, period, value), text


def test_uncatalogued_metric_wins_over_a_later_one():
    """«La renda… per sobre de la inflació»: la mètrica és la renda (primera), no l'IPC."""
    from dada.ai.rules.provider import RulesProvider

    p = RulesProvider()
    # des del 2026-11-28 la renda REAL té mètrica pròpia (sense sèrie): no es compara amb la renda nominal ni amb l'IPC
    assert p.extract_slots("La renta real de los hogares ha subido un 10 % por encima de la inflación.").metric == "renda_real"
    assert p.extract_slots("El precio de la vivienda ha subido un 12 % en un año.").metric == "habitatge"
    assert p.extract_slots("Hay 7 millones de inmigrantes en España.").metric == "immigracio"
    assert p.extract_slots("Las pensiones han subido un 2,8 %.").metric == "pensions"


def test_change_magnitude_is_a_value_not_a_trend():
    """«creix UN 2,3 %» és la variació (valor); «ha baixat AL 4,1 %» és tendència + valor."""
    from dada.ai.rules.provider import RulesProvider

    p = RulesProvider()
    assert p.extract_slots("La economía crece un 2,3 % en el tercer trimestre.").comparator is None
    assert p.extract_slots("El preu de l'habitatge puja un 10 % a Catalunya.").comparator is None
    assert p.extract_slots("La inflación ha bajado al 4,1 %.").comparator == "down"
    assert p.extract_slots("L'atur ha pujat fins al 11 %.").comparator == "up"
