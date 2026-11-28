#!/usr/bin/env python3
"""Pas 6 — Avaluació: compara el model d'Ollama amb les etiquetes revisades del conjunt de prova (mai vist a l'entrenament).

    backend\\.venv\\Scripts\\python scripts\\ia_context\\avalua.py sortida_model\\test.jsonl --model dada-context
    backend\\.venv\\Scripts\\python scripts\\ia_context\\avalua.py sortida_model\\test.jsonl --model qwen3:4b-instruct   (base, per comparar)

Mesures: encert del tipus i del to; precisió i exhaustivitat del matís (el que pot rebaixar un veredicte: la precisió és la que
importa — un matís fals perjudica més que un d'oblidat).
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from comu import ctx, read_jsonl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transcriu import ollama_json  # noqa: E402


def score(pairs: list[tuple[dict, dict | None]]) -> dict:
    c = Counter()
    for gold, pred in pairs:
        c["n"] += 1
        if pred is None:
            c["sense_resposta"] += 1
            continue
        c["tipus"] += pred["claim_type"] == gold["claim_type"]
        c["to"] += pred["tone"] == gold["tone"]
        g, p = gold["nuance"] != "cap", pred["nuance"] != "cap"
        c["tp"] += g and p
        c["fp"] += p and not g
        c["fn"] += g and not p
    n = max(c["n"], 1)
    prec = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else 0.0
    rec = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else 0.0
    return {"n": c["n"], "tipus": round(c["tipus"] / n, 3), "to": round(c["to"] / n, 3), "matis_precisio": round(prec, 3),
            "matis_exhaustivitat": round(rec, 3), "sense_resposta": c["sense_resposta"]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("prova", type=Path)
    ap.add_argument("--model", default="dada-context")
    args = ap.parse_args()
    pairs = []
    for row in read_jsonl(args.prova):
        try:
            raw = ollama_json(ctx.SYSTEM_PROMPT, ctx.user_prompt(row["claim"], row["context"]), ctx.SCHEMA, args.model)
            pred, _problem = ctx.validate(raw, row["context"])
        except Exception:  # noqa: BLE001
            pred = None
        pairs.append((row["label"], pred.model_dump() if pred else None))
    print(score(pairs))


if __name__ == "__main__":
    main()
