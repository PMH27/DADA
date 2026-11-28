"""Motor DETERMINISTA de veredictes. Cap LLM hi intervé: només regles amb toleràncies de `config/verdict_rules.yaml`.

Entrada: l'afirmació estructurada (camps) + la dada oficial obtinguda d'un connector.
Sortida: etiqueta, justificació en català, confiança, comprovacions fetes i si cal revisió humana.
"""

import re
from datetime import date

from pydantic import BaseModel

from dada.ai.schemas import Slots
from dada.connectors.official.base import IndicatorDef, NormRecord, NormResult, SeriesResult
from dada.core.analysis_config import VerdictRules
from dada.core.text import content_tokens
from dada.domain.enums import VerdictLabel
from dada.pipeline.slot_extractor import NormRef

_MONTHS_CA = ["gener", "febrer", "març", "abril", "maig", "juny", "juliol", "agost", "setembre", "octubre", "novembre", "desembre"]


class Check(BaseModel):
    name: str
    passed: bool | None  # None = no aplicable
    detail: str


class VerdictResult(BaseModel):
    label: VerdictLabel
    rationale: str
    confidence: float
    needs_review: bool
    claimed_value: float | None = None
    official_value: float | None = None
    official_period: str | None = None
    unit: str | None = None
    difference: float | None = None
    difference_kind: str | None = None  # "pp" | "%"
    rule: str = ""
    checks: list[Check] = []


# ---------------------------------------------------------------------------- formats


def fmt(value: float, unit: str | None = None) -> str:
    """Format català: coma decimal i punt de milers (10,9 % · 49.805.419 persones)."""
    if abs(value) >= 1000 or float(value).is_integer():
        txt = f"{value:,.0f}".replace(",", ".")
    else:
        txt = f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{txt} {unit}" if unit else txt


