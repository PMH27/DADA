"""Hook PostToolUse de Claude Code: comprovació lleugera després d'editar fitxers.

- `.py`      -> `ruff check` (configuració de backend/pyproject.toml) només sobre el fitxer editat.
- `.ts/.tsx` -> `tsc --noEmit` sobre el projecte del frontend (TypeScript no comprova fitxers aïllats).

Silenciós si tot va bé. Si hi ha errors, els escriu a stderr i surt amb codi 2, que és el que fa que
Claude Code els mostri al model. Només usa eines ja instal·lades al projecte (cap dependència nova).
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUFF = ROOT / "backend" / ".venv" / "Scripts" / "ruff.exe"
TSC_JS = ROOT / "frontend" / "node_modules" / "typescript" / "bin" / "tsc"
MAX_LINES = 30
TIMEOUT_S = 120


def _run(cmd: list[str | Path], cwd: Path) -> tuple[int, str]:
    try:
        p = subprocess.run(
            [str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT_S, encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 0, f"(hook: no s'ha pogut executar {cmd[0]}: {exc})"  # un hook trencat no ha de bloquejar la feina
    return p.returncode, (p.stdout + p.stderr).strip()


def check_python(path: Path) -> str | None:
    if not RUFF.exists():
        return None
    # cwd = backend/: `src = ["src", "tests"]` de pyproject.toml és relatiu al directori de treball (sinó, I001 fals)
    code, out = _run(
        [RUFF, "check", "--no-cache", "--output-format", "concise", "--config", "pyproject.toml", path],
        ROOT / "backend",
    )
    return out if code != 0 else None


def check_typescript() -> str | None:
    if not TSC_JS.exists():
        return None
    code, out = _run(["node", TSC_JS, "--noEmit", "-p", ROOT / "frontend" / "tsconfig.json"], ROOT / "frontend")
    return out if code != 0 else None


def main() -> int:
    sys.stderr.reconfigure(encoding="utf-8")  # la consola de Windows (cp1252) trencaria els accents
    try:
        payload = json.load(sys.stdin)
        file_path = Path(payload["tool_input"]["file_path"]).resolve()
    except (ValueError, KeyError, TypeError, OSError):
        return 0
    if not file_path.exists() or ROOT not in file_path.parents:
        return 0
    rel = file_path.relative_to(ROOT).as_posix()
    if rel.startswith(("backend/.venv/", "frontend/node_modules/", "frontend/dist/")):
        return 0

    report: str | None = None
    if file_path.suffix == ".py":
        report = check_python(file_path)
    elif file_path.suffix in {".ts", ".tsx"} and rel.startswith("frontend/"):
        report = check_typescript()
    if not report:
        return 0

    lines = report.splitlines()
    extra = f"\n... (+{len(lines) - MAX_LINES} línies més)" if len(lines) > MAX_LINES else ""
    print(f"[hook post-edició] problemes després d'editar {rel}:\n" + "\n".join(lines[:MAX_LINES]) + extra, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
