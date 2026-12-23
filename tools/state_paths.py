"""Every path a core module builds from the program's own folder (two-installers plan, step 3d).

Reads the source (AST), runs nothing. A join like `ROOT / "sessions.json"` or
`Path(__file__).resolve().parent / "logs"` is found and reported with its first segment. The test
(tests/test_state_paths.py) sorts each segment into PROGRAM (ships with the program) or STATE (this
machine's, and must come from instance.state_dir()); a segment in neither fails until someone decides.

.venv/Scripts/python tools/state_paths.py prints module:line segment
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: Names that hold the program's folder in the core modules.
FOLDER_NAMES = frozenset({"ROOT", "HERE", "here", "_ROOT", "BASE"})
#: Not core: the coding minion's tools, trials, copies, the tests themselves.
SKIP_DIRS = ("tests", "tools", "experiments", "backups", ".venv", "node_modules", "catalog", "desktop", "ui",
             # the labs' and trials' copies of the program, not the program itself
             "build",
             # downloaded content and this machine's state, not the program's code
             "skills-store", "plugins-store", "connectors-store", "models", "logs", "conversations", "snapshots",
             # a private income folder: not part of the product
             "income")


def _is_folder(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id in FOLDER_NAMES
    return "__file__" in ast.unparse(node)


def joins(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and _is_folder(node.left)
                and isinstance(node.right, ast.Constant) and isinstance(node.right.value, str)):
            out.append((node.lineno, node.right.value))
    return out


def core_files() -> list[Path]:
    found = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT)
        if rel.parts[0] in SKIP_DIRS or any(p.startswith(".") for p in rel.parts):
            continue
        found.append(path)
    # The hooks under tools/ run inside the program (edition_map.CORE) -- they count.
    found += [ROOT / "tools" / "gate_hook.py"]
    return [p for p in found if p.is_file()]


def scan() -> list[tuple[str, int, str]]:
    return [(p.relative_to(ROOT).as_posix(), line, seg) for p in core_files() for line, seg in joins(p)]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for module, line, seg in scan():
        print(f"{module}:{line}  {seg}")
