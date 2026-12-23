r"""One file a minion named in a reply, read back as text for the panel's own reader.

WHY THIS EXISTS

A minion writes links. `[[note]]`, `[app.js](ui/app.js)`, and every so often a full
`file:///C:/...` path a model spelled out. Handing those to `obsidian://` meant two bad things
at once: half of them did not open at all, and the ones that did threw the user out of the
panel into another program.

So the panel opens the file itself. This is the part that reads it, and it is deliberately the
narrowest thing that can do that job:

  * inside that minion's OWN folder, and the check is made on the RESOLVED path -- so `..`, a
    junction and a symbolic link are all answered by where they actually land, not by how they
    were spelled;
  * past `walls`, the same wall the files, calendar and focus tabs ask before they read;
  * a text file, by extension, and not a big one;
  * and never a dotfile: `.env` is exactly the shape of file a reply might helpfully link to.

WHAT GOES BACK

The file's own name and its text. Never its path -- not in the answer and not in a refusal. The
page has the path in an attribute because it had to send it; nothing draws it, and an error that
said "C:\... not found" would put it on screen by the back door (the interface never shows
system paths).

This module does not know what a minion is, which is why it can be tested without one
(tests/test_notefile.py).
"""

from __future__ import annotations

from pathlib import Path

import i18n
import walls


class Refused(Exception):
    """Why it will not be opened, in words that name no path."""


# What the reader can show. A file the panel cannot render as text is not a refusal to be
# explained away -- it is a different feature, and it is not this one.
READABLE = {
    ".md", ".markdown", ".txt", ".text", ".log", ".csv", ".tsv",
    ".py", ".pyi", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte",
    ".json", ".jsonl", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf",
    ".html", ".htm", ".css", ".scss", ".xml", ".svg",
    ".sh", ".bash", ".ps1", ".bat", ".sql", ".rs", ".go", ".rb", ".php",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".java", ".kt", ".swift",
}

LIMIT = 400_000          # bytes; past this the reader is not the right tool
LINES = 4_000            # and past this it is a wall of text, not a file to read


def _target(cwd: str | Path, relative: str) -> Path:
    """The file this link means, or a refusal. Absolute paths are not links, they are somewhere
    else entirely -- the page resolves them against the folder before it sends them."""
    rel = str(relative or "").replace("\\", "/").strip()
    if not rel:
        raise Refused(i18n.t("server.notefile.error.no-file-at-link"))
    if rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        raise Refused(i18n.t("server.notefile.error.link-not-here"))
    base = Path(cwd).resolve()
    try:
        target = (base / rel).resolve()
    except OSError as why:                              # a name Windows will not even resolve
        raise Refused(i18n.t("server.notefile.error.open")) from why
    # After resolving, not before: this is the line that answers `..`, a junction, and a link
    # pointing out of the folder. All three spell differently and land in the same place.
    try:
        inside = target.relative_to(base)
    except ValueError:
        raise Refused(i18n.t("server.notefile.error.outside-folder")) from None
    if any(part.startswith(".") for part in inside.parts):
        raise Refused(i18n.t("server.notefile.error.not-here"))
    return target


def read(cwd: str | Path, relative: str, who: str) -> dict:
    """The file's name and its text, or Refused."""
    target = _target(cwd, relative)
    if not walls.allowed(who, Path(cwd), target):
        raise Refused(i18n.t("server.notefile.error.out-of-reach"))
    if target.suffix.lower() not in READABLE:
        raise Refused(i18n.t("server.notefile.error.type"))
    try:
        if not target.is_file():
            raise Refused(i18n.t("server.notefile.error.not-found"))
        size = target.stat().st_size
    except OSError as why:
        raise Refused(i18n.t("server.notefile.error.open")) from why
    if size > LIMIT:
        raise Refused(i18n.t("server.notefile.error.too-big"))
    try:
        raw = target.read_bytes()
    except OSError as why:
        raise Refused(i18n.t("server.notefile.error.read")) from why
    # A file whose extension says text and whose bytes say otherwise: say so rather than paint
    # the page with replacement characters.
    if b"\0" in raw:
        raise Refused(i18n.t("server.notefile.error.not-text"))
    text = raw.decode("utf-8", errors="replace")
    lines = text.split("\n")
    clipped = len(lines) > LINES
    if clipped:
        text = "\n".join(lines[:LINES])
    return {"name": target.name, "text": text, "clipped": clipped, "lines": len(lines)}
