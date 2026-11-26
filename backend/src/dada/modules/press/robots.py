"""Intèrpret mínim de robots.txt (RFC 9309): grups d'User-agent, Allow/Disallow amb comodins `*` i `$`, Crawl-delay.

`urllib.robotparser` no entén `Disallow: /*_*.html`, que és la regla de Público: per això n'hi ha un de propi.
Política conservadora: només 404/410 compten com «sense robots.txt»; qualsevol altre error (403, 406, 5xx...)
es tracta com a «tot prohibit». Mai no es reintenta amb un altre User-Agent.
El comparador de patrons no usa expressions regulars (cost lineal: un robots.txt hostil no pot causar ReDoS).
"""

import math
from dataclasses import dataclass, field

MAX_CRAWL_DELAY_S = 60.0  # un Crawl-delay més gran (o nan/inf) s'ignora: el mínim de la configuració continua manant
MAX_PATTERN_CHARS = 500


class _Glob:
    """Patró de robots.txt: `*` = qualsevol seqüència; `$` final ancora el final; sense `$`, és un prefix."""

    __slots__ = ("anchored", "parts")

    def __init__(self, path: str) -> None:
        self.anchored = path.endswith("$")
        self.parts = (path[:-1] if self.anchored else path).split("*")

    def match(self, text: str) -> bool:
        first, rest = self.parts[0], self.parts[1:]
        if not text.startswith(first):
            return False
        if not rest:  # sense comodins
            return text == first if self.anchored else True
        pos = len(first)
        for part in rest[:-1]:
            i = text.find(part, pos)
            if i < 0:
                return False
            pos = i + len(part)
        last = rest[-1]
        if self.anchored:
            return not last or (text.endswith(last) and len(text) - len(last) >= pos)
        return not last or text.find(last, pos) >= 0


@dataclass(frozen=True)
class RobotsRules:
    rules: tuple[tuple[bool, _Glob, int], ...] = field(default_factory=tuple)  # (permet, patró, longitud)
    crawl_delay: float | None = None
    deny_all: bool = False

    def allowed(self, path_and_query: str) -> bool:
        if self.deny_all:
            return False
        best_len, allowed = -1, True
        for permet, pattern, length in self.rules:
            if pattern.match(path_and_query) and (length > best_len or (length == best_len and permet)):
                best_len, allowed = length, permet
        return allowed


def deny_all() -> RobotsRules:
    return RobotsRules(deny_all=True)


def from_status(status: int, text: str, agent: str) -> RobotsRules:
    """404/410 -> permès; 200 -> es llegeix; qualsevol altra cosa -> prohibit (conservador)."""
    if status in (404, 410):
        return RobotsRules()
    if status == 200:
        return parse_robots(text, agent)
    return deny_all()


def _parse_delay(value: str) -> float | None:
    try:
        d = float(value)
    except ValueError:
        return None
    return d if math.isfinite(d) and 0 <= d <= MAX_CRAWL_DELAY_S else None


def parse_robots(text: str, agent: str = "dada") -> RobotsRules:
    """Retorna les regles del grup que casa amb el token `agent` (igualtat, sense majúscules); si no n'hi ha, el de `*`."""
    agent = agent.lower()
    groups: list[tuple[list[str], list[tuple[str, str]]]] = []
    agents: list[str] = []
    entries: list[tuple[str, str]] = []
    reading_agents = True
    for raw in text.lstrip("﻿").splitlines():  # BOM: sense això es perdria el primer User-agent (i es fallaria obert)
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (p.strip() for p in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if not reading_agents:
                groups.append((agents, entries))
                agents, entries = [], []
            agents.append(value.lower())
            reading_agents = True
        elif key in {"allow", "disallow", "crawl-delay"}:
            reading_agents = False
            entries.append((key, value))
    if agents or entries:
        groups.append((agents, entries))

    specific = [e for ags, e in groups if agent in ags]
    chosen = [x for e in specific for x in e] if specific else [x for ags, e in groups if "*" in ags for x in e]

    rules: list[tuple[bool, _Glob, int]] = []
    delay: float | None = None
    for key, value in chosen:
        if key == "crawl-delay":
            delay = _parse_delay(value)
        elif value and len(value) <= MAX_PATTERN_CHARS:  # «Disallow:» buit = permet-ho tot
            rules.append((key == "allow", _Glob(value), len(value)))
    return RobotsRules(rules=tuple(rules), crawl_delay=delay)
