"""Vista «Com s'explica»: compara els titulars d'un mateix tema segons com exposen la informació.

Dues capes SEPARADES, mai barrejades (AI Act: supervisió humana i transparència):
- `classification`: classificació del MITJÀ feta per persones (YAML revisat). No depèn del text d'aquest titular.
- `analysis`: anàlisi AUTOMÀTICA del TEXT per regles, sense IA generativa: càrrega del llenguatge (framing), veus citades
  i enfocament. Descriu un titular, no jutja el mitjà; sempre amb els termes que l'han activat.
"""

from collections import defaultdict
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from dada.modules.press.analysis import FramingOut, Snapshot, _framing_out
from dada.modules.press.focus import INDETERMINAT, FocusOut, classify_focus, focus_config

SortKey = Literal["data", "carrega", "veus", "enfocament"]

NOTICE = (
    "Anàlisi automàtica del text per regles (llistes de paraules), sense IA generativa. Les etiquetes d'enfocament són "
    "aproximades i no mesuren veritat ni biaix del mitjà. La classificació del mitjà és una valoració humana revisada, "
    "independent d'aquest text."
)
LIMITS = [
    "Llistes de paraules: no entenen ironia, negacions ni context.",
    "Només es veu el titular i l'entradeta (mai el cos de la notícia); un enfocament pot quedar fora del que es veu.",
    "Un titular pot tenir diversos enfocaments; es mostra el principal i els secundaris.",
    "Les veus citades són només les que el titular o l'entradeta atribueixen explícitament.",
    "La classificació del mitjà (esquerra-dreta, nacional) és un judici humà revisable, no una mesura.",
]


class AxisOut(BaseModel):
    valor: int
    fonts: int  # nombre de fonts citades al YAML


class OutletClassification(BaseModel):
    """Valoració humana del mitjà (config/outlets/*.yaml)."""

    esquerra_dreta: AxisOut | None
    nacional: AxisOut | None
    estat: str
    revisor: str | None
    revisat_el: date | None
    propietat_verificada: bool


class TextAnalysis(BaseModel):
    """Anàlisi automàtica d'aquest titular (regles)."""

    framing: FramingOut | None
    focus: FocusOut
    voices: list[str]
    quote_count: int
    engine: str = "rules"
    ai_assisted: bool = False


class ExplainRow(BaseModel):
    article_id: int
    title: str
    summary: str
    url: str
    published_at: datetime
    outlet_slug: str
    outlet_name: str
    classification: OutletClassification
    analysis: TextAnalysis


class VoiceCoverage(BaseModel):
    name: str
    outlets: list[str]
    count: int


class ExplainOut(BaseModel):
    topic_id: int
    label: str
    sort: SortKey
    order: Literal["asc", "desc"]
    notice: str = NOTICE
    limits: list[str] = LIMITS
    focus_labels: dict[str, str]
    focus_distribution: dict[str, int]
    voices: list[VoiceCoverage]
    rows: list[ExplainRow]


def _axis(spectrum: dict, key: str) -> AxisOut | None:
    ax = (spectrum or {}).get(key)
    return AxisOut(valor=ax["valor"], fonts=len(ax.get("fonts") or [])) if ax else None


def explain_topic(snap: Snapshot, cid: int, sort: SortKey = "data", order: Literal["asc", "desc"] = "asc") -> ExplainOut:
    cfg = focus_config()
    rows: list[ExplainRow] = []
    voice_outlets: dict[str, set[str]] = defaultdict(set)
    voice_count: dict[str, int] = defaultdict(int)
    distribution: dict[str, int] = defaultdict(int)
    for a in snap.by_cluster[cid]:
        o = snap.outlets[a.outlet_id]
        f = snap.framing.get(a.id)
        focus = classify_focus(a.title, a.summary, cfg)
        voices = list(f.quoted_actors or []) if f else []
        for v in voices:
            voice_outlets[v].add(o.slug)
            voice_count[v] += 1
        distribution[focus.primary] += 1
        rows.append(
            ExplainRow(
                article_id=a.id, title=a.title, summary=a.summary, url=a.url, published_at=a.published_at,
                outlet_slug=o.slug, outlet_name=o.name,
                classification=OutletClassification(
                    esquerra_dreta=_axis(o.spectrum, "esquerra_dreta"), nacional=_axis(o.spectrum, "nacional"),
                    estat=o.status, revisor=o.reviewer, revisat_el=o.reviewed_at,
                    propietat_verificada=bool((o.ownership or {}).get("verificat")),
                ),
                analysis=TextAnalysis(
                    framing=_framing_out(f) if f else None, focus=focus, voices=voices,
                    quote_count=f.quote_count if f else 0,
                ),
            )
        )

    def key(r: ExplainRow):
        if sort == "data":
            return (r.published_at,)
        if sort == "veus":
            return (len(r.analysis.voices), r.analysis.quote_count)
        if sort == "enfocament":
            rank = cfg.rank(r.analysis.focus.primary) if r.analysis.focus.primary != INDETERMINAT else len(cfg.priority) + 1
            return (-rank, r.analysis.framing.score if r.analysis.framing else -1.0)
        return (r.analysis.framing.score if r.analysis.framing else -1.0, len(r.analysis.voices))

    # `data` és l'ordre per defecte (neutre: no col·loca cap mitjà com a «pitjor»). `desc` = el que més destaca primer (més càrrega, més veus, enfocament més a dalt de la prioritat); desempat estable per data
    rows.sort(key=lambda r: (r.published_at, r.article_id))  # desempat estable: data i id
    rows.sort(key=key, reverse=(order == "desc"))
    voices_out = sorted(
        (VoiceCoverage(name=n, outlets=sorted(os), count=voice_count[n]) for n, os in voice_outlets.items()),
        key=lambda v: (-len(v.outlets), -v.count, v.name),
    )
    return ExplainOut(
        topic_id=cid, label=snap.summary(cid).label, sort=sort, order=order, focus_labels=cfg.labels(),
        focus_distribution=dict(distribution), voices=voices_out, rows=rows,
    )
