"""Utilitats de text compartides (català/castellà): normalització, tokenització i frases."""

import re
import unicodedata

_WORD_RE = re.compile(r"[a-z0-9]+")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+(?=[\"«“¿¡A-ZÀ-ÚÑ0-9])")

# Stopwords ca + es (ja sense accents)
STOPWORDS: frozenset[str] = frozenset(
    """
    a al als amb ans aquest aquesta aquests aquestes aquell aquella aixo ara com cada d de del dels dins
    durant e el els em en es ens entre era eren ha han has he hem heu hi i la les li lo ho m mes molt
    mentre ni no nos o on per perque pero pel pels quan que qui s sa se sense ser sera si sobre son
    sota també tambe te tot tots tota totes un una uns unes us va van vam veu y
    ante bajo cabe con contra desde donde el ella ellos en entre esa ese eso esta este esto fue fueron
    ha han hasta hay la las le les lo los mas muy nos para pero por porque que se segun ser si sin
    sobre su sus tambien tras un una uno unos unas ya al del tiene tienen sera era es son esta estan
    sido tras tras segun cuando donde como mientras tras entre hacia otro otra otros otras mismo misma
    """.split()
)

def normalize(text: str) -> str:
    """Minúscules, sense accents, apòstrofs/guionets com a espais."""
    text = text.lower().replace("l·l", "ll").replace("·", "")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[’'`´\-–—]", " ", text)


def words(text: str) -> list[str]:
    return _WORD_RE.findall(normalize(text))


def stem(word: str, n: int = 6) -> str:
    return word[:n]


def content_tokens(text: str, *, crosslang: bool = True, stemmed: bool = True, topics: bool = False) -> list[str]:
    """Paraules de contingut (sense stopwords ni números), unificades entre català i castellà.

    `crosslang` aplica sinònims i lematització bàsica de `config/synonyms.yaml` (atur/desocupació/paro -> «paro»).
    `topics` afegeix, després de les paraules, una etiqueta `#tema` (única) per cada tema d'afinitat present (clustering).
    """
    from dada.core.synonyms import synonyms  # import tardà: synonyms depèn de normalize()

    syn = synonyms() if crosslang else None
    out: list[str] = []
    tags: dict[str, None] = {}  # úniques i en ordre
    for w in words(text):
        if w in STOPWORDS or len(w) < 3 or w.isdigit():
            continue
        if syn:
            w = syn.canonical(w)
            if topics:
                tags.update(dict.fromkeys(f"#{t}" for t in syn.topics_of(w)))
        out.append(stem(w) if stemmed else w)
    return out + list(tags)


def split_sentences(text: str) -> list[str]:
    parts = _SENT_SPLIT_RE.split(text.strip())
    return [p.strip() for p in parts if p and p.strip()]
