"""RulesProvider: proveïdor per defecte, sense dependències ni xarxa. Regles + lèxics ca/es.

És determinista: el mateix text dona sempre la mateixa sortida (reproducible i auditable).
"""

import re

from dada.ai.base import AIProvider
from dada.ai.rules import lexicons as lx
from dada.ai.schemas import ClaimClassification, FramingResult, Slots, StanceResult
from dada.core.analysis_config import FramingConfig, framing_config
from dada.core.synonyms import Synonyms, synonyms
from dada.core.text import STOPWORDS, content_tokens, normalize, split_sentences, words

# ---------- Patrons ----------
_NAME = r"[A-ZÀ-Ú][\wÀ-ú.'’-]*(?:\s+(?:(?:de|del|de la|d'|i|y|da)\s+)?[A-ZÀ-Ú][\wÀ-ú.'’-]*){0,3}"
_VERB_STEMS = (
    r"(?:afirm|assegur|asegur|diu\b|dice\b|diuen|dicen|denunci|advert|advier|reclam|exigeix|exige|"
    r"exigen|defens|defiend|critic|acus|recon|explic|sost|anunci|avis|alert|dem[ae]n|pid[e]n?\b|"
    r"assenyal|senal|insist|rebutj|rechaz|celebr|lament|propos|propon|matiz|xifr|cifr|afegeix|"
    r"anade|apunt|conside|valor|alerten|avisen)"
)
_ATTRIB_NAME_RE = re.compile(rf"\b({_NAME})\s+(?:\w+\s+){{0,1}}?{_VERB_STEMS}\w*")
_SEGONS_RE = re.compile(
    rf"\b(?:[Ss]egons|[Ss]eg[uú]n)\s+(?:fonts?\s+d(?:el|e la|e|')\s*)?(?:l'|el |la |els |les |los |las )?(?:[a-zà-ú]+ )?({_NAME})"
)
_GROUPS = (
    "sindicats|sindicatos|experts|expertos|economistes|economistas|veins|vecinos|alcaldes|jutges|jueces|"
    "analistes|analistas|entitats|organitzacions|organizaciones|associacions|asociaciones|metges|medicos|"
    "médicos|patronal|empresaris|empresarios|oposicio|oposición|oposició|usuaris|usuarios|comerciants|"
    "comerciantes|ecologistes|ecologistas|inquilins|inquilinos|professionals|profesionales|"
    "magistrats|magistrados|col·lectius|colectivos"
)
_GROUP_RE = re.compile(
    rf"\b((?:els|les|los|las|el|la)\s+)?({_GROUPS})\b(?:\s+\w+){{0,2}}?\s+{_VERB_STEMS}\w*", re.IGNORECASE
)
_QUOTE_RE = re.compile(r"«([^»]{3,})»|“([^”]{3,})”|\"([^\"]{3,})\"")
_ARTICLE_RE = re.compile(r"^(?:El|La|Els|Les|Los|Las|L')\s*", re.IGNORECASE)
_NUM_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?:\s?(%|per cent|por ciento|€|euros?|milions?|millones|milers|miles))?", re.I)
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_MONTH_YEAR_RE = re.compile(r"\b([A-Za-zÀ-ú]+)\s+(?:de\s+|del\s+|d['’]\s*)?(19\d{2}|20\d{2})\b")
# Una data precedida d'aquestes expressions és de referència («la més alta des de febrer de 2023»), no el període de l'afirmació
_REFERENCE_BEFORE = re.compile(
    r"(?:\bdes\s+de(?:l)?|\bdesde(?:\s+el)?|\ba\s+partir\s+de(?:l)?|\babans\s+de(?:l)?|\bantes\s+de(?:l)?|\bfins\s+a(?:l)?"
    r"|\bhasta(?:\s+el)?|\brespecte\s+a(?:l)?|\brespecto\s+a(?:l)?|\bcomparat\s+amb(?:\s+el)?|\bcomparado\s+con(?:\s+el)?"
    r"|\ben\s+comparaci[oó]n?\s+(?:amb|con)(?:\s+el)?|\bque\s+(?:en|el|al|a)|\bfrente\s+a(?:l)?|\bdavant\s+(?:de(?:l)?|el))"
    r"\s+(?:(?:el|la|l['’])\s*)?(?:[A-Za-zÀ-ú]+\s+(?:de\s+|del\s+|d['’]\s*)?)?$",
    re.IGNORECASE,
)


def _is_reference(text: str, start: int) -> bool:
    return bool(_REFERENCE_BEFORE.search(text[max(0, start - 48):start]))
