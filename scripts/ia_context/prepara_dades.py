#!/usr/bin/env python3
"""Pas 1 — Afirmacions candidates amb el seu context, a partir de transcripcions (.vtt, .srt, .txt amb marques de temps, .json).

    backend\\.venv\\Scripts\\python scripts\\ia_context\\prepara_dades.py carpeta_de_transcripcions dades\\candidates.jsonl

Fa servir el detector d'afirmacions de DADA (regles, sense IA). Les transcripcions són de debats i declaracions públiques;
el fitxer resultant és per entrenar el model al teu ordinador: no el pugis enlloc ni el desis al repositori.
"""

import argparse
import hashlib
from pathlib import Path

from comu import write_jsonl  # afegeix backend/src al camí: els mòduls de DADA s'importen després


def candidates(text: str, source: str, provider) -> list[dict]:  # noqa: ANN001
    from dada.modules.validator.transcript import group_cues, parse_transcript

    cues, _fmt = parse_transcript(text)
    segs = group_cues(cues)
    out = []
    for i, seg in enumerate(segs):
        prev = segs[i - 1].text[-450:] if i else ""
        nxt = segs[i + 1].text[:300] if i + 1 < len(segs) else ""
        context = "\n".join(t for t in (prev, seg.text[:700], nxt) if t)
        for c in provider.classify_claims(seg.text):
            if c.kind != "factual" or not c.check_worthy:
                continue
            cid = hashlib.sha1(f"{source}|{c.text}".encode()).hexdigest()[:12]
            out.append({"id": cid, "source": source, "speaker": seg.speaker, "claim": c.text, "context": context})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("carpeta", type=Path)
    ap.add_argument("sortida", type=Path)
    args = ap.parse_args()
    from dada.ai.rules.provider import RulesProvider

    provider = RulesProvider()
    rows: list[dict] = []
    for f in sorted(args.carpeta.iterdir()):
        if f.suffix.lower() in (".vtt", ".srt", ".txt", ".json"):
            found = candidates(f.read_text(encoding="utf-8", errors="replace"), f.name, provider)
            print(f"{f.name}: {len(found)} afirmacions")
            rows += found
    args.sortida.parent.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.sortida, rows)
    print(f"Total: {len(rows)} → {args.sortida}")


if __name__ == "__main__":
    main()
