"""Extracció d'articles, parsers de transcripció, ids de YouTube, resum TextRank i atribució d'actors (tot sense xarxa)."""

import pytest

from dada.modules.validator.attribution import ActorRef, attribute_actor, strip_attribution
from dada.modules.validator.safe_fetch import AccessOutcome, FetchResult, FixtureFetcher
from dada.modules.validator.summary import summarize, textrank_scores
from dada.modules.validator.transcript import (
    Cue,
    format_timestamp,
    group_cues,
    parse_cues,
    parse_timestamped_lines,
    parse_transcript,
)
from dada.modules.validator.url_extractor import article_from_text, extract_article
from dada.modules.validator.youtube import parse_video_id, watch_url


def fetched(html: str, url: str = "https://www.exemple.cat/a") -> FetchResult:
    return FetchResult(AccessOutcome.OK, url, "", status_code=200, html=html)


# ----------------------------------------------------------------------------- articles


def test_extract_demo_article(settings_env):
    res = extract_article(FixtureFetcher(settings_env).fetch("https://demo.dada.local/economia/atur-baixa"))
    art = res.article
    assert res.outcome == AccessOutcome.OK and not res.needs_manual
    assert art.title == "L'atur baixa al tercer trimestre" and art.author == "Redacció Demo" and art.site_name == "Diari Demo"
    assert art.published_at.isoformat().startswith("2026-11-20T07:30") and not art.paywall
    body = art.body
    assert "Segons l'INE" in body and "deute públic" in body
    for noise in ("Portada", "Llegeix també", "Tots els drets reservats", "no s'ha de llegir", "color: red", "INENTRADETA"):
        assert noise not in body, noise
    assert len(art.paragraphs) == 6


def test_paywall_flag_limits_analysis_and_explains(settings_env):
    res = extract_article(FixtureFetcher(settings_env).fetch("https://demo.dada.local/economia/nomes-per-a-subscriptors"))
    assert res.outcome == AccessOutcome.PAYWALL and res.needs_manual and res.article.limited and res.article.paywall
    assert "No se salta cap mur de pagament" in res.message
    assert res.article.title == "L'informe que preocupa el Govern"


def test_short_page_is_insufficient_not_ok():
    html = '<html><head><meta property="og:title" content="Titular"><meta property="og:description" content="Entradeta pública de la notícia."></head><body><div id="app"></div></body></html>'
    res = extract_article(fetched(html))
    assert res.outcome == AccessOutcome.INSUFFICIENT and res.article.limited
    assert res.article.analysis_text == "Titular. Entradeta pública de la notícia."


def test_empty_page_has_no_article():
    assert extract_article(fetched("<html><body></body></html>")).article is None


def test_failed_fetch_is_passed_through():
    r = extract_article(FetchResult(AccessOutcome.BLOCKED, "https://x.cat/a", "bloquejat", 403))
    assert r.outcome == AccessOutcome.BLOCKED and r.article is None and r.needs_manual


def test_largest_article_wins_and_teasers_are_ignored():
    teaser = "<article><p>Titular d'una altra notícia relacionada que és curta però passa el límit.</p></article>"
    main = "<article>" + "".join(f"<p>Paràgraf principal número {i} amb prou text per comptar com a cos de la notícia.</p>" for i in range(8)) + "</article>"
    art = extract_article(fetched(f"<html><body>{teaser}{main}{teaser}</body></html>")).article
    assert all("principal" in p for p in art.paragraphs) and len(art.paragraphs) == 8


def test_json_ld_author_variants_and_unsafe_values():
    html = (
        '<html><head><script type="application/ld+json">{"@type":"NewsArticle","headline":"T","author":'
        '[{"name":"Anna"},{"name":"Bernat"},"https://perfil/x",{"url":"x"}],"publisher":{"name":"Mitjà"},"datePublished":"no és data"}</script>'
        "</head><body><article>" + "<p>" + "Frase llarga de prova per fer cos de text. " * 15 + "</p></article></body></html>"
    )
    art = extract_article(fetched(html)).article
    assert art.author == "Anna, Bernat" and art.site_name == "Mitjà" and art.published_at is None


def test_hostile_html_does_not_break():
    html = "<p>" * 3000 + "<article><script>" + "<" * 5000 + "<p>x" + "</p>" * 3000 + "<svg><p>no</svg>" * 50
    assert extract_article(fetched(html)) is not None


def test_article_from_text_manual():
    art = article_from_text(" Titular <b>manual</b> ", "Primer paràgraf.\n\nSegon paràgraf.\n\n\n")
    assert art.title == "Titular manual" and art.paragraphs == ["Primer paràgraf.", "Segon paràgraf."]