_QUARTER_RE = re.compile(r"\b(primer|segon|tercer|quart|1r|2n|3r|4t|1er|2do|3er|4to|primero|segundo|cuarto)\s+trimestre\b|\bt([1-4])\b", re.I)
_QUARTER_MAP = {"primer": 1, "1r": 1, "1er": 1, "primero": 1, "segon": 2, "2n": 2, "2do": 2, "segundo": 2,
                "tercer": 3, "3r": 3, "3er": 3, "quart": 4, "4t": 4, "4to": 4, "cuarto": 4}
_NOT_ACTORS = {"segons", "segun", "varios", "varias", "algunos", "algunas", "muchos", "otros", "otras",
               "diversos", "diverses", "alguns", "algunes", "tots", "todos"}
_ACRONYM_OK = 5  # paraules en MAJÚSCULES de >= 5 lletres compten com a "cridaner"
_COMPARATORS = (
    ("more_than", r"\b(?:mes de|mas de|por encima de|per sobre de|supera|superior|supera el)\b"),
    ("less_than", r"\b(?:menys de|menos de|per sota de|por debajo de|inferior)\b"),
    ("about", r"\b(?:uns|unes|aproximadament|aproximadamente|casi|quasi|alrededor de|cerca de|prop de)\b"),
    ("down", r"\b(?:baix\w*|cau\b|caigut\w*|cae\b|caido|disminu\w*|descend\w*|descens|redu\w*|baj\w*)"),
    ("up", r"\b(?:puj\w*|augment\w*|creix\w*|crescut|crece\w*|crecido|sube\b|suben|subido|subir|subi[óo]\b|subieron|creci[óo]\b|crecieron|aument\w*)"),
)


# «creix UN 2,3 %», «puja UNA mitjana de…»: la xifra ÉS la variació (no diu que la taxa pugi o baixi respecte a l'anterior).
# «ha baixat AL 4,1 %» sí que parla de la tendència de la taxa i es continua comprovant.
_MAGNITUDE_RE = re.compile(
    r"\b(?:puj\w*|augment\w*|creix\w*|crescut|crece\w*|crecido|creci[oó]|sube\w*|subido|subi[oó]|aument\w*|baix\w*|cau|caigut|cae|caido|"
    r"disminu\w*|redu\w*|baj\w*)\s+(?:un|una)\s+(?:\w+\s+)?\d"
)


def _starts(word: str, stems: tuple[str, ...]) -> bool:
    return any(word.startswith(s) for s in stems)


def _parse_number(raw: str) -> float | None:
    s = raw.strip()
    try:
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", s):  # 1.100 o 1.100,5
            return float(s.replace(".", "").replace(",", "."))
        return float(s.replace(",", "."))
    except ValueError:
        return None


def _canon_unit(u: str | None) -> str | None:
    if not u:
        return None
    u = u.lower()
    if u in {"%", "per cent", "por ciento"}:
        return "%"
    if u in {"€", "euro", "euros"}:
        return "euros"
    if u.startswith(("milion", "millon")):
        return "milions"
    if u in {"milers", "miles"}:
        return "milers"
    return u


