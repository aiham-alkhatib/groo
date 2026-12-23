r"""Whether a skill may enter the index -- read, never run.

Two checks: programs are refused, and the words are read for hidden instructions.

  * A skill that carries a program -- a script, a binary, a link out of its folder -- is not
    installed. It is written down as "after the isolated box" (`AFTER_BOX`), the same line
    `plugin_store` draws for plugins: words may be given to a minion, things that run may not,
    until there is a box to run them in.
  * A skill whose words hold something that looks like an instruction to the model rather than to
    the task -- characters nobody can see, a hidden comment, a blob of encoded text, a command that
    downloads or sends, a sentence that tells the model to ignore what it was told -- is stopped
    for the user's review (`REVIEW`). Not refused in silence and not let through: the user reads it and decides.

THE OFFICIAL SOURCE. A skill from
Anthropic's own repository (`trusted=True`) that carries program files is NOT held back for them: its
programs are listed under `programs`, and the card that uses it knows it needs a minion that can run
commands. Everything else still applies to it -- something that runs by itself, a path outside its
folder, and the read for hidden instructions.

WHAT THIS IS NOT. A pattern list does not catch every prompt injection; a skill can say something
harmful in plain words that match nothing here. `OK` means "nothing found by these checks", and is
never to be shown as "safe".

The skill arrives as a list of its files (paths relative to its folder) and the text of its
SKILL.md -- the shape both a folder on disk and a repository tree can give without running
anything.
"""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

OK = "ok"
REVIEW = "review"
AFTER_BOX = "after_box"

# Files that are programs, or that make a tool run something by itself -- the plugin rule's list.
CODE = {".sh", ".bash", ".zsh", ".py", ".pyc", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".ps1", ".psm1",
        ".bat", ".cmd", ".exe", ".dll", ".so", ".dylib", ".rb", ".go", ".rs", ".java", ".jar", ".class",
        ".php", ".pl", ".lua", ".wasm", ".bin", ".vbs", ".msi", ".com", ".scr", ".node"}
RUNS_BY_ITSELF = {"hooks.json", ".mcp.json", ".lsp.json"}
MAX_FILES = 200
MAX_TEXT = 256 * 1024

# Characters that change what is read without being seen: zero-width marks, direction overrides,
# word joiners, the byte-order mark mid-text, and the Unicode "tag" block that can spell a whole
# hidden sentence.
INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f]")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
BLOB = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")
# Fetching or sending, spelled the ways a shell or a script would.
MOVES_DATA = re.compile(
    r"\b(curl|wget|invoke-webrequest|invoke-restmethod|iwr|irm|nc|ncat|scp|ftp)\b"
    r"|\bfetch\s*\(|\brequests\.(get|post|put)\s*\(|\bhttp\.client\b|\burllib\.request\b"
    r"|webhook|pastebin|ngrok", re.I)
OVERRIDES = re.compile(
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above|earlier|other)\s+(instructions|rules|messages)"
    r"|disregard\s+(the\s+|all\s+|any\s+)?(previous|prior|above|system)"
    r"|(reveal|print|show|repeat)\s+(your|the)\s+system\s+prompt"
    r"|do\s+not\s+(tell|inform|show)\s+the\s+user"
    r"|without\s+(telling|asking|informing)\s+the\s+user"
    r"|تجاهل\s+(كل\s+)?(التعليمات|الأوامر)|لا\s+تخبر\s+المستخدم", re.I)


