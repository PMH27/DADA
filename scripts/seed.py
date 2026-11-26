"""Carrega les dades de demostració: mitjans, 60 titulars sintètics i 5 actors sintètics.

Ús (des de l'arrel):  backend\\.venv\\Scripts\\python scripts\\seed.py
Idempotent: es pot executar tantes vegades com es vulgui.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from dada.core.bootstrap import bootstrap  # noqa: E402
from dada.core.logging import setup_logging  # noqa: E402

if __name__ == "__main__":
    setup_logging()
    print(json.dumps(bootstrap(force_demo_data=True), indent=2, ensure_ascii=False, default=str))