class RulesProvider(AIProvider):
    name = "rules"
    model = "dada-rules"
    prompt_version = "rules-v1"
    generative = False

    def __init__(self, framing_cfg: FramingConfig | None = None, syn: Synonyms | None = None):
        self._cfg = framing_cfg or framing_config()
        self._syn = syn or synonyms()
        # Marcadors factuals d'una sola paraula, per forma canònica (plurals i variants ca/es: «xifres» ~ «cifra»)
        self._factual_canon = {self._syn.canonical(k): k for k in lx.FACTUAL_KEYWORDS if " " not in k}

    # ------------------------------------------------------------------ afirmacions
    def classify_claims(self, text: str) -> list[ClaimClassification]:
        out: list[ClaimClassification] = []
        for sent in split_sentences(text):
            norm = normalize(sent)
            toks = words(sent)
            if len(toks) < 4:
                continue
            f, o = 0, 0
            reasons: list[str] = []
            has_number = bool(re.search(r"\d", sent))
            if has_number:
                f += 2
                reasons.append("conté xifres")
            if re.search(r"%|€|\beuros?\b|\bmilions\b|\bmillones\b", norm):
                f += 1
                reasons.append("unitat (%, €, milions)")
            if _YEAR_RE.search(sent):
                f += 1
                reasons.append("data/any")
            kw = self._factual_markers(norm, toks)
            if kw:
                f += min(2, len(kw))
                reasons.append(f"marcadors factuals: {', '.join(kw[:3])}")
            metric = self._metric(norm)
            if metric:
                f += 1
                reasons.append(f"indicador oficial: {metric}")
            op = [p for p in lx.OPINION_PHRASES if re.search(p, norm)]
            if op:
                o += min(4, 2 * len(op))
                reasons.append("marcadors d'opinió")
            ev = sum(1 for w in toks if _starts(w, lx.EVALUATIVE_STEMS))
            if ev:
                o += min(3, ev)
                reasons.append(f"{ev} paraula(es) valorativa(es)")
            if sent.rstrip().endswith("?"):
                o += 1
                reasons.append("pregunta")
            if f >= 2 and f > o:
                kind, conf = "factual", min(0.95, 0.55 + 0.1 * (f - o))
            elif o >= 1 and o >= f:
                kind, conf = "opinion", min(0.95, 0.55 + 0.1 * (o - f))
            else:
                kind, conf = "unknown", 0.3
            out.append(
                ClaimClassification(
                    text=sent, kind=kind, confidence=round(conf, 2), reasons=reasons,
                    check_worthy=kind == "factual" and (has_number or metric is not None),
                )
            )
        return out

    # ------------------------------------------------------------------ camps
    def _factual_markers(self, norm: str, toks: list[str]) -> list[str]:
        found = [k for k in lx.FACTUAL_KEYWORDS if re.search(rf"\b{re.escape(k)}\b", norm)]
        for w in toks:  # variants i plurals que el regex literal no veu
            kw = self._factual_canon.get(self._syn.canonical(w))
            if kw and kw not in found:
                found.append(kw)
        return found

    def _metric(self, norm: str) -> str | None:
        # La mètrica és la que apareix PRIMER al text («el deute públic ... del PIB» és deute, no PIB)
        best: tuple[int, str] | None = None
        for key, kws in lx.METRIC_KEYWORDS.items():
            for kw in kws:
                m = re.search(rf"\b{re.escape(kw)}\b", norm)
                if m and (best is None or m.start() < best[0]):
                    best = (m.start(), key)
        # Sinònims i plurals (desocupació/desempleo -> atur, sueldo -> salari): grups amb `metrica` a synonyms.yaml
        for m in re.finditer(r"[a-z0-9]+", norm):
            key = self._syn.metric_of(self._syn.canonical(m.group()))
            if key and (best is None or m.start() < best[0]):
                best = (m.start(), key)
        return best[1] if best else None

    def extract_slots(self, claim: str) -> Slots:
        norm = normalize(claim)
        slots = Slots(metric=self._metric(norm))
        for canon, names in lx.TERRITORIES.items():
            if any(re.search(rf"\b{re.escape(n)}\b", norm) for n in names):
                slots.territory = canon
                break
        # Període: només les dates que no són de referència («des de 2023», «respecte al 2024»…)
        years = [m.group(1) for m in _YEAR_RE.finditer(claim) if not _is_reference(claim, m.start())]
        year = years[0] if years else None
        q = next((m for m in _QUARTER_RE.finditer(claim) if not _is_reference(claim, m.start())), None)
        quarter = None
        if q:
            quarter = int(q.group(2)) if q.group(2) else _QUARTER_MAP.get(q.group(1).lower())
        month = next(
            ((int(m.group(2)), lx.MONTHS[normalize(m.group(1))]) for m in _MONTH_YEAR_RE.finditer(claim)
             if normalize(m.group(1)) in lx.MONTHS and not _is_reference(claim, m.start())),
            None,
        )
        if year and quarter:
            slots.period = f"{year}T{quarter}"
        elif month:
            slots.period = f"{month[0]}-{month[1]:02d}"
        elif year:
            slots.period = year
        elif quarter:
            slots.period = f"T{quarter}"
        for m in _NUM_RE.finditer(claim):
            raw, unit = m.group(1), m.group(2)
            if unit is None and _YEAR_RE.fullmatch(raw):
                continue  # és un any, no un valor
            val = _parse_number(raw)
            if val is not None:
                slots.value, slots.unit = val, _canon_unit(unit)
                break
        for name, pat in _COMPARATORS:
            if re.search(pat, norm):
                slots.comparator = name
                break
        if slots.comparator in ("up", "down") and _MAGNITUDE_RE.search(norm):
            slots.comparator = None  # la xifra és la mateixa variació: es compara el valor, no la tendència
        return slots

    # ------------------------------------------------------------------ framing
    def score_framing(self, title: str, summary: str = "") -> FramingResult:
        cfg = self._cfg
        norm = normalize(title)
        toks = words(title)
        content = [w for w in toks if w not in STOPWORDS and len(w) > 2 and not w.isdigit()]

        # clickbait
        cb_matches = [p for p in lx.CLICKBAIT_PHRASES if re.search(p, norm)]
        cb = 0.5 * len(cb_matches)
        labels = [re.sub(r"\\b|\(\?:|\)|\\", "", p)[:24] for p in cb_matches]
        if re.search(lx.CLICKBAIT_LIST_RE, norm):
            cb += 0.5
            labels.append("llista numerada")
        if "!" in title or "¡" in title:
            cb += 0.3
            labels.append("exclamació")
        if title.strip().endswith("?"):
            cb += 0.2
            labels.append("pregunta")
        caps = re.findall(rf"\b[A-ZÀ-Ú]{{{_ACRONYM_OK},}}\b", title)
        if caps:
            cb += min(0.5, 0.25 * len(caps))
            labels.append("MAJÚSCULES")
        if title.rstrip().endswith(("…", "...")):
            cb += 0.2
            labels.append("punts suspensius")
        clickbait = min(1.0, cb / cfg.clickbait_saturation)

        # emocional (té prioritat sobre valoratiu quan una paraula coincideix amb tots dos)
        emo_hits = [w for w in content if _starts(w, lx.EMOTIONAL_STEMS)]
        eval_hits = [w for w in content if w not in emo_hits and _starts(w, lx.EVALUATIVE_STEMS)]
        ratio = len(eval_hits) / len(content) if content else 0.0
        evaluative = min(1.0, ratio / cfg.evaluative_saturation_ratio)
        emotional = min(1.0, len(emo_hits) / cfg.emotional_saturation_hits)

        w = cfg.weights
        total_w = (w.clickbait + w.evaluative + w.emotional) or 1.0
        score = 100 * (w.clickbait * clickbait + w.evaluative * evaluative + w.emotional * emotional) / total_w
        actors, qcount = self._quoted_actors(f"{title}. {summary}" if summary else title)
        return FramingResult(
            score=round(score, 1), label=cfg.label_for(score),
            clickbait=round(clickbait, 3), evaluative=round(evaluative, 3), emotional=round(emotional, 3),
            evaluative_ratio=round(ratio, 3),
            matched_clickbait=labels, matched_evaluative=eval_hits, matched_emotional=emo_hits,
            quoted_actors=actors, quote_count=qcount,
        )

    @staticmethod
    def _quoted_actors(text: str) -> tuple[list[str], int]:
        actors: list[str] = []

        def add(a: str) -> None:
            a = _ARTICLE_RE.sub("", a).strip(" .,:;'’")
            if a and len(a) > 2 and a.lower() not in _NOT_ACTORS and a.lower() not in {x.lower() for x in actors}:
                actors.append(a)

        for m in _SEGONS_RE.finditer(text):
            add(m.group(1))
        for m in _ATTRIB_NAME_RE.finditer(text):
            add(m.group(1))
        for m in _GROUP_RE.finditer(text):
            add(m.group(2).lower())
        qcount = sum(1 for m in _QUOTE_RE.finditer(text) if len((m.group(1) or m.group(2) or m.group(3)).split()) >= 2)
        return actors, qcount

    # ------------------------------------------------------------------ stance (heurístic)
    @staticmethod
    def _polarity(text: str) -> int:
        toks = words(text)
        total = 0
        for i, w in enumerate(toks):
            sign = 1 if _starts(w, lx.POSITIVE_STEMS) else -1 if _starts(w, lx.NEGATIVE_STEMS) else 0
            if sign and any(t in lx.NEGATORS for t in toks[max(0, i - 3):i]):
                sign = -sign
            total += sign
        return (total > 0) - (total < 0)

    def stance(self, a: str, b: str) -> StanceResult:
        ta, tb = set(content_tokens(a)), set(content_tokens(b))
        union = ta | tb
        overlap = len(ta & tb) / len(union) if union else 0.0
        pa, pb = self._polarity(a), self._polarity(b)
        if overlap < 0.2 or not pa or not pb:
            return StanceResult(relation="unrelated", topic_overlap=round(overlap, 2),
                                polarity_a=pa, polarity_b=pb, confidence=0.2)
        relation = "contradictory" if pa != pb else "consistent"
        return StanceResult(
            relation=relation, topic_overlap=round(overlap, 2), polarity_a=pa, polarity_b=pb,
            confidence=round(min(0.7, 0.3 + overlap), 2), needs_review=True,
        )