# ----------------------------------------------------------------------------- transcripcions

VTT = """WEBVTT

NOTE això és un comentari
00:00:01.000 --> 00:00:03.000 align:start position:0%
Hola a <c.colorE5E5E5>tots</c> i <00:00:02.000><c>totes</c>

00:00:03.000 --> 00:00:05.000
Hola a tots i totes
l'atur és del 10,9%

00:00:05.000 --> 00:00:07.000
l'atur és del 10,9%
i baixa &amp; baixa

00:01:05,500 --> 00:01:08,000
[Música]

1:02:03.250 --> 1:02:05.000
Final.
"""


def test_parse_vtt_cleans_tags_entities_noise_and_rolling_duplicates():
    cues = parse_cues(VTT)
    assert [c.text for c in cues] == ["Hola a tots i totes", "l'atur és del 10,9%", "i baixa & baixa", "Final."]
    assert cues[0].start_s == 1.0 and cues[0].end_s == 3.0 and cues[3].start_s == 3723.25


def test_parse_srt():
    srt = "1\r\n00:00:01,500 --> 00:00:03,000\r\nPrimera línia\r\nsegona línia\r\n\r\n2\r\n00:00:04,000 --> 00:00:05,000\r\nAltra cue\r\n"
    cues, fmt = parse_transcript(srt)
    assert fmt == "vtt_srt" and [(c.start_s, c.text) for c in cues] == [(1.5, "Primera línia segona línia"), (4.0, "Altra cue")]


def test_parse_youtube_copied_formats():
    inline = "0:00 Bona nit\n0:04 l'atur és del 10,9%\n1:02:03 final"
    stacked = "0:00\nBona nit\n\n0:04\nl'atur és\ndel 10,9%\n"
    assert [(c.start_s, c.text) for c in parse_timestamped_lines(inline)] == [(0.0, "Bona nit"), (4.0, "l'atur és del 10,9%"), (3723.0, "final")]
    cues, fmt = parse_transcript(stacked)
    assert fmt == "timestamped" and [(c.start_s, c.text) for c in cues] == [(0.0, "Bona nit"), (4.0, "l'atur és del 10,9%")]


def test_invalid_minutes_are_not_timestamps():
    cues, fmt = parse_transcript("12:75 això no és una marca\nni aquesta 3:99 tampoc")
    assert fmt == "plain" and all(c.start_s is None for c in cues)


def test_plain_text_has_no_timestamps():
    cues, fmt = parse_transcript("Un paràgraf.\n\nUn altre paràgraf.")
    assert fmt == "plain" and len(cues) == 2 and cues[0].start_s is None


def test_group_cues_limits_and_start_at():
    cues = [Cue(float(i * 10), f"Frase número {i} de la transcripció amb unes quantes paraules més per fer cos.", float(i * 10 + 9)) for i in range(40)]
    segs = group_cues(cues)
    assert len(segs) > 3 and all(len(s.text) <= 1200 for s in segs)
    assert all((s.end_s or 0) - (s.start_s or 0) <= 60 for s in segs)
    assert [c for s in segs for c in s.text.split("Frase número ")[1:]] and "".join(s.text for s in segs).count("Frase número") == 40
    seg = segs[1]
    target = "Frase número 8 de la transcripció"
    owner = next(s for s in segs if target in s.text)
    assert owner.start_at(target) == 80.0
    assert seg.start_at("frase inexistent") == seg.start_s


def test_transcript_limits_cues():
    big = "\n".join(f"00:00:{i % 60:02d}.000 --> 00:00:{i % 60:02d}.500\nx{i}\n" for i in range(30000))
    assert len(parse_cues(big)) <= 20_000


def test_format_timestamp():
    assert format_timestamp(None) == "" and format_timestamp(75.9) == "1:15" and format_timestamp(3723) == "1:02:03"


# ----------------------------------------------------------------------------- YouTube


@pytest.mark.parametrize(("url", "vid"), [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"), ("https://youtube.com/watch?v=dQw4w9WgXcQ&t=30s", "dQw4w9WgXcQ"),
    ("https://youtu.be/dQw4w9WgXcQ?si=abc", "dQw4w9WgXcQ"), ("https://m.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"), ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"), ("demo-atur-01", "demo-atur-01"),
])
def test_parse_video_id_accepts(url, vid):
    assert parse_video_id(url) == vid


