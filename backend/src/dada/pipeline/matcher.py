"""Matcher: relaciona els camps d'una afirmació amb un indicador oficial del catàleg."""

from dataclasses import dataclass, field

from dada.ai.schemas import Slots
from dada.connectors.official.base import IndicatorDef


@dataclass
class Match:
    indicator: IndicatorDef | None
    reason: str
    assumed_territory: bool = False  # el territori no s'ha indicat i hi havia diverses sèries possibles
    candidates: list[str] = field(default_factory=list)


def match_indicator(slots: Slots, catalog: list[IndicatorDef]) -> Match:
    if not slots.metric:
        return Match(None, "No s'ha pogut identificar quin indicador oficial caldria consultar.")
    cands = [i for i in catalog if i.metric == slots.metric]
    if not cands:
        return Match(None, f"El catàleg d'indicadors no inclou cap sèrie oficial per a «{slots.metric}».")
    names = [f"{i.territory}" for i in cands]
    if slots.territory:
        exact = [i for i in cands if i.territory == slots.territory]
        if exact:
            return Match(exact[0], f"Indicador: {exact[0].name}.", candidates=[i.id for i in cands])
        return Match(
            None,
            f"No hi ha cap sèrie oficial de «{slots.metric}» per a {slots.territory} al catàleg (disponible per a: {', '.join(names)}).",
            candidates=[i.id for i in cands],
        )
    chosen = cands[0]  # l'ordre del catàleg indica el territori per defecte
    ambiguous = len({i.territory for i in cands}) > 1
    note = f" (el territori no s'indica; s'ha pres {chosen.territory} entre {', '.join(names)})" if ambiguous else ""
    return Match(chosen, f"Indicador: {chosen.name}{note}.", assumed_territory=ambiguous, candidates=[i.id for i in cands])
