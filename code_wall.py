"""The wall around code the agents must not reach (opt-in).

Off unless this machine's settings turn it on (on()). When it is up, only the agents the settings
name as keepers read or change the walled code -- the program's own, and whatever else the machine
names (also()). Every other agent cannot read it, list it, search it or write it, and no click on a
permission card can change that. What it was built after: an agent asked to bring hub.py was
granted "once" a tool that then stayed granted to EVERY agent until the panel restarted.

Three layers, because each one alone was measured to fail open (experiments/code_wall_probe):

  1. No shell for anyone but a keeper. Bash and PowerShell read anything the user can read; no path
     rule reaches inside a command line. They are taken out of --tools, so no card can offer them.
  2. permissions.deny rules for the file tools. Only one spelling works: `//c/dev/...` holds,
     `//C:/dev/...` lets the read through (measured). And the rules hold against case, `..`,
     forward slashes -- but NOT against `\\\\?\\C:\\...` or `\\\\localhost\\c$\\...` (measured).
  3. So a PreToolUse hook (tools/wall_hook.py) sees every file tool's input, resolves each path the
     way Windows would, and refuses anything inside a protected root, any UNC or device path, and
     any search that starts above a protected root. It fails CLOSED: an error in it is a refusal.

And an engine that cannot carry the wall (Codex, Antigravity) runs no agent but a keeper.

Honest limit: this holds against the agents on the machine. It is not a wall against someone
sitting at the machine.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parent
HOOK = ROOT / "tools" / "wall_hook.py"
HOOK_TIMEOUT = 30

#: Who may touch the code: a setting of THIS machine, never a default of the program.
#: While this was a constant, any agent that happened to carry the keeper's id got the shell and
#: walked through the wall. A machine that wants one says
#: "code_wall": {"on": true, "keepers": ["<agent id>"]}
#: and everywhere else it says nothing, so nobody is a keeper.
SECTION = "code_wall"
#: A process that must have no keeper at all, whatever a settings file says (the hook, which cannot
#: tell who started it), calls close_keepers(); nothing opens it again.
_closed = False


def close_keepers() -> None:
    global _closed
    _closed = True


def _listed(key: str) -> frozenset[str]:
    """A list of minion ids from this machine's code_wall section. Unreadable is nobody."""
    if _closed:
        return frozenset()
    try:
        import settings as app_settings
        held = app_settings.section(SECTION, {key: []}).get(key)
        return frozenset(k for k in held if isinstance(k, str) and k) if isinstance(held, list) else frozenset()
    except Exception:
        return frozenset()


def keepers() -> frozenset[str]:
    """This machine's keepers. A setting that cannot be read is nobody -- the wall fails closed."""
    return _listed("keepers")


#: The vault's constitution: CLAUDE.md and AGENTS.md at the vault's top are written by
#: the user, by hand. Reading stays open; only the two files at the vault's top, not a project's own
#: CLAUDE.md. Who else may write them is this machine's setting too --
#: "code_wall": {"constitution_writers": ["<agent id>"]} -- and nobody by default, keepers included.
CONSTITUTION = ("CLAUDE.md", "AGENTS.md")
WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def constitution_writers() -> frozenset[str]:
    return _listed("constitution_writers")


def constitution_writer(minion_id: str) -> bool:
    return bool(minion_id) and str(minion_id) in constitution_writers()

#: The tools the wall covers, and the ones only a keeper is given at all.
FILE_TOOLS = ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit", "Glob", "Grep")
SHELLS = frozenset({"Bash", "PowerShell"})
#: The engines that carry the wall. Codex reads the whole disk in its read-only sandbox and has no
#: per-path deny; Antigravity has no read isolation at all.
WALLED_ENGINES = frozenset({"claude"})

