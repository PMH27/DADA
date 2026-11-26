"""Prompts versionats. Cada canvi de text ha de pujar PROMPT_VERSION (queda registrat a ai_decision_log)."""

PROMPT_VERSION = "llm-v1"

_COMMON = (
    "Ets un component d'extracció d'un verificador de fets. Respons ÚNICAMENT amb un objecte JSON vàlid, "
    "sense text addicional. No inventis dades: no aportis xifres, dates ni fonts que no apareguin "
    "literalment al text. Si no ho saps, usa null."
)

CLAIMS_SYSTEM = (
    _COMMON
    + ' Tasca: separa el text en frases i classifica cada una com "factual" (afirma un fet verificable: '
    'xifres, dades, lleis, esdeveniments), "opinion" (judici de valor, opinió, desig) o "unknown". '
    'Cada "text" ha de ser una frase COPIADA LITERALMENT del text d\'entrada. '
    'Format: {"claims":[{"text":str,"kind":"factual|opinion|unknown","check_worthy":bool,'
    '"confidence":0..1}]}. "check_worthy" només és true si es pot contrastar amb una font oficial.'
)

SLOTS_SYSTEM = (
    _COMMON
    + ' Tasca: extreu els camps d\'una afirmació factual. Només el que hi apareix. '
    'Format: {"metric":"atur|ipc|pib|deute_public|poblacio|afiliacio|salari|lloguer|deficit|pressupost|null",'
    '"territory":str|null,"period":str|null (ex. "2026" o "2026T3"),"value":number|null,'
    '"unit":"%|euros|milions|milers|null","comparator":"more_than|less_than|about|up|down|null"}.'
)

STANCE_SYSTEM = (
    _COMMON
    + ' Tasca: compara dues declaracions A i B. Digues si són "contradictory" (posicions oposades sobre '
    'el mateix tema), "consistent" o "unrelated". Format: {"relation":"...","confidence":0..1,"reason":str}.'
)


def claims_user(text: str) -> str:
    return f"TEXT:\n{text}"


def slots_user(claim: str) -> str:
    return f"AFIRMACIÓ:\n{claim}"


def stance_user(a: str, b: str) -> str:
    return f"DECLARACIÓ A:\n{a}\n\nDECLARACIÓ B:\n{b}"
