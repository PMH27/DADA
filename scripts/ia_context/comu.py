"""Peces compartides del kit de la IA de context (ADR 0017): fa servir el mateix esquema, prompt i validació que el servidor."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from dada.ai import context as ctx  # noqa: E402

FIELDS = ("claim_type", "tone", "nuance", "reason", "evidence_quote", "confidence")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def chat_example(row: dict) -> dict:
    """Una fila etiquetada → conversa per a l'entrenament (sistema, usuari, resposta JSON)."""
    label = {k: row["label"][k] for k in FIELDS}
    return {"messages": [
        {"role": "system", "content": ctx.SYSTEM_PROMPT},
        {"role": "user", "content": ctx.user_prompt(row["claim"], row["context"])},
        {"role": "assistant", "content": json.dumps(label, ensure_ascii=False)},
    ]}
