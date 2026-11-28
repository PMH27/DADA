"""Lèxics ca/es del RulesProvider. Tot en minúscules i SENSE accents (es compara amb `normalize`).

Les entrades de `*_STEMS` es comparen per prefix de paraula; les de `*_PHRASES` són regex sobre el text
normalitzat. Són llistes obertes i auditables: afegir-hi paraules no requereix tocar la lògica.
"""

# Adjectius/adverbis/noms valoratius: expressen judici, no un fet
EVALUATIVE_STEMS: tuple[str, ...] = (
    "escandal", "vergony", "vergonz", "caotic", "historic", "brutal", "terribl", "lamentabl",
    "grotesc", "ridicul", "demoledor", "polemic", "penos", "inadmissibl", "inaceptabl",
    "indignant", "indigne", "esperpent", "fracas", "espectacular", "increibl", "impressionant",
    "sorprenent", "sorprendent", "dramatic", "alarmant", "preocupant", "absurd", "injust",
    "arbitrari", "nefast", "pessim", "magnific", "excelent", "enesim", "bochorn", "cinic",
    "mentider", "desastros", "catastrofic", "insostenibl", "intolerabl", "criminal", "obscen",
    "vergonyos", "vergonzos", "maquillaj", "fiasco", "chapuza", "calamitos", "genial", "brillant",
    "aberrant", "demagog", "populis", "radical", "sectari", "tendencios", "ambigu",
    "contraproduent", "insuficient",
)

# Lèxic emocional / d'alarma
EMOTIONAL_STEMS: tuple[str, ...] = (
    "alarm", "caos", "crisi", "panic", "pavor", "desastr", "tragedi", "tragic", "amenaz", "amenac",
    "perill", "peligr", "colaps", "collaps", "emergenc", "escalad", "dispar", "explot", "esclat",
    "furi", "indignaci", "terror", "guerra", "atac", "ataqu", "mentir", "espoli", "angoix", "angust",
    "horror", "odi", "rabia", "rabi", "infern", "bomba", "devast", "cataclism", "ruina", "ruines",
    "agonia", "agonitz", "asfixi", "sagnant", "sangrant", "escanyar", "ofeg", "cruel", "salvatj",
    "invasio", "avalanch", "allau", "saturaci", "exhaust", "precari", "privatitz", "retall", "recort",
    "infrafinan", "agreuj", "agrav", "expuls", "inseguretat", "inseguridad", "empeny", "empuj",
    "desamparad", "abandon", "colapse", "colapso", "disparan", "disparen", "fracas", "estafa", "estafa",
)

# Patrons de clickbait / titular cridaner (sobre text normalitzat)
CLICKBAIT_PHRASES: tuple[str, ...] = (
    r"\bno (?:ho )?creur", r"\bno creeras\b", r"\bno vas a creer\b", r"\bincreibl", r"\bimpactant",
    r"\blo que nadie\b", r"\bel que ningu\b", r"\bte vas a\b", r"\bet sorprendra\b", r"\bsorprenent",
    r"\basi es\b", r"\bas[i] ha\b", r"\bel motivo\b", r"\bel motiu\b", r"\bel truco\b", r"\bel truc\b",
    r"\bsecreto\b", r"\bsecret\b", r"\bultima hora\b", r"\burgent", r"\bviral\b", r"\bdescobreix",
    r"\bdescubre\b", r"\bmira (?:que|lo|com|como)\b", r"\bse filtra\b", r"\bbomba\b",
    r"\b(?:esto|aixo) (?:es|ha|va)\b", r"\bnadie (?:lo )?esperaba\b", r"\bla (?:foto|imatge|imagen)\b",
    r"\bsin (?:palabras|filtros)\b", r"\bsense paraules\b", r"\bpara (?:llorar|flipar)\b",
)
CLICKBAIT_LIST_RE = r"^\s*\d+\s+(?:claus|claves|coses|cosas|motius|motivos|trucs|trucos|raons|razones)\b"

# Verbs/estructures d'atribució (per detectar "a qui es dona veu")
ATTRIBUTION_VERBS: tuple[str, ...] = (
    "afirma", "assegura", "asegura", "diu", "dice", "denuncia", "adverteix", "advierte", "reclama",
    "exigeix", "exige", "defensa", "defiende", "critica", "acusa", "reconeix", "reconoce", "explica",
    "sosté", "sostiene", "anuncia", "avisa", "alerta", "demana", "pide", "assenyala", "senala",
    "insisteix", "insiste", "rebutja", "rechaza", "celebra", "lamenta", "proposa", "propone",
)

# ---- Afirmacions factuals vs opinions ----
OPINION_PHRASES: tuple[str, ...] = (
    r"\bcrec que\b", r"\bcreo que\b", r"\bpenso que\b", r"\bem sembla\b", r"\bme parece\b", r"\bopino\b",
    r"\bsegons el meu\b", r"\ba mi parecer\b", r"\bhauria de\b", r"\bdeberia\b", r"\bcal que\b",
    r"\bhay que\b", r"\bes una (?:verguenca|vergonya|barbaridad|aberracio|aberracion|llastima|pena)\b",
    r"\bmillor\b", r"\bpitjor\b", r"\bmejor\b", r"\bpeor\b", r"\bsense dubte\b", r"\bsin duda\b",
    r"\bevidentment\b", r"\bobviament\b", r"\bevidentemente\b", r"\bobviamente\b",
)
FACTUAL_KEYWORDS: tuple[str, ...] = (
    "segons", "segun", "llei", "ley", "decret", "decreto", "boe", "dogc", "pressupost", "presupuest",
    "milions", "millones", "milers", "miles", "percentatge", "porcentaje", "xifra", "cifra", "dades",
    "datos", "ine", "idescat", "eurostat", "banc d espanya", "banco de espana", "sentencia", "sentencia",
    "aprovat", "aprobado", "aprovada", "aprobada", "votat", "votado", "ha pujat", "ha baixat",
    "ha subido", "ha bajado", "ha crescut", "ha crecido", "ha caigut", "ha caido",
)