#: What the hook says when it refuses. The model hears it; the panel recognises it by the mark.
MARK = "[code-wall]"
REASON = (f"{MARK} This path is protected code or a program's private state. Only the agent this "
          "machine names can read or change it. Do not try another path or another tool to "
          "reach it; tell the user it is protected.")
CONSTITUTION_REASON = (f"{MARK} This is the vault's constitution. You may read it, but only the user "
                       "changes it, by hand. Do not try another path or another tool to write it; "
                       "tell the user what you would change and let them do it.")


def keeper(minion_id: str) -> bool:
    return bool(minion_id) and str(minion_id) in keepers()


#: More code behind the same wall, named by THIS machine: another program on the same
#: disk, its state, its checkouts. Their paths are the machine's, not the program's, so they live in
#: its settings -- "code_wall": {"also": ["C:\\..."]} -- and a fresh install names none.
#: Not touched by close_keepers: the hook walls these too. Absolute paths only; anything else is dropped.
def also() -> list[Path]:
    try:
        import settings as app_settings
        held = app_settings.section(SECTION, {"also": []}).get("also")
    except Exception:
        return []
    if not isinstance(held, list):
        return []
    return [Path(p.strip()) for p in held
            if isinstance(p, str) and PureWindowsPath(p.strip()).is_absolute()]


def _local_app_data() -> list[Path]:
    """Every edition's private folder (instance.py): under LOCALAPPDATA, and wherever
    GROO_STATE moved it. A root too many never opens anything."""
    import instance
    value = os.environ.get("LOCALAPPDATA")
    every = instance.ALL + instance.TRIALS
    found = [Path(value) / inst.folder for inst in every] if value else []
    return found + [instance.private(inst) for inst in every]


def roots(*, with_vault: bool = True) -> list[Path]:
    """Everything behind the wall.

    The program and whatever else this machine names (also); the engines' own homes (sign-ins, and
    the transcripts of a keeper's sessions, which hold the code it read); the program's private
    state; and the vault's git history, which may hold old copies of code.
    `with_vault=False` is the same without the vault's corners -- for workplace.py, which decides
    where the vault is and so cannot ask it.
    """
    home = Path.home()
    found = [ROOT, home / ".claude", home / ".codex"]
    found += _local_app_data()
    found += also()
    if with_vault:
        found += _vault_corners()
    seen, out = set(), []
    for path in found:
        key = _key(path)
        if key not in seen:
            seen.add(key)
            out.append(path)
    return out


def _vault_corners() -> list[Path]:
    found = []
    try:
        import vault
        top = Path(vault.root())
        # The vault's history (the old code copies), and the engines' settings in the vault: a hook
        # written into.claude/settings.json runs inside a KEEPER's next session there -- an agent
        # with Write in the vault could otherwise borrow its reach.
        found += [top / ".git", top / ".claude", top / ".codex"]
    except Exception:
        pass
    return found


#: The roots a search may not start above: the code itself. Listing the vault from its top is
#: normal for an agent that works there, and.git names are not the code, so the vault's.git is not one of these.
def code_roots() -> list[Path]:
    return [ROOT] + also()


def _key(path: str | Path) -> str:
    """One spelling for one place: resolved (junctions, `..`), lower case, backslashes."""
    try:
        resolved = os.path.realpath(str(path))
    except (OSError, ValueError):
        resolved = os.path.abspath(str(path))
    return os.path.normcase(os.path.normpath(resolved)).rstrip("\\/")


def _under(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent + "\\")


def deny_rules() -> list[str]:
    """permissions.deny for the file tools -- layer 2. In both spellings that were measured to hold;
    never `//C:/`, which was measured to let the read through."""
    rules = []
    for root in roots():
        win = PureWindowsPath(str(root))
        drive = win.drive.rstrip(":").lower()
        rest = "/".join(win.parts[1:])
        spellings = [f"//{drive}/{rest}/**", f"{win}\\**"] if drive else [f"{win}\\**"]
        for tool in ("Read", "Edit", "Write", "Glob", "Grep", "NotebookEdit"):
            rules += [f"{tool}({s})" for s in spellings]
    return rules


