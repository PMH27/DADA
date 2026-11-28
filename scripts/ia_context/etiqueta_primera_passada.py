#!/usr/bin/env python3
"""Pas 2 — Primera passada d'etiquetatge amb un model gran (Claude Opus 5.5, API d'Anthropic). Tu només revises els dubtosos.

    $env:ANTHROPIC_API_KEY = "..."   (o `ant auth login`)
    .venv-ia\\Scripts\\python scripts\\ia_context\\etiqueta_primera_passada.py dades\\candidates.jsonl dades\\etiquetades.jsonl

Cada afirmació (amb el seu context) surt UNA vegada cap a l'API d'Anthropic per crear les dades d'entrenament; el model que fa
servir DADA després és 100 % local. Es marca `needs_review` si la confiança és < 0,75, si hi ha matís (són els casos que importen)
o si la cita no és literal. Paquet: `anthropic` (scripts/ia_context/requirements-etiqueta.txt; regla d'or 6).
"""

import argparse
from pathlib import Path

import anthropic
from comu import ctx, read_jsonl, write_jsonl

MODEL = "claude-opus-5-5"


def label_one(client: anthropic.Anthropic, row: dict) -> dict:
    response = client.messages.parse(
        model=MODEL,
        max_tokens=2000,
        system=ctx.SYSTEM_PROMPT,
        messages=[{"role": "user", "content": ctx.user_prompt(row["claim"], row["context"])}],
        output_format=ctx.ContextAnalysis,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        return {**row, "label": None, "needs_review": True, "review_reason": "el model no ha respost"}
    analysis, problem = ctx.validate(response.parsed_output.model_dump(), row["context"])
    review = problem is not None or analysis.confidence < 0.75 or analysis.nuance != "cap"
    return {**row, "label": analysis.model_dump(), "labeled_by": MODEL, "needs_review": review,
            "review_reason": problem or ("matís" if analysis.nuance != "cap" else ("confiança baixa" if review else None))}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("entrada", type=Path)
    ap.add_argument("sortida", type=Path)
    args = ap.parse_args()
    client = anthropic.Anthropic()
    done = {r["id"]: r for r in read_jsonl(args.sortida)} if args.sortida.exists() else {}  # es pot reprendre
    rows = read_jsonl(args.entrada)
    for i, row in enumerate(rows, 1):
        if row["id"] in done:
            continue
        try:
            done[row["id"]] = label_one(client, row)
        except anthropic.APIStatusError as exc:
            print(f"  {row['id']}: error {exc.status_code}; es reintentarà a la propera execució")
            continue
        if i % 20 == 0:
            write_jsonl(args.sortida, list(done.values()))
            print(f"{i}/{len(rows)}")
    write_jsonl(args.sortida, list(done.values()))
    pending = sum(1 for r in done.values() if r["needs_review"])
    print(f"Fet: {len(done)} etiquetades; {pending} per revisar a DADA (pantalla «Revisió d'etiquetes»).")


if __name__ == "__main__":
    main()