# Mètriques oficials (clau canònica -> paraules, sense accents)
METRIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    # Primer les expressions de diverses paraules: si comencen al mateix lloc que una de genèrica («població estrangera» vs
    # «població», «renda de les llars» vs «renda»), guanya la que és abans en aquest diccionari.
    "immigracio": ("poblacio estrangera", "poblacion extranjera", "poblacio immigrant", "poblacion inmigrante",
                   "immigracio", "inmigracion", "immigrants", "inmigrantes", "estrangers", "extranjeros"),
    "nascuts_estranger": ("nascuts a l estranger", "nascudes a l estranger", "nascuts fora d espanya", "nacidos en el extranjero",
                          "nacidas en el extranjero", "nacidos fuera de espana"),
    # Renda REAL (descomptada la inflació) i poder adquisitiu: no hi ha sèrie oficial directa → «No verificable», no la renda nominal
    "renda_real": ("renda real", "renta real", "poder adquisitiu", "poder adquisitivo", "salari real", "salario real"),
    "renda_llar": ("renda per llar", "renta por hogar", "renda mitjana per llar", "renta media por hogar", "renda de les llars",
                   "renta de los hogares", "renda mitjana de les llars", "renta media de los hogares", "ingressos de les llars",
                   "ingresos de los hogares"),
    "ocupacio": ("ocupats", "ocupados", "poblacio ocupada", "poblacion ocupada", "persones ocupades", "personas ocupadas"),
    "atur": ("atur", "paro", "desocupacio", "desempleo", "aturats", "parados", "desocupats"),
    "ipc": ("ipc", "inflacio", "inflacion", "preus de consum", "precios de consumo"),
    "pib": ("pib", "producte interior brut", "producto interior bruto", "creixement economic", "crecimiento economico",
            "creixement de l economia", "crecimiento de la economia", "economia creix", "economia crece", "economia ha crescut",
            "economia ha crecido", "economia espanyola creix", "economia espanola crece"),
    "deute_public": ("deute public", "deuda publica", "deute", "deuda"),
    "poblacio": ("poblacio", "poblacion", "habitants", "habitantes", "empadronats"),
    "afiliacio": ("afiliats", "afiliados", "seguretat social", "seguridad social", "cotitzants"),
    "salari": ("salari", "salario", "sou minim", "smi", "salario minimo"),
    "lloguer": ("lloguer", "alquiler"),
    "deficit": ("deficit",),
    "pressupost": ("pressupost", "presupuesto"),
    # Mètriques que els polítics citen sovint. Si no tenen sèrie al catàleg, el veredicte és «No verificable»; sense aquestes
    # claus, una altra mètrica de la frase (p. ex. «inflació» a «la renda ha pujat per sobre de la inflació») ocupava el seu lloc.
    "renda": ("renda", "renta"),
    "habitatge": ("preu de l habitatge", "preus de l habitatge", "precio de la vivienda", "precios de la vivienda", "habitatge", "vivienda"),
    "pensions": ("pensio", "pension", "pensions", "pensiones"),
}

# Mesos (normalitzats: sense accents) per als períodes mensuals («octubre de 2026» → 2026-10)
MONTHS: dict[str, int] = {
    "gener": 1, "enero": 1, "febrer": 2, "febrero": 2, "marc": 3, "marzo": 3, "abril": 4, "maig": 5, "mayo": 5,
    "juny": 6, "junio": 6, "juliol": 7, "julio": 7, "agost": 8, "agosto": 8, "setembre": 9, "septiembre": 9,
    "octubre": 10, "novembre": 11, "noviembre": 11, "desembre": 12, "diciembre": 12,
}

TERRITORIES: dict[str, tuple[str, ...]] = {
    "Catalunya": ("catalunya", "cataluna", "catalans", "catalanes"),
    "Espanya": ("espanya", "espana", "espanyol", "espanol", "estat espanyol"),
    "UE-27": ("unio europea", "union europea", "ue", "eurozona", "zona euro", "europa"),
    "Barcelona": ("barcelona",),
    "Madrid": ("madrid",),
    "València": ("valencia", "pais valencia", "comunitat valenciana"),
}

# ---- Polaritat (per a stance) ----
POSITIVE_STEMS: tuple[str, ...] = (
    "solucio", "solucion", "necessari", "necesari", "just", "benefici", "millor", "mejor", "exit",
    "suficient", "correct", "adequat", "adecuad", "garant", "avanc", "progres", "positiu", "positiv",
    "reduir", "reducir", "baixa", "baja", "millora", "mejora", "gracies", "gracias", "favor",
)
NEGATIVE_STEMS: tuple[str, ...] = (
    "problema", "contraproduent", "contraproducent", "injust", "insuficient", "retall", "recort",
    "fracas", "pitjor", "peor", "perjudic", "dolent", "malo", "negatiu", "negativ", "crisi", "crisis",
    "empitjor", "empeor", "grav", "greu", "contra", "rebutj", "rechaz", "urgenc", "urgent",
)
NEGATORS: frozenset[str] = frozenset({"no", "ni", "cap", "ningun", "ninguna", "tampoc", "jamas", "mai", "sin", "sense"})