@pytest.mark.parametrize("url", [
    "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ", "https://notyoutube.com/watch?v=dQw4w9WgXcQ",
    "https://evil.com/watch?v=dQw4w9WgXcQ", "https://www.youtube.com/watch?v=curt", "https://www.youtube.com/watch?v=" + "a" * 12,
    "https://www.youtube.com/", "javascript:alert(1)", "https://usuari@www.youtube.com/watch?v=dQw4w9WgXcQ", "", "demo-", "x" * 600,
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ/../../x?",
])
def test_parse_video_id_rejects(url):
    assert parse_video_id(url) is None


def test_watch_url_only_for_valid_ids():
    assert watch_url("dQw4w9WgXcQ", 75.7) == "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=75s"
    assert watch_url("dQw4w9WgXcQ") == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert watch_url("demo-atur-01", 5) is None and watch_url('x"><script>', 1) is None


# ----------------------------------------------------------------------------- resum TextRank

TEXT = [
    ("L'atur a Espanya ha baixat i la taxa d'atur és la més baixa dels darrers anys segons l'enquesta oficial.", None),
    ("Els sindicats valoren que la taxa d'atur baixi, però recorden que molts contractes són temporals i precaris.", None),
    ("El partit de la màxima audiència de la jornada es va jugar ahir a la nit amb molt de públic a l'estadi.", None),
    ("L'enquesta oficial confirma que la taxa d'atur baixa mentre l'ocupació creix en gairebé tots els sectors.", None),
    ("La patronal assegura que l'atur baixa gràcies a la contractació estable i demana mantenir la reforma laboral.", None),
]


def test_summary_is_deterministic_literal_and_ordered():
    a, b = summarize(TEXT, n=3), summarize(TEXT, n=3)
    assert a == b and len(a) == 3
    originals = [t for t, _ in TEXT]
    assert all(s.text in originals for s in a)                             # frases literals, mai text nou
    assert [originals.index(s.text) for s in a] == sorted(originals.index(s.text) for s in a)
    assert "partit" not in " ".join(s.text for s in a)                      # la frase fora de tema no és central


def test_summary_edge_cases():
    assert summarize([]) == [] and summarize([("curta", None)]) == []
    assert len(summarize(TEXT[:2], n=3)) == 2
    assert textrank_scores([]) == [] and len(textrank_scores(["x"])) == 1
    long = ("Una frase massa llarga per ser citada. " * 20, None)
    assert summarize([long]) == []                                         # > 300 caràcters: no es cita
    assert abs(sum(textrank_scores([t for t, _ in TEXT])) - 1.0) < 1e-6


def test_summary_keeps_start_seconds():
    items = [(t, float(i * 10)) for i, (t, _) in enumerate(TEXT)]
    assert all(s.start_s is not None for s in summarize(items))


# ----------------------------------------------------------------------------- atribució

ACTORS = [ActorRef(1, "marta-vidal-demo", "Marta Vidal (demo)"), ActorRef(2, "joan-serra-demo", "Joan Serra (demo)")]


@pytest.mark.parametrize(("sentence", "slug"), [
    ("Marta Vidal (demo) ha afirmat que l'atur és del 14%.", "marta-vidal-demo"),
    ("Segons Joan Serra, el topall als lloguers ha reduït l'oferta.", "joan-serra-demo"),
    ("«L'atur baixa», va dir Marta Vidal.", "marta-vidal-demo"),
    ("Segons MARTA VIDAL l'atur és del 14%.", "marta-vidal-demo"),
    ("Marta Vidal ha dicho que el paro baja.", "marta-vidal-demo"),
])
def test_attribute_actor(sentence, slug):
    assert attribute_actor(sentence, ACTORS).slug == slug


@pytest.mark.parametrize("sentence", [
    "Marta Vidal va visitar l'escola.",                                      # sense verb de citació
    "Marta Vidal i Joan Serra han afirmat que l'atur baixa.",                 # ambigu: dos actors
    "Segons l'INE, l'atur és del 10,9%.",                                    # cap actor
    "Segons Marta Vidalosa l'atur baixa.",                                   # nom no complet
])
def test_attribute_actor_none(sentence):
    assert attribute_actor(sentence, ACTORS) is None


def test_strip_attribution():
    s = strip_attribution("Marta Vidal (demo) ha afirmat que la reforma laboral ha fracassat i que l'atur és del 14%.", "Marta Vidal (demo)")
    assert s == "La reforma laboral ha fracassat i que l'atur és del 14%."
    assert strip_attribution("Marta Vidal ha dit.", "Marta Vidal (demo)") == "Marta Vidal ha dit."      # massa curt: es deixa tal qual