def constitution_files() -> list[Path]:
    """The two files at the vault's top. Empty when the vault cannot be found -- the hook then
    refuses a write to any file of those names (_writes_constitution), rather than none."""
    try:
        import vault
        top = Path(vault.root())
    except Exception:
        return []
    return [top / name for name in CONSTITUTION]


def constitution_deny_rules() -> list[str]:
    """Layer 2 for the constitution: the write tools only, the file itself, both spellings."""
    rules = []
    for path in constitution_files():
        win = PureWindowsPath(str(path))
        drive = win.drive.rstrip(":").lower()
        spellings = [f"//{drive}/{'/'.join(win.parts[1:])}", str(win)] if drive else [str(win)]
        for tool in ("Edit", "Write", "NotebookEdit"):
            rules += [f"{tool}({s})" for s in spellings]
    return rules


#: What the hook is told on its command line. It cannot ask the settings (wall_hook.main), so the
#: panel, which can, says it: a keeper's session gets the constitution check alone, a constitution
#: writer's gets the code check alone, everyone else both. No flag = both -- closed.
ONLY_CONSTITUTION = "--constitution-only"
WRITES_CONSTITUTION = "--writes-constitution"


def hook_entry(minion_id: str, *, only_constitution: bool = False,
               writes_constitution: bool = False) -> dict:
    flag = ONLY_CONSTITUTION if only_constitution else WRITES_CONSTITUTION if writes_constitution else ""
    command = f'"{sys.executable}" -I "{HOOK}" {minion_id}' + (f" {flag}" if flag else "")
    matcher = WRITE_TOOLS if only_constitution else FILE_TOOLS
    return {"matcher": "|".join(matcher),
            "hooks": [{"type": "command", "command": command, "timeout": HOOK_TIMEOUT}]}


def on() -> bool:
    """Is the wall up on this machine? Off unless its settings say "code_wall": {"on": true}
. The open edition walls nothing for anyone who did not ask: its agents keep their
    shells and every folder. A machine whose agents run beside code they must not reach asks.
    A setting that cannot be read is off -- and so is everything below, which is why the
    four doors (settings, tools, engine_allowed, grant_allowed) all ask it, never a caller."""
    try:
        import settings as app_settings
        return app_settings.section(SECTION, {"on": False}).get("on") is True
    except Exception:
        return False


def settings(minion_id: str) -> dict:
    """What a session's --settings must carry: the code wall for a non-keeper, the constitution's
    for anyone who is not its writer. Empty only for a keeper who also writes the constitution,
    and for everyone when the wall is off."""
    if not on():
        return {}
    writes = constitution_writer(minion_id)
    if keeper(minion_id):
        if writes:
            return {}
        return {"permissions": {"deny": constitution_deny_rules()},
                "hooks": {"PreToolUse": [hook_entry(minion_id, only_constitution=True)]}}
    deny = deny_rules() + ([] if writes else constitution_deny_rules())
    return {"permissions": {"deny": deny},
            "hooks": {"PreToolUse": [hook_entry(minion_id, writes_constitution=writes)]}}


def merge(ours: dict, theirs: dict) -> dict:
    """Two --settings into one: the engine reads a single --settings, so the action gate's hooks and
    the wall's must travel together. Lists are joined; nothing of either side is dropped."""
    out = json.loads(json.dumps(theirs))
    for key, value in ours.items():
        if isinstance(value, dict):
            out[key] = merge(value, out.get(key) or {})
        elif isinstance(value, list):
            out[key] = list(out.get(key) or []) + [v for v in value if v not in (out.get(key) or [])]
        else:
            out[key] = value
    return out


def tools(minion_id: str, offered: list[str]) -> list[str]:
    """The built-in tools a session may have: no shell for anyone but a keeper -- layer 1."""
    if not on() or keeper(minion_id):
        return list(offered)
    return [t for t in offered if t.split("(", 1)[0].strip() not in SHELLS]