def fmt_date(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
        return f"{d.day} de {_MONTHS_CA[d.month - 1]} de {d.year}"
    except ValueError:
        return iso


def _period_shape(p: str) -> str:
    if re.fullmatch(r"\d{4}", p):
        return "annual"
    if re.fullmatch(r"\d{4}T[1-4]", p):
        return "quarterly"
    if re.fullmatch(r"\d{4}-\d{2}", p):
        return "monthly"
    return "other"


_SHAPE_CA = {"annual": "anual", "quarterly": "trimestral", "monthly": "mensual"}


def _finish(
    label: VerdictLabel, rationale: str, rules: VerdictRules, *, engine: str = "rules", incomplete: bool = False, **kw
) -> VerdictResult:
    conf = rules.confidence.get(label.value, 0.5)
    if engine == "llm":
        conf -= rules.penalty_llm_engine
    if incomplete:
        conf -= rules.penalty_incomplete_slots
    conf = round(min(0.99, max(0.05, conf)), 2)
    return VerdictResult(label=label, rationale=rationale, confidence=conf, needs_review=conf < rules.review_below, **kw)


# ---------------------------------------------------------------------------- sèries numèriques


def checks_value_ok(checks: list[Check]) -> bool:
    """True si la comprovació «valor» ha passat (o no n'hi ha)."""
    return all(c.passed for c in checks if c.name == "valor")


EURO_UNITS = {"€", "euros"}


def _to_indicator_units(value: float, claim_unit: str | None, ind: IndicatorDef) -> tuple[float | None, str | None]:
    """Converteix la xifra de l'afirmació a les unitats de la sèrie; (None, motiu) si no són compatibles."""
    if ind.kind == "rate":
        if claim_unit in (None, "%"):
            return value, None
        return None, f"l'afirmació usa «{claim_unit}» però l'indicador és una taxa en {ind.unit}"
    # level (persones o euros). Una xifra en euros només es compara amb una sèrie en euros (i a l'inrevés no cal: la
    # unitat de la sèrie ja diu què mesura); abans, qualsevol xifra en euros es rebutjava encara que la sèrie fos en euros.
    if claim_unit == "euros":
        if ind.unit in EURO_UNITS:
            return value, None
        return None, f"l'afirmació usa «euros» però l'indicador és en {ind.unit}"
    factors = {None: 1.0, "milions": 1e6, "milers": 1e3}
    if claim_unit in factors:
        return value * factors[claim_unit], None
    return None, f"l'afirmació usa «{claim_unit}» però l'indicador és en {ind.unit}"


def judge_series(
    slots: Slots,
    series: SeriesResult,
    ind: IndicatorDef,
    rules: VerdictRules,
    *,
    assumed_territory: bool = False,
) -> VerdictResult:
    checks: list[Check] = []
    pts = series.points
    engine = slots.engine
    rule = f"{ind.kind}: " + (
        f"exacte ±{fmt(rules.rate.exact_abs)} pp · imprecís ±{fmt(rules.rate.imprecise_abs)} pp"
        if ind.kind == "rate"
        else f"exacte ±{rules.level.exact_rel:.0%} · imprecís ±{rules.level.imprecise_rel:.0%}"
    )
    src = f"{series.source.upper()}"
    unit = ind.unit

    if slots.value is None and slots.comparator not in ("up", "down"):
        return _finish(VerdictLabel.NO_VERIFICABLE,
                       "L'afirmació no conté cap xifra ni una tendència concreta que es pugui contrastar.", rules,
                       engine=engine, incomplete=True, unit=unit, rule=rule)

    # --- període
    period_assumed = False
    if slots.period:
        shape = _period_shape(slots.period)
        if shape != ind.frequency:
            checks.append(Check(name="període", passed=None, detail=f"{slots.period} és {_SHAPE_CA.get(shape, '?')} i la sèrie és {_SHAPE_CA[ind.frequency]}"))
            return _finish(
                VerdictLabel.FALTA_CONTEXT,
                f"L'afirmació parla del període {slots.period} ({_SHAPE_CA.get(shape, 'desconegut')}), però la sèrie oficial és "
                f"{_SHAPE_CA[ind.frequency]}: cal precisar el període per poder-la comparar.",
                rules, engine=engine, incomplete=True, unit=unit, rule=rule, checks=checks,
            )
        idx = next((i for i, p in enumerate(pts) if p.period == slots.period), None)
        if idx is None:
            checks.append(Check(name="període", passed=False, detail=f"{slots.period} no és a la sèrie ({pts[0].period}…{pts[-1].period})"))
            return _finish(
                VerdictLabel.NO_VERIFICABLE,
                f"La font oficial no té dada per a {slots.period} (rang consultat: {pts[0].period} – {pts[-1].period}).",
                rules, engine=engine, incomplete=True, unit=unit, rule=rule, checks=checks,
            )
    else:
        idx, period_assumed = len(pts) - 1, True
    target = pts[idx]
    prev = pts[idx - 1] if idx > 0 else None
    checks.append(Check(name="període", passed=True,
                        detail=f"{target.period}" + (" (últim disponible; l'afirmació no el precisa)" if period_assumed else "")))
    official = target.value

    # --- valor
    label = VerdictLabel.VERDADER
    detail = ""
    claimed: float | None = None
    diff_kind = "pp" if ind.kind == "rate" else "%"
    diff_val: float | None = None
    if slots.value is not None:
        claimed, why = _to_indicator_units(slots.value, slots.unit, ind)
        if claimed is None:
            checks.append(Check(name="unitat", passed=False, detail=why or ""))
            return _finish(VerdictLabel.NO_VERIFICABLE, f"No es pot comparar: {why}.", rules, engine=engine,
                           incomplete=True, unit=unit, rule=rule, checks=checks)
        checks.append(Check(name="unitat", passed=True, detail=f"compatible amb {unit}"))
        if ind.kind == "rate":
            tol_exact, tol_imp = rules.rate.exact_abs, rules.rate.imprecise_abs
            diff = abs(official - claimed)
        else:
            tol_exact, tol_imp = rules.level.exact_rel, rules.level.imprecise_rel
            diff = abs(official - claimed) / abs(official) if official else float("inf")
        diff = round(diff, 9)  # evita errors de coma flotant a la frontera (11,05 - 10,9 = 0,15000000000000036)
        if slots.comparator == "about":
            tol_exact, tol_imp = tol_exact * rules.approx_factor, tol_imp * rules.approx_factor
        diff_val = diff if ind.kind == "rate" else diff * 100

        def classify(d: float) -> VerdictLabel:
            return VerdictLabel.VERDADER if d <= tol_exact else VerdictLabel.DADA_IMPRECISA if d <= tol_imp else VerdictLabel.ENGANYOS

        if slots.comparator == "more_than":
            ok = official > claimed
            label = VerdictLabel.VERDADER if ok else classify(diff)
            if not ok and label == VerdictLabel.VERDADER:  # difusa però dins arrodoniment: la dada no supera la xifra
                label = VerdictLabel.DADA_IMPRECISA
            detail = f"l'afirmació diu «més de {fmt(claimed)}» i la dada oficial és {fmt(official)}"
        elif slots.comparator == "less_than":
            ok = official < claimed
            label = VerdictLabel.VERDADER if ok else classify(diff)
            if not ok and label == VerdictLabel.VERDADER:
                label = VerdictLabel.DADA_IMPRECISA
            detail = f"l'afirmació diu «menys de {fmt(claimed)}» i la dada oficial és {fmt(official)}"
        else:
            label = classify(diff)
            detail = f"afirmació {fmt(claimed)} vs oficial {fmt(official)}"
        checks.append(Check(name="valor", passed=label == VerdictLabel.VERDADER, detail=
                            f"{detail} · diferència {fmt(diff_val)} {diff_kind}"))

    # --- tendència
    trend_ok: bool | None = None
    if slots.comparator in ("up", "down"):
        if prev is None:
            checks.append(Check(name="tendència", passed=None, detail="sense període anterior per comparar"))
        else:
            went = "up" if official > prev.value else "down" if official < prev.value else "flat"
            trend_ok = went == slots.comparator
            checks.append(Check(name="tendència", passed=trend_ok,
                                detail=f"{prev.period}: {fmt(prev.value)} → {target.period}: {fmt(official)} ({'puja' if went == 'up' else 'baixa' if went == 'down' else 'igual'})"))
            if not trend_ok:
                label = VerdictLabel.ENGANYOS
        if slots.value is None:
            if trend_ok is None:
                return _finish(VerdictLabel.NO_VERIFICABLE, "No hi ha període anterior a la sèrie per comprovar la tendència.",
                               rules, engine=engine, incomplete=True, unit=unit, rule=rule, checks=checks)
            label = VerdictLabel.VERDADER if trend_ok else VerdictLabel.ENGANYOS

    # --- context: veritat sense període o amb territori assumit
    incomplete = False
    if label == VerdictLabel.VERDADER:
        if period_assumed and rules.downgrade_true_without_period:
            label, incomplete = VerdictLabel.FALTA_CONTEXT, True
        elif assumed_territory and rules.downgrade_true_with_assumed_territory:
            label, incomplete = VerdictLabel.FALTA_CONTEXT, True

    official_txt = f"{fmt(official, unit if ind.kind == 'level' else unit)}"
    base = f"Dada oficial ({src}, {target.period}): {official_txt}."
    if claimed is not None:
        base = f"Afirmació: {fmt(claimed, unit)}. " + base
    wrong_parts = []
    if slots.value is not None and diff_val is not None and not checks_value_ok(checks):
        wrong_parts.append(f"La xifra difereix {fmt(diff_val)} {diff_kind} de la dada oficial.")
    if trend_ok is False:
        wrong_parts.append("La tendència indicada no coincideix amb la sèrie.")
    msgs = {
        VerdictLabel.VERDADER: f"{base} La xifra coincideix dins la tolerància ({detail or 'tendència confirmada'}).",
        VerdictLabel.DADA_IMPRECISA: f"{base} La xifra s'hi acosta però no coincideix exactament: diferència de {fmt(diff_val or 0)} {diff_kind}.",
        VerdictLabel.ENGANYOS: f"{base} " + " ".join(wrong_parts),
    }
    if label == VerdictLabel.FALTA_CONTEXT:
        why = []
        if period_assumed:
            why.append(f"no precisa el període (s'ha comparat amb l'últim disponible, {target.period})")
        if assumed_territory:
            why.append("no indica el territori (hi ha dades per a diversos àmbits)")
        text = f"{base} La xifra és correcta, però l'afirmació {' i '.join(why)}."
    else:
        text = msgs[label]
    return _finish(
        label, text.replace("  ", " ").strip(), rules, engine=engine, incomplete=incomplete or period_assumed,
        claimed_value=claimed, official_value=official, official_period=target.period, unit=unit,
        difference=round(diff_val, 3) if diff_val is not None else None, difference_kind=diff_kind if diff_val is not None else None,
        rule=rule, checks=checks,
    )


# ---------------------------------------------------------------------------- normes


def _norm_source(rec: NormRecord) -> str:
    return "BOE" if rec.source == "boe" else "DOGC"


def judge_norm(ref: NormRef, claim_text: str, result: NormResult, rules: VerdictRules, *, engine: str = "rules") -> VerdictResult:
    checks: list[Check] = []
    rule = "norma: coincidència de data de la disposició (exacta / mateix any / altre any)"
    recs = result.records
    if not recs:
        checks.append(Check(name="existència", passed=False, detail=f"cap resultat per a {ref.label} a BOE/DOGC"))
        return _finish(VerdictLabel.NO_VERIFICABLE,
                       f"No s'ha trobat «{ref.label}» al BOE ni al DOGC: no es pot confirmar que existeixi (pot ser un error de cita o no estar consolidada).",
                       rules, engine=engine, incomplete=True, rule=rule, checks=checks)
    checks.append(Check(name="existència", passed=True, detail=f"{len(recs)} resultat(s): " + ", ".join(f"{_norm_source(r)} {r.identifier}" for r in recs)))

    chosen = None
    if ref.claimed_date:
        same = [r for r in recs if r.date[:10] == ref.claimed_date.isoformat()]
        chosen = same[0] if same else None
    elif len(recs) == 1:
        chosen = recs[0]
    elif len(recs) > 1:
        checks.append(Check(name="ambigüitat", passed=False, detail="diverses normes amb el mateix número: " + "; ".join(f"{fmt_date(r.date)} ({r.title[:50]}…)" for r in recs)))
        return _finish(VerdictLabel.FALTA_CONTEXT,
                       f"«{ref.label}» correspon a {len(recs)} normes diferents ({', '.join(fmt_date(r.date) for r in recs)}); cal precisar quina.",
                       rules, engine=engine, incomplete=True, rule=rule, checks=checks)

    if ref.claimed_date and chosen is None:
        real = recs[0]
        rd = date.fromisoformat(real.date[:10])
        if rd.year == ref.claimed_date.year:
            label = VerdictLabel(rules.norm.date_same_year)
        else:
            label = VerdictLabel(rules.norm.date_other_year)
        checks.append(Check(name="data", passed=False, detail=f"afirmació {ref.claimed_date.isoformat()} vs oficial {real.date}"))
        return _finish(label, f"La dada oficial ({_norm_source(real)}) data «{ref.label}» el {fmt_date(real.date)}, no el {fmt_date(ref.claimed_date.isoformat())}.",
                       rules, engine=engine, rule=rule, checks=checks, official_period=real.date)

    assert chosen is not None
    if ref.claimed_date:
        checks.append(Check(name="data", passed=True, detail=f"coincideix: {chosen.date}"))
    if ref.claimed_status and chosen.in_force is not None:
        ok = (ref.claimed_status == "in_force") == chosen.in_force
        checks.append(Check(name="vigència", passed=ok, detail=f"afirmació {'vigent' if ref.claimed_status == 'in_force' else 'derogada'} vs oficial {'vigent' if chosen.in_force else 'no vigent'}"))
        if not ok:
            return _finish(VerdictLabel.ENGANYOS,
                           f"«{ref.label}» ({_norm_source(chosen)}) és {'vigent' if chosen.in_force else 'no vigent'}, contràriament al que diu l'afirmació.",
                           rules, engine=engine, rule=rule, checks=checks, official_period=chosen.date)
    if ref.claimed_date or ref.claimed_status:
        return _finish(VerdictLabel(rules.norm.date_exact),
                       f"La norma existeix: {chosen.title} ({_norm_source(chosen)}, {fmt_date(chosen.date)}) i coincideix amb el que diu l'afirmació.",
                       rules, engine=engine, rule=rule, checks=checks, official_period=chosen.date)
    # Sense data ni estat: només existència. El títol ha de compartir tema amb l'afirmació.
    claim_terms = set(content_tokens(re.sub(r"\d+/\d+", " ", claim_text))) - set(content_tokens(chosen.rank + " llei ley"))
    title_terms = set(content_tokens(chosen.title))
    overlap = claim_terms & title_terms
    checks.append(Check(name="tema", passed=bool(overlap), detail="coincidència amb el títol: " + (", ".join(sorted(overlap)) or "cap")))
    if overlap:
        return _finish(VerdictLabel.VERDADER,
                       f"La norma existeix i el seu títol concorda amb l'afirmació: {chosen.title} ({_norm_source(chosen)}, {fmt_date(chosen.date)}).",
                       rules, engine=engine, rule=rule, checks=checks, official_period=chosen.date)
    return _finish(VerdictLabel.FALTA_CONTEXT,
                   f"«{ref.label}» existeix ({chosen.title}), però no es pot comprovar el que se n'afirma sense una data, un estat o un tema que coincideixi amb el títol.",
                   rules, engine=engine, incomplete=True, rule=rule, checks=checks, official_period=chosen.date)


# ---------------------------------------------------------------------------- sense sèrie / font no disponible


def judge_unverifiable(reason: str, rules: VerdictRules, *, engine: str = "rules") -> VerdictResult:
    return _finish(VerdictLabel.NO_VERIFICABLE, reason, rules, engine=engine, incomplete=True,
                   rule="sense sèrie oficial aplicable", checks=[Check(name="font oficial", passed=False, detail=reason)])
