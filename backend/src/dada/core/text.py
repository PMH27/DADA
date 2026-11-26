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

# Equivalències català -> forma comuna (castellà), perquè un mateix fet en dues llengües es pugui agrupar.
# Les claus i valors van sense accents. Només paraules de temàtica d'actualitat freqüent.
CROSSLANG: dict[str, str] = {
    "govern": "gobierno", "lloguer": "alquiler", "lloguers": "alquiler", "alquileres": "alquiler",
    "habitatge": "vivienda", "habitatges": "vivienda", "pisos": "vivienda", "atur": "paro",
    "ocupacio": "empleo", "treball": "trabajo", "treballadors": "trabajadores",
    "financament": "financiacion", "financacio": "financiacion", "sanitat": "sanidad",
    "vaga": "huelga", "vagues": "huelga", "huelgas": "huelga", "metges": "medicos",
    "medics": "medicos", "metge": "medico", "seguretat": "seguridad", "robatoris": "robos",
    "robatori": "robo", "delictes": "delitos", "delicte": "delito", "veins": "vecinos",
    "barris": "barrios", "barri": "barrio", "preus": "precios", "preu": "precio",
    "pla": "plan", "obres": "obras", "obra": "obra", "inversions": "inversiones",
    "inversio": "inversion", "calendari": "calendario", "trens": "trenes", "tren": "tren",
    "energia": "energia", "renovables": "renovables", "cimera": "cumbre", "acord": "acuerdo",
    "pacte": "pacto", "negociacio": "negociacion", "comunitats": "comunidades",
    "comunitat": "comunidad", "autonomic": "autonomico", "autonomica": "autonomico",
    "reforma": "reforma", "llei": "ley", "lleis": "leyes", "parlament": "parlamento",
    "congres": "congreso", "alcaldes": "alcaldes", "ajuntament": "ayuntamiento",
    "impostos": "impuestos", "fiscalitat": "fiscalidad", "fiscal": "fiscal",
    "sindicats": "sindicatos", "sindicat": "sindicato", "usuaris": "usuarios",
    "families": "familias", "joves": "jovenes", "mercat": "mercado",
    "oferta": "oferta", "demanda": "demanda", "dades": "datos", "xifres": "cifras",
    "informe": "informe", "estudi": "estudio", "llista": "lista", "espera": "espera",
    "baixa": "baja", "baixen": "bajan", "puja": "sube", "pujar": "subir", "pujen": "suben",
    "cau": "cae", "creix": "crece", "descens": "descenso", "augment": "aumento",
    "milions": "millones", "milio": "millon", "anys": "anos", "any": "ano",
    "trimestre": "trimestre", "tercer": "tercer", "temporalitat": "temporalidad",
    "precarietat": "precariedad", "contractes": "contratos", "contracte": "contrato",
    "primaria": "primaria", "atencio": "atencion", "salut": "salud", "centres": "centros",
    "recursos": "recursos", "privatitzacio": "privatizacion", "retallades": "recortes",
    "dependencia": "dependencia", "dependencies": "dependencia", "exterior": "exterior",
    "objectius": "objetivos", "factura": "factura", "llum": "luz", "electriques": "electricas",
    "ecologistes": "ecologistas", "europea": "europea", "europeu": "europeo",
    "estat": "estado", "policia": "policia", "patrulles": "patrullas",
    "comercos": "comercios", "comerciants": "comerciantes", "reincident": "reincidente",
    "migratori": "migratorio", "immigracio": "inmigracion",
}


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


def content_tokens(text: str, *, crosslang: bool = True, stemmed: bool = True) -> list[str]:
    """Paraules de contingut (sense stopwords ni números), unificades entre català i castellà."""
    out = []
    for w in words(text):
        if w in STOPWORDS or len(w) < 3 or w.isdigit():
            continue
        if crosslang:
            w = CROSSLANG.get(w, w)
        out.append(stem(w) if stemmed else w)
    return out


def split_sentences(text: str) -> list[str]:
    parts = _SENT_SPLIT_RE.split(text.strip())
    return [p.strip() for p in parts if p and p.strip()]
