"""A restore point before every turn, and a way back.

This came before anything else, and the reason is one measurement:
the vault is not versioned. Nothing in it is. A minion writes into a note, gets
it wrong, and there is no previous version anywhere on the machine -- not in a
recycle bin, not in a `.bak`, nowhere. That is the state the panel has been
telling them to trust with their files.

WHAT THIS IS

A git repository inside the vault that nobody looks at. Before a minion is
given a turn, the vault as it stands is committed; if the turn goes wrong, the
files that turn touched are put back. The word "git" never reaches the panel --
what reaches it is "before the language tutor answered, 14:32, four files".

A turn is the unit because a turn is the unit of work. Hooking every individual
write is not possible from here anyway: the minion writes through Claude Code's
own tools, in its own process, and this program never sees the call.

WHAT IT PROTECTS, AND WHAT IT DOES NOT

Measured on the vault it was written for: 778 files, 819 MB -- of which the
markdown is 120 files and 1.2 MB. The rest is 39 PDFs, lecture slides, archives
and video sitting in `06 Archive`, which nothing writes to and nothing edits.

So the text is versioned and the heavy formats are not. Committing 800 MB of
scans to protect 1.2 MB of notes would double the disk the vault costs for a
class of file no minion has ever written. The trade is worth naming out loud:
IF A MINION DELETES A PDF, THIS CANNOT BRING IT BACK. Notes, cards, skills,
plans, JSON -- all of those it can.

WHY IT IS SAFE TO UNDO

Restoring is itself a change, so it takes its own snapshot first: whatever the
files looked like a second before the undo is a commit too, and an undo can be
undone. Nothing here ever runs `git reset --hard`, ever touches a branch, and
ever deletes an object. The only destructive verb in the file is `restore`, and
only on paths the caller passed in.

And it is local. No remote is ever configured, nothing is pushed, and the
sensitive folders are in the repository exactly as they are on disk -- which is
the same place they already were.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any

import vault

# Under a minute, because a hung git must never be the reason a turn does not
# start. Every call here is on the path of something the person is waiting for.
TIMEOUT = 20

# Who the commits belong to, and how paths come back. Set per command rather
# than in the repository's config, so this never touches -- or depends on --
# the user's own git identity.
#
# core.quotePath is not a detail here: git escapes any byte over 127 in a file
# name by default, so on this vault every single path came back as
# "03 Projects/Ø®Ø·Ø©.md" instead of its name. The panel would
# have shown that to the user and handed it back for the undo, which would then
# match nothing. An Arabic vault makes this the common case rather than an edge
# one -- caught by the tests before it ever reached a screen.
WHO = ["-c", "user.name=Groo",
       "-c", "user.email=panel@groo.local",
       "-c", "core.quotePath=false"]

# What is not versioned, and why each line is here.
#
# Everything on this list is heavy, binary, and never written by a minion --
# lecture slides, scans, archives, video. Measured on a real vault: these are
# 810 MB of the 819, against 1.2 MB of markdown. Committing them would double
# what the vault costs on disk to protect a class of file nothing edits.
#
# Small images are NOT on the list on purpose: a chart or a mark a minion makes
# is a thing it wrote, and a thing it wrote is a thing that should come back.
IGNORE = """# The panel's own history. Text is kept; heavy binaries are not -- see
# history.py for why. Delete a line to start protecting that kind of file.
*.pdf
*.ppt
*.pptx
*.doc
*.docx
*.xls
*.xlsx
*.rar
*.zip
*.7z
*.iso
*.jar
*.exe
*.msi
*.mp4
*.mkv
*.avi
*.mov
*.mp3
*.wav
*.m4a