def engine_allowed(minion_id: str, engine: str) -> bool:
    return not on() or keeper(minion_id) or engine in WALLED_ENGINES


def grant_allowed(minion_id: str, tool: str, message: str = "") -> bool:
    """May a permission card grant this? Never a shell to a non-keeper, never anything the wall
    itself refused, never a request that names a protected place."""
    if not on() or keeper(minion_id):
        return True
    if str(tool).split("(", 1)[0].strip() in SHELLS:
        return False
    return not walled_text(message)


def walled_text(text: str) -> bool:
    """Does a denial message name a protected place, or come from the wall itself?"""
    text = str(text or "")
    if MARK in text:
        return True
    low = os.path.normcase(text.replace("/", "\\"))
    if "\\\\?\\" in low or low.startswith("\\\\") or " \\\\" in low:
        return True
    for root in roots():
        if os.path.normcase(os.path.normpath(str(root))) in low:
            return True
    return False


# ---- the hook's judgement (layer 3), kept here so it is tested with the rest ----

_WILD = set("*?[{")


def _static_prefix(pattern: str) -> str:
    """The part of a glob before its first wildcard, cut back to a whole folder."""
    parts = PureWindowsPath(pattern.replace("/", "\\")).parts
    kept = []
    for part in parts:
        if any(ch in _WILD for ch in part):
            break
        kept.append(part)
    return str(PureWindowsPath(*kept)) if kept else ""


def _device(raw: str) -> bool:
    r"""A UNC or device path (\\server\share, \\?\C:\..., \\.\...): the deny rules were measured not
    to catch these (experiments/code_wall_probe --bypass), so the hook refuses them outright rather
    than trust that a resolved form lands inside a root."""
    text = str(raw or "").strip().replace("/", "\\")
    # Any leading backslash is refused, not only a double one: `\?\C:\...` and `\\?\C:\...` are both
    # spellings a model may produce, and a path with no drive is never one of the minions' folders.
    return text.startswith("\\") or "\\?\\" in text or "\\.\\" in text or "$\\" in text


def _names_a_root(raw: str) -> bool:
    """Does the text name a protected place, however it is spelled? The root without its drive
    (`\\dev\\groo`) is looked for in the lower-cased text -- a second net under _key, for the
    spellings resolution does not map back (an admin share, a device path)."""
    low = os.path.normcase(str(raw or "").replace("/", "\\"))
    for root in roots():
        tail = os.path.normcase(os.path.splitdrive(os.path.normpath(str(root)))[1]).rstrip("\\")
        if tail and (low.endswith(tail) or tail + "\\" in low):
            return True
    return False


def _resolved_roots() -> list[str]:
    return [_key(r) for r in roots()]


def _absolute(raw: str, cwd: str | None) -> str:
    """A relative path is the session's, not the hook process's: joined to the event's cwd."""
    text = str(raw)
    if cwd and not os.path.isabs(text):
        return os.path.join(cwd, text)
    return text


def _bare_name(raw: str) -> str:
    r"""A file name as Windows will open it: no stream (`CLAUDE.md::$DATA`), no trailing dots or
    spaces (`CLAUDE.md. ` is CLAUDE.md), lower case."""
    name = PureWindowsPath(str(raw).replace("/", "\\")).name
    return os.path.normcase(name.split(":", 1)[0].rstrip(". "))


