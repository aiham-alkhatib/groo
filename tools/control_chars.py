"""Find control characters that do not belong in a text file.

Why it exists: an edit script written inside a shell heredoc turned `\\0` in a path
into a NUL byte in the coding minion's card, and `\\n` into a real line break inside a string in hub.py.
The same mistake had already broken four files (`\\a` and `\\b` in paths). Twice is a
test, not another promise: this looks for the characters those escapes leave behind.

Tab, line feed and carriage return are text; every other C0 control and DEL is not.

Usage:
    python tools/control_chars.py this repository's tracked text files
    python tools/control_chars.py PATH [PATH...] those files, or the text files under those folders
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
TEXT = {".py", ".js", ".mjs", ".css", ".html", ".md", ".json", ".txt", ".toml", ".yml", ".yaml",
        ".ps1", ".bat", ".cmd", ".sh", ".svg"}
# Not ours to keep clean: bought or generated files, and what the program writes about itself.
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "models", "backups", "logs", "vendor",
             ".obsidian"}
NAMES = {0x00: "NUL", 0x07: "BEL (\\a)", 0x08: "BS (\\b)", 0x0B: "VT (\\v)", 0x0C: "FF (\\f)",
         0x1B: "ESC", 0x7F: "DEL"}


def _wanted(path: Path) -> bool:
    return path.suffix.lower() in TEXT and not SKIP_DIRS.intersection(path.parts)


def tracked(root: Path = ROOT) -> list[Path]:
    """The repository's tracked text files -- what a commit would carry."""
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return [root / name for name in out.decode("utf-8").split("\0") if name and _wanted(Path(name))]


def under(folder: Path) -> list[Path]:
    return [p for p in folder.rglob("*") if p.is_file() and _wanted(p.relative_to(folder))]


def scan(paths: list[Path]) -> list[str]:
    """One line per bad character: file, line, column, which character, and the text around it."""
    found = []
    for path in paths:
        try:
            text = path.read_bytes().decode("utf-8", errors="replace")
        except OSError:
            continue
        for number, line in enumerate(text.split("\n"), start=1):
            for match in BAD.finditer(line):
                code = ord(match.group())
                where = match.start()
                around = line[max(0, where - 30):where + 10].replace(match.group(), "¤")
                found.append(f"{path}:{number}:{where + 1}: {NAMES.get(code, f'0x{code:02X}')} — {around.strip()}")
    return found


def main(argv: list[str]) -> int:
    if argv:
        paths: list[Path] = []
        for arg in argv:
            p = Path(arg)
            paths += under(p) if p.is_dir() else [p]
    else:
        paths = tracked()
    found = scan(paths)
    for line in found:
        print(line)
    print(f"{len(paths)} files, {len(found)} bad characters", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
