"""Exportació d'un informe del validador (JSON, CSV, Markdown).

Conté: metadades públiques, el resum extractiu (≤ 3 frases), i per a cada afirmació verificable la frase literal, l'orador,
el segon del vídeo, el veredicte, la xifra oficial i la font (URL + data de consulta). **Mai** el cos de la notícia ni la
transcripció (regla d'or 5; ADR 0010): ni `ValidationReportOut.transcript` ni res que no sigui a la BD.
"""

import csv
import io
import json
import re

from dada.modules.validator.service import ClaimOut, ValidationReportOut

CSV_FIELDS = [
    "run_id", "claim_id", "claim", "speaker_label", "speaker", "speaker_how", "timestamp", "start_s", "watch_url", "verdict", "confidence",
    "needs_review", "claimed_value", "official_value", "official_period", "unit", "rule", "rationale", "official_source",
    "official_url", "official_series", "queried_at", "simulated", "engine", "ai_assisted", "possible_contradictions",
]
SPEAKER_HOW = {
    "indicat": "indicat per la persona",
    "assignat": "parlant assignat per la persona",
    "etiqueta": "nom del parlant a la transcripció",
    "atribuida": "atribuït pel text (heurística)",
}
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "\x0b")


def _safe(value: object) -> object:
    """Evita la injecció de fórmules en obrir el CSV amb Excel (el text de les afirmacions és de tercers)."""
    if isinstance(value, str) and value.lstrip(" ").startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def export_dict(report: ValidationReportOut) -> dict:
    data = report.model_dump(mode="json", exclude={"transcript"})
    data["export_notice"] = "Exportació sense el text íntegre de la notícia ni de la transcripció (només afirmacions verificables)."
    return data


def export_json(report: ValidationReportOut) -> str:
    return json.dumps(export_dict(report), ensure_ascii=False, indent=2)


def _csv_row(report: ValidationReportOut, c: ClaimOut) -> dict:
    v = c.verdict
    src = v.sources[0] if v and v.sources else None
    return {
        "run_id": report.run_id, "claim_id": c.claim_id, "claim": c.text, "speaker_label": c.speaker_label or "",
        "speaker": c.speaker.name if c.speaker else "",
        "speaker_how": c.speaker.how if c.speaker else "", "timestamp": c.timestamp if c.start_s is not None else "",
        "start_s": "" if c.start_s is None else c.start_s, "watch_url": c.watch_url or "", "verdict": v.label if v else "",
        "confidence": "" if v is None else v.confidence, "needs_review": "" if v is None else v.needs_review,
        "claimed_value": "" if not v or v.claimed_value is None else v.claimed_value,
        "official_value": "" if not v or v.official_value is None else v.official_value,
        "official_period": (v.official_period or "") if v else "", "unit": (v.unit or "") if v else "",
        "rule": v.rule if v else "", "rationale": v.rationale if v else "",
        "official_source": src.source_name if src else "", "official_url": src.human_url if src else "",
        "official_series": src.series_id if src else "", "queried_at": src.queried_at.isoformat() if src else "",
        "simulated": src.simulated if src else "", "engine": c.engine, "ai_assisted": c.ai_assisted,
        "possible_contradictions": len(c.crossref),
    }


def export_csv(report: ValidationReportOut) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for c in report.claims:
        writer.writerow({k: _safe(v) for k, v in _csv_row(report, c).items()})
    return "﻿" + buf.getvalue()  # BOM: Excel obre bé els accents


def _one_line(text: str) -> str:
    return " ".join((text or "").split())


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()<>#+!|~&])")


def _md(text: str | None) -> str:
    """Text de tercers dins el Markdown: una sola línia i sense sintaxi activa (enllaços, HTML, èmfasi)."""
    return _MD_SPECIAL.sub(lambda m: "\\" + m.group(1), _one_line(text or ""))


def _md_url(url: str | None) -> str | None:
    """Només URL http(s), amb espais i parèntesis codificats perquè no trenquin l'enllaç."""
    if not url or not url.lower().startswith(("http://", "https://")):
        return None
    return url.replace(" ", "%20").replace("(", "%28").replace(")", "%29").replace("<", "%3C").replace(">", "%3E")


def export_markdown(report: ValidationReportOut) -> str:
    r = report
    out = [f"# Informe del validador DADA #{r.run_id}", ""]
    out += [f"- **Títol:** {_md(r.title) or '—'}"]
    if r.outlet_name or r.author:
        out += [f"- **Mitjà / canal:** {_md(r.outlet_name) or '—'}" + (f" · {_md(r.author)}" if r.author else "")]
    if r.source_url and _md_url(r.source_url):
        out += [f"- **Font:** <{_md_url(r.source_url)}>"]
    out += [
        f"- **Origen del text:** {r.origin} · accés: {r.access}" + (" · anàlisi limitada (mur de pagament)" if r.limited else ""),
        f"- **Motor:** {r.provider} · {'assistit per IA' if r.ai_assisted else 'regles deterministes, sense IA generativa'}",
        "", "> " + r.retention_note, ""]
    if r.summary.sentences:
        out += ["## Resum extractiu per regles (TextRank) — sense IA", ""]
        for s in r.summary.sentences:
            stamp = f" ({s.timestamp})" if s.start_s is not None else ""
            out.append(f"- «{_md(s.text)}»{stamp}")
        out.append("")
    out += [f"## Afirmacions verificables ({len(r.claims)})", ""]
    for i, c in enumerate(r.claims, 1):
        v = c.verdict
        head = f"### {i}. {v.label if v else 'Sense veredicte'}"
        out += [head, "", f"> «{_md(c.text)}»", ""]
        if c.speaker:
            how = SPEAKER_HOW.get(c.speaker.how, SPEAKER_HOW["atribuida"])
            label = f"{_md(c.speaker_label)} → " if c.speaker_label else ""
            out.append(f"- **Orador:** {label}{_md(c.speaker.name)} ({how})")
        elif c.speaker_label:
            out.append(f"- **Parlant:** {_md(c.speaker_label)} (sense assignar a cap actor)")
        if c.start_s is not None:
            out.append(f"- **Moment del vídeo:** {c.timestamp}" + (f" — <{c.watch_url}>" if c.watch_url else ""))
        if v:
            if v.claimed_value is not None or v.official_value is not None:
                unit = f" {v.unit}" if v.unit else ""
                out.append(f"- **Afirmat:** {v.claimed_value}{unit} · **Oficial:** {v.official_value}{unit} ({v.official_period or 'sense període'})")
            out.append(f"- **Justificació:** {_md(v.rationale)}")
            out.append(f"- **Confiança:** {round(v.confidence * 100)}%" + (" · cal revisió humana" if v.needs_review else ""))
            for s in v.sources:
                sim = " · dada simulada (demo)" if s.simulated else ""
                out.append(f"- **Font oficial:** [{s.source_name} ({s.series_id})]({s.human_url}) · consultada el {s.queried_at:%Y-%m-%d}{sim}")
        for x in c.crossref:
            who = _md(x.actor_name) or "l'actor"
            link = _md_url(x.source_url)
            tag = " · assistit per IA" if x.engine == "llm" else ""
            out.append(f"- **{x.label}:** {who}, {x.said_at:%Y-%m-%d}: «{_md(x.statement_text)}»" + (f" (<{link}>)" if link else "") + tag)
        out.append("")
    out += ["---", "", r.disclaimer, ""]
    out += [f"_{label}_" for label in r.labels]
    return "\n".join(out) + "\n"