# Obsidian rewrites these on every pane you open. They are not your notes.
.obsidian/workspace*.json
.obsidian/cache
.trash/
"""


_checked: set[str] = set()


def _git(where: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    """One git command, with its output as text and its failures as data.

    `check` is off by default on purpose: almost every caller here would rather
    have an empty answer than an exception on the turn path.
    """
    return subprocess.run(
        ["git", "--literal-pathspecs", "-C", str(where), *WHO, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=TIMEOUT, check=check,
        # The panel runs under pythonw: without this every git call opens its own console window.
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def ready(where: Path | None = None) -> Path | None:
    """The vault, with a repository in it -- created on first use.

    Called before every mark, and short-circuits after the first success per
    path: `git rev-parse` on a large working tree is not free, and this runs on
    the path of every turn.
    """
    root = Path(where) if where else vault.root()
    if not root.is_dir():
        return None
    if str(root) in _checked:
        return root

    inside = (root / ".git").is_dir()
    if not inside:
        made = _git(root, "init", "-q", "-b", "main")
        if made.returncode != 0:
            return None
    ignore = root / ".gitignore"
    if not ignore.exists():
        ignore.write_text(IGNORE, encoding="utf-8")
    _checked.add(str(root))
    return root


def mark(label: str, where: Path | None = None) -> str | None:
    """A restore point. Returns its id, or None if there was nothing to save.

    Nothing to save is the common case and is not a failure: two turns in a row
    that only read files produce no commit at all, and the point from before
    the first of them is still the right one to go back to.
    """
    root = ready(where)
    if root is None:
        return None
    added = _git(root, "add", "-A")
    if added.returncode != 0:
        return None
    if not _git(root, "diff", "--cached", "--quiet").returncode:
        return None                              # clean: nothing changed
    stamp = time.strftime("%Y-%m-%d %H:%M")
    done = _git(root, "commit", "-q", "-m", f"{label} · {stamp}")
    if done.returncode != 0:
        return None
    found = _git(root, "rev-parse", "HEAD")
    return found.stdout.strip() or None


def _lines(out: str) -> list[dict[str, str]]:
    rows = []
    for line in out.splitlines():
        status, _, path = line.partition("\t")
        if path:
            rows.append({"how": status.strip()[:1], "path": path.strip()})
    return rows


def changed_since(ref: str, where: Path | None = None) -> list[dict[str, str]]:
    """What has changed in the vault since that restore point -- including what
    is still only on disk, because the turn that made it has not been committed
    and does not need to be for the person to want it undone."""
    root = ready(where)
    if root is None or not ref:
        return []
    _git(root, "add", "-A")                      # so new files are seen at all
    return _lines(_git(root, "diff", "--cached", "--name-status", ref).stdout)


def points(limit: int = 12, where: Path | None = None) -> list[dict[str, Any]]:
    """The recent restore points, newest first."""
    root = ready(where)
    if root is None:
        return []
    out = _git(root, "log", f"-{int(limit)}", "--format=%H\t%s\t%ct").stdout
    made = []
    for line in out.splitlines():
        bits = line.split("\t")
        if len(bits) == 3:
            made.append({"id": bits[0], "label": bits[1], "at": int(bits[2])})
    return made


def undo(ref: str, paths: list[str], where: Path | None = None) -> dict[str, Any]:
    """Put those paths back to how they were at that restore point.

    Paths, not the whole vault, and that is the whole safety of it: while a
    minion was writing, the user may have been typing in Obsidian. Rolling the
    vault back wholesale would take their work with it, silently. So the caller
    says which files, having seen the list.

    And the state being replaced is committed first, so this is reversible.
    """
    root = ready(where)
    if root is None or not ref or not paths:
        return {"ok": False, "error": "nothing to undo"}

    resolved = _git(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
    if resolved.returncode != 0:
        return {"ok": False, "error": "invalid restore point"}
    ref = resolved.stdout.strip()

    wanted = []
    for raw in paths:
        # Inside the vault, and nowhere else. The path comes from a browser.
        try:
            candidate = root / str(raw)
            full = candidate.resolve()
            relative = full.relative_to(root.resolve())
            if (not relative.parts or any(p.casefold() == ".git" for p in relative.parts)
                    or candidate.is_symlink() or full.is_dir()):
                continue
        except (ValueError, OSError):
            continue
        wanted.append(relative.as_posix())
    if not wanted:
        return {"ok": False, "error": "no path inside the vault"}

    # A missing commit can mean either no change or failure. Only a clean,
    # committed tree proves that the current contents were actually saved.
    before = mark("before undo", root)
    head = _git(root, "rev-parse", "--verify", "HEAD")
    dirty = _git(root, "status", "--porcelain", "--untracked-files=normal")
    if head.returncode != 0 or dirty.returncode != 0 or dirty.stdout.strip():
        return {"ok": False, "error": "could not save current files before undo"}
    before = head.stdout.strip()
    for one in wanted:
        if (root / one).is_file():
            tracked = _git(root, "ls-files", "--error-unmatch", "--", one)
            if tracked.returncode != 0:
                return {"ok": False, "error": "current file is not protected by history"}

    # `restore --source` writes the old content over the working tree and the
    # index for exactly these paths. A file that did not exist at `ref` is not
    # restored by it, so it is removed separately -- that is what "the minion
    # created this and should not have" looks like.
    done = _git(root, "restore", "--source", ref, "--staged", "--worktree",
                "--", *wanted)
    gone = []
    failed = []
    if done.returncode != 0:
        # The usual reason: a path that has no version at `ref` at all.
        for one in wanted:
            single = _git(root, "restore", "--source", ref, "--staged",
                          "--worktree", "--", one)
            if single.returncode == 0:
                continue
            # A failed restore is not proof the file was created after `ref`.
            # git fails for other reasons too -- a locked index, a broken
            # object, a bad ref -- and deleting the user's file on that guess is
            # the difference between an undo and a loss. So ask the tree
            # directly, and only remove what it says was never there.
            listed = _git(root, "ls-tree", "--name-only", ref, "--", one)
            absent = listed.returncode == 0 and not listed.stdout.strip()
            if not absent:
                failed.append(one)
                continue
            target = root / one
            if target.is_file():
                target.unlink()
                gone.append(one)
    kept = mark("بعد التراجع", root)
    restored = [one for one in wanted if one not in gone and one not in failed]
    return {"ok": not failed, "restored": restored, "removed": gone,
            "failed": failed, "safety": before, "after": kept}
