"""Vista «Com s'explica»: enfocament per regles (config/focus.yaml) i comparació dins d'un tema, amb capes separades."""

import pytest

from dada.core.config import ROOT
from dada.core.synonyms import load_synonyms
from dada.modules.press.catalog import load_outlet_configs
from dada.modules.press.focus import INDETERMINAT, build_focus_config, classify_focus, focus_config

CASES = [
    ("L'atur baixa al 10,9 % el tercer trimestre i marca un mínim històric", "dada_xifra"),
    ("Los docentes se enfrentan a los Mossos en plena huelga", "conflicte"),
    ("Famílies desnonades: una mare i dos fills dormen al cotxe", "consequencia_humana"),
    ("Sánchez asegura que el Gobierno no subirá los impuestos", "declaracio_politica"),
    ("El Congrés aprova la llei i el ple tramita les esmenes", "procediment"),
]


@pytest.mark.parametrize(("title", "expected"), CASES)
def test_focus_classification_is_deterministic_and_explains_itself(title, expected):
    r = classify_focus(title)
    assert r.primary == expected and r.engine == "rules" and r.approximate
    assert r.matched[expected]  # sempre es mostren els termes que l'han activat
    assert classify_focus(title) == r  # determinista


def test_bilingual_headlines_get_the_same_focus():
    assert classify_focus("El Govern assegura que no pujarà els impostos").primary == classify_focus(
        "El Gobierno asegura que no subirá los impuestos"
    ).primary == "declaracio_politica"


def test_summary_counts_less_than_title_and_neutral_text_is_undetermined():
    cfg = focus_config()
    neutral = classify_focus("Bon dia i bona tarda a tothom")
    assert neutral.primary == INDETERMINAT and neutral.primary_label == "Sense enfocament clar"
    only_summary = classify_focus("Notícia del dia", "Hi ha una xifra nova", cfg)
    assert only_summary.scores["dada_xifra"] == 1 < cfg.min_score and only_summary.primary == INDETERMINAT


def test_ties_are_resolved_by_priority_order():
    # un terme de conflicte i un de procediment al titular (mateix pes): guanya el que té més prioritat (conflicte)
    r = classify_focus("Vaga i votació")
    assert r.scores["conflicte"] == r.scores["procediment"] and r.primary == "conflicte" and "procediment" in r.secondary


def test_priority_must_reference_existing_focuses():
    with pytest.raises(ValueError, match="inexistents"):
        build_focus_config({"enfocaments": {"a": {"etiqueta": "A"}}, "prioritat": ["b"]}, load_synonyms(ROOT / "config" / "synonyms.yaml"))


# ------------------------------------------------------------------ API


def _topic_with_most_outlets(client) -> dict:
    return max(client.get("/api/topics").json(), key=lambda t: t["outlet_count"])


def test_explicacio_separates_human_classification_from_text_analysis(client):
    topic = _topic_with_most_outlets(client)
    r = client.get(f"/api/topics/{topic['id']}/explicacio")
    assert r.status_code == 200
    out = r.json()
    assert out["rows"] and "aproximades" in out["notice"] and out["limits"]
    yaml_by_slug = {c.slug: c for c in load_outlet_configs(ROOT / "config")}
    for row in out["rows"]:
        cfg = yaml_by_slug[row["outlet_slug"]]
        # capa humana: ve només del YAML revisat
        assert row["classification"]["estat"] == "revisat" and row["classification"]["revisor"] == "Pol"
        assert row["classification"]["esquerra_dreta"]["valor"] == cfg.eixos.esquerra_dreta.valor
        # capa automàtica: regles, sense IA, amb termes activats
        a = row["analysis"]
        assert a["engine"] == "rules" and a["ai_assisted"] is False and a["focus"]["approximate"] is True
        assert a["focus"]["primary"] in out["focus_labels"]
        # separació: l'anàlisi del text no conté cap camp de classificació del mitjà (ni a l'inrevés)
        assert not {"esquerra_dreta", "nacional"} & set(a) and "framing" not in row["classification"]
    assert sum(out["focus_distribution"].values()) == len(out["rows"])


def test_explicacio_sorting_by_load_voices_and_focus(client):
    tid = _topic_with_most_outlets(client)["id"]
    rows = lambda **q: client.get(f"/api/topics/{tid}/explicacio", params=q).json()["rows"]  # noqa: E731

    score = lambda r: r["analysis"]["framing"]["score"] if r["analysis"]["framing"] else -1  # noqa: E731
    desc = [score(r) for r in rows(sort="carrega", order="desc")]
    assert desc == sorted(desc, reverse=True)
    assert [score(r) for r in rows(sort="carrega", order="asc")] == sorted(desc)

    voices = [len(r["analysis"]["voices"]) for r in rows(sort="veus", order="desc")]
    assert voices == sorted(voices, reverse=True)

    focus_order = ["conflicte", "consequencia_humana", "dada_xifra", "declaracio_politica", "procediment", "indeterminat"]
    ranks = [focus_order.index(r["analysis"]["focus"]["primary"]) for r in rows(sort="enfocament", order="desc")]
    assert ranks == sorted(ranks)


def test_explicacio_errors(client):
    tid = _topic_with_most_outlets(client)["id"]
    assert client.get(f"/api/topics/{tid}/explicacio", params={"sort": "ideologia"}).status_code == 422
    assert client.get(f"/api/topics/{tid}/explicacio", params={"order": "sideways"}).status_code == 422
    assert client.get("/api/topics/99999/explicacio").status_code == 404


def test_default_order_is_neutral_chronological(client):
    """Per defecte NO s'ordena per càrrega: cap mitjà queda com a «el pitjor» només per l'ordre inicial."""
    tid = _topic_with_most_outlets(client)["id"]
    out = client.get(f"/api/topics/{tid}/explicacio").json()
    assert out["sort"] == "data" and out["order"] == "asc"
    dates = [r["published_at"] for r in out["rows"]]
    assert dates == sorted(dates)
    for sort in ("veus", "enfocament"):  # `asc` també funciona i inverteix `desc`
        asc = [r["article_id"] for r in client.get(f"/api/topics/{tid}/explicacio", params={"sort": sort, "order": "asc"}).json()["rows"]]
        desc = [r["article_id"] for r in client.get(f"/api/topics/{tid}/explicacio", params={"sort": sort, "order": "desc"}).json()["rows"]]
        assert sorted(asc) == sorted(desc)