def _writes_constitution(tool_input: dict, cwd: str | None) -> bool:
    """Does this write land on the vault's CLAUDE.md or AGENTS.md, however it is spelled? Checked on
    the name as given and on the name the path resolves to (a short name `CLAUDE~1.MD`, a link). A
    device or UNC path of that name, or any of that name when the vault cannot be found, is refused
    rather than traced."""
    names = {os.path.normcase(n) for n in CONSTITUTION}
    files = constitution_files()
    places = {_key(f) for f in files}
    tops = {_key(f.parent) for f in files}
    for raw in (tool_input.get("file_path"), tool_input.get("notebook_path")):
        if not raw:
            continue
        full = _absolute(str(raw).strip(), cwd)
        key = _key(full)
        named = _bare_name(raw) in names or _bare_name(key) in names
        if key in places:
            return True
        if named and (not files or _device(raw) or _key(os.path.dirname(full)) in tops
                      or os.path.dirname(key) in tops):
            return True
    return False


def refuses(minion_id: str, tool: str, tool_input: dict, cwd: str | None = None, *,
            writes_constitution: bool | None = None, code: bool = True) -> str | None:
    """Layer 3, the hook's judgement. A reason if this call must be refused, else None. Fails CLOSED:
    anything it cannot make sense of for a non-keeper is refused, because a wall that opens on a
    surprise is not a wall. A keeper is never refused the code -- but the constitution is
    refused to everyone who is not its writer. `code=False` is the constitution check alone (a
    keeper's session); `writes_constitution` is what the panel told the hook, else the setting."""
    name = str(tool or "").split("(", 1)[0].strip()
    if writes_constitution is None:
        writes_constitution = constitution_writer(minion_id)
    if not writes_constitution and name in WRITE_TOOLS and _writes_constitution(tool_input, cwd):
        return CONSTITUTION_REASON
    if not code or keeper(minion_id):
        return None
    if name in SHELLS:                       # should never reach a non-keeper, but never allow it
        return REASON
    if name not in FILE_TOOLS:
        return None
    walls = _resolved_roots()
    code = [_key(r) for r in code_roots()]
    search = name in ("Glob", "Grep")

    # Every path this call names -- the file it edits, or the folder a search runs in.
    raws = [tool_input.get("file_path"), tool_input.get("notebook_path"), tool_input.get("path")]
    for raw in raws:
        if not raw:
            continue
        if _device(raw) or _names_a_root(raw):
            return REASON
        key = _key(_absolute(raw, cwd))
        if any(_under(key, w) for w in walls):
            return REASON
        # A search that starts above the code walks down into it (Grep over C:\dev, Glob from C:\).
        if search and any(_under(c, key) for c in code):
            return REASON
    if search and not tool_input.get("path") and cwd:
        here = _key(cwd)
        if any(_under(here, w) for w in walls) or any(_under(c, here) for c in code):
            return REASON

    # A search's pattern can reach up on its own (Grep/Glob "C:/dev/groo/**"). Judge the
    # part before the first wildcard; an empty prefix with no path given means "here", which is fine.
    pattern = tool_input.get("pattern") if name in ("Glob", "Grep") else None
    if pattern:
        if _device(pattern) or _names_a_root(pattern):
            return REASON
        prefix = _static_prefix(pattern)
        if prefix:
            base = tool_input.get("path") or cwd
            key = _key(_absolute(prefix, base))
            if any(_under(key, w) for w in walls) or any(_under(c, key) for c in code):
                return REASON
    return None


def _event_paths(event: dict) -> dict:
    return event.get("tool_input") or {}


def refusal(reason: str = REASON) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def judge_event(event: dict, minion_id: str, *, writes_constitution: bool = False,
                code: bool = True) -> dict:
    """The PreToolUse hook's whole answer, from the event on its stdin.

    It refuses or says nothing -- never "allow". A hook's "allow" is a grant of its own, not "the wall
    has no objection": it was answered for every path the wall did not refuse, a write
    to the vault's constitution included, where the engine's own permission check should have run and
    the panel should have asked. Silence leaves that check where it was."""
    reason = refuses(minion_id, event.get("tool_name", ""), _event_paths(event), event.get("cwd"),
                     writes_constitution=writes_constitution, code=code)
    return refusal(reason) if reason else {}
