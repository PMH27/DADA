#!/usr/bin/env python3
"""Pas 4 — Entrenament (QLoRA) del model de context sobre Qwen3-4B-Instruct-2507, en una GPU gratuïta (Google Colab o Kaggle, T4 16 GB).

    pip install -r scripts/ia_context/requirements-entrena.txt     (al Colab; regla d'or 6: versions exactes)
    python scripts/ia_context/entrena.py dades/revisades.jsonl sortida_model

Amb 4 GB de VRAM el model funciona (inferència), però entrenar-lo n'exigeix més: per això es fa al núvol una sola vegada.
Després: convertir a GGUF i crear el model d'Ollama (docs/ia-local.md, pas 5). NO s'ha executat en aquest repositori.
"""

import argparse
import json
import random
from pathlib import Path

from comu import chat_example, read_jsonl

BASE = "Qwen/Qwen3-4B-Instruct-2507"


def split(rows: list[dict], test_share: float = 0.15, seed: int = 13) -> tuple[list[dict], list[dict]]:
    rows = [r for r in rows if r.get("label") and not r.get("needs_review")]
    random.Random(seed).shuffle(rows)
    cut = max(1, int(len(rows) * test_share))
    return rows[cut:], rows[:cut]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("revisades", type=Path)
    ap.add_argument("sortida", type=Path)
    ap.add_argument("--epochs", type=float, default=3)
    args = ap.parse_args()
    train, test = split(read_jsonl(args.revisades))
    args.sortida.mkdir(parents=True, exist_ok=True)
    (args.sortida / "test.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in test), encoding="utf-8")
    print(f"Entrenament: {len(train)} · prova: {len(test)} (desada per a avalua.py)")

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForCausalLM.from_pretrained(BASE, device_map="auto", quantization_config=BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16))
    trainer = SFTTrainer(
        model=model, processing_class=tok, train_dataset=Dataset.from_list([chat_example(r) for r in train]),
        peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                               target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]),
        args=SFTConfig(output_dir=str(args.sortida / "checkpoints"), num_train_epochs=args.epochs, per_device_train_batch_size=2,
                       gradient_accumulation_steps=8, learning_rate=2e-4, logging_steps=10, save_strategy="epoch",
                       assistant_only_loss=True, fp16=True, report_to="none"),
    )
    trainer.train()
    trainer.save_model(str(args.sortida / "adaptador"))
    merged = trainer.model.merge_and_unload()
    merged.save_pretrained(str(args.sortida / "model-fusionat"))
    tok.save_pretrained(str(args.sortida / "model-fusionat"))
    print(f"Model fusionat a {args.sortida / 'model-fusionat'}: ara converteix-lo a GGUF (docs/ia-local.md).")


if __name__ == "__main__":
    main()