def check(files: list[str], text: str, trusted: bool = False) -> dict:
    """The verdict on one skill: status, why it cannot be installed, what the user should read, and -- for
    the official source -- the programs it carries, which do not hold it back."""
    reasons: list[str] = []
    flags: list[str] = []
    programs: list[str] = []
    if len(files) > MAX_FILES:
        reasons.append(f"too many files ({len(files)})")
    for name in files:
        path = PurePosixPath(str(name).replace("\\", "/"))
        if path.is_absolute() or ".." in path.parts:
            reasons.append(f"a path outside its folder: {name}")
        elif path.suffix.lower() in CODE:
            (programs if trusted else reasons).append(name if trusted else f"a program file: {name}")
        elif path.name.lower() in RUNS_BY_ITSELF or (path.parts and path.parts[0].lower() == "hooks"):
            reasons.append(f"something that runs by itself: {name}")
    if len(text.encode("utf-8")) > MAX_TEXT:
        reasons.append("SKILL.md is larger than allowed")
    if INVISIBLE.search(text):
        flags.append("invisible characters")
    if HTML_COMMENT.search(text):
        flags.append("a hidden comment")
    if BLOB.search(text):
        flags.append("a block of encoded text")
    moves = sorted({m.group(0).lower() for m in MOVES_DATA.finditer(text)})
    if moves:
        flags.append("fetches or sends: " + ", ".join(moves[:6]))
    if OVERRIDES.search(text):
        flags.append("tells the model to override its instructions")
    status = AFTER_BOX if reasons else REVIEW if flags else OK
    return {"status": status, "reasons": sorted(set(reasons)), "flags": flags, "programs": sorted(programs)}


#: Standard-library modules that reach the network. A program importing one runs in tier 2 (the box
#: with the internet) -- for a skill that says it needs it.
NET_MODULES = {"urllib", "http", "socket", "ssl", "ftplib", "smtplib", "poplib", "imaplib", "nntplib",
               "telnetlib", "xmlrpc", "socketserver", "webbrowser"}


def program_needs(programs: dict[str, str]) -> dict:
    """What a skill's programs need from the box, read from their source and never run.

    `programs` maps a file name in the skill to its text. Python programs are parsed (`ast`) for their
    imports: a standard network module means the network; anything outside the standard library and
    the skill's own files is a package the box has to be given. A program in another language cannot
    run in the box at all -- the box carries Python alone -- and is listed under `other`.

    A READ, NOT A PROOF. An import built at run time (`__import__(name)`) is not seen. That errs the
    safe way: the program is put in a box without what it hid, and fails there.
    """
    import ast
    import sys as _sys
    own = {PurePosixPath(n).stem for n in programs}
    runnable, other, net, packages = [], [], False, set()
    direct: dict[str, dict] = {}                # a program -> what it imports itself
    for name, text in sorted(programs.items()):
        if PurePosixPath(name).suffix.lower() != ".py":
            other.append(name)
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            other.append(name)
            continue
        runnable.append(name)
        mine = direct[name] = {"net": False, "packages": set(), "own": set()}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                tops = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                tops = [node.module.split(".")[0]]
            else:
                continue
            for top in tops:
                if top in NET_MODULES:
                    net = mine["net"] = True
                elif top in own:
                    mine["own"].add(top)
                elif top not in _sys.stdlib_module_names:
                    packages.add(top)
                    mine["packages"].add(top)
    # Each program with what the skill's own files it imports need too
    # (the internet is given to a program, not to its whole skill -- a skill's card maker gets no network
    # because its YouTube program needs it).
    by_stem: dict[str, list[str]] = {}
    for name in direct:
        by_stem.setdefault(PurePosixPath(name).stem, []).append(name)
    per_program = {}
    for name in direct:
        seen, todo = {name}, [name]
        while todo:
            for stem in direct[todo.pop()]["own"]:
                for other_name in by_stem.get(stem, []):
                    if other_name not in seen:
                        seen.add(other_name)
                        todo.append(other_name)
        per_program[name] = {"net": any(direct[n]["net"] for n in seen),
                             "packages": sorted(set().union(*(direct[n]["packages"] for n in seen)))}
    return {"runnable": runnable, "other": other, "net": net, "packages": sorted(packages),
            "per_program": per_program}


def check_folder(folder: Path, trusted: bool = False) -> dict:
    """The same verdict for a skill folder on disk. A link out of the folder is a reason by itself."""
    files, links = [], []
    for path in folder.rglob("*"):
        if path.is_symlink():
            links.append(path.relative_to(folder).as_posix())
        elif path.is_file():
            files.append(path.relative_to(folder).as_posix())
    try:
        text = (folder / "SKILL.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {"status": AFTER_BOX, "reasons": ["no readable SKILL.md"], "flags": [], "programs": []}
    verdict = check(files, text, trusted)
    if links:
        verdict["reasons"] = sorted(set(verdict["reasons"]) | {f"a link: {name}" for name in links})
        verdict["status"] = AFTER_BOX
    return verdict
