r"""What a tool call looks like in the notebook: its name as the panel knows it, and what to draw.

WHY: the panel matches the experience of Claude Code and Codex. Both show the change an edit made
and the task list the agent keeps; a file's name alone throws the rest away.

ONE NAME PER HAND. A locked session calls the broker's tools (`mcp__vault__edit_file` from Claude,
`mcp_tool_call` + `edit_file` from Codex); an open one calls Claude's own (`Edit`). They are the same
hand, so they reach the notebook under the same name -- the one the notebook already reads in Arabic.
A tool name like `mcp__vault__read_file` on their screen was also a line of how the system is built,
which the product never shows.

WHAT A VIEW CARRIES. The text of a change, a written file, or a task list, and a file's NAME -- never
its path. Bounded, because it is kept in the conversation on disk and sent to the page.

Pure: no disk, no clock. Every driver calls the same functions.
"""
from __future__ import annotations

import re
from pathlib import PurePath

#: The broker's tools, by the name the notebook already knows for the same hand.
BROKER_AS = {"list_files": "Glob", "read_file": "Read", "write_file": "Write", "edit_file": "Edit",
             "search_files": "Grep", "view_image": "Read", "update_tasks": "TodoWrite", "use_skill": "Skill"}
BROKER_PREFIX = "mcp__vault__"

#: How much of one text a view keeps. A change bigger than this is shown cut, and says so.
TEXT_CAP = 6000
TASKS_CAP = 50
HUNKS_CAP = 10


def permission_detail(params: dict | None) -> str:
    """Bounded, path-screened action supplied by the engine; absent input stays unknown."""
    if not isinstance(params, dict) or not params:
        return ""
    import json
    text = json.dumps(params, ensure_ascii=False, indent=2)
    text = re.sub(r'(?i)((?:api[_-]?key|token|password|secret|authorization)["\s:=]+)[^"\s,}]+', r'\1[redacted]', text)
    text = re.sub(r'(?i)bearer\s+[a-z0-9._~+/=-]+', 'Bearer [redacted]', text)
    text = re.sub(r'\bsk-[A-Za-z0-9_-]{12,}', '[redacted]', text)
    text = bare_paths(text)
    return text if len(text) <= TEXT_CAP else text[:TEXT_CAP] + "\n[…]"


def canonical(tool: str) -> str:
    """The panel's name for a tool: the broker's tools as the built-in they stand for."""
    tool = str(tool or "")
    if tool.startswith(BROKER_PREFIX):
        return BROKER_AS.get(tool[len(BROKER_PREFIX):], tool)
    return tool


def _cap(text: object) -> tuple[str, bool]:
    text = text if isinstance(text, str) else ""
    return (text[:TEXT_CAP], len(text) > TEXT_CAP)


def _name(params: dict) -> str:
    target = params.get("file_path") or params.get("path") or ""
    return PurePath(str(target).replace("\\", "/")).name if target else ""


# An absolute path inside a line of text: a drive (C:\ or C:/), a share (\\host\), or a POSIX root
# with at least one folder under it (/c/Users/..., /home/...). Never after a letter, a dot, a colon
# or a slash, so a URL's //host/a and a relative dir/file are left alone. A quoted one may hold
# spaces, so it is matched whole, quotes and all, first.
_QUOTED_PATH = re.compile(r"""(["'])((?:[A-Za-z]:[\\/]|\\\\|/)[^"'\r\n]*)\1""")
_BARE_PATH = re.compile(r"""(?<![\w.:/\\-])(?:[A-Za-z]:[\\/]|\\\\[^\\\s]+\\|/(?=[^\s/]+/))[^\s"'<>|;&]*""")
# An unquoted Windows path with a space in a folder's name
# stops at the space and would leave its tail on the screen. A word after one space
# that goes straight on with the same separator is read as more of the same path.
_MORE_OF_IT = re.compile(r""" ([^\s"'<>|;&\\/]+)([\\/])[^\s"'<>|;&]*""")


def _last(path: str) -> str:
    return PurePath(path.replace("\\", "/").rstrip("/")).name or "…"


def _bare(text: str) -> str:
    out, at = [], 0
    for m in _BARE_PATH.finditer(text):
        end, path = m.end(), m.group(0)
        if not path.startswith("/"):
            sep = "\\" if "\\" in path else "/"
            while (more := _MORE_OF_IT.match(text, end)) and more.group(2) == sep:
                end = more.end()
        out += [text[at:m.start()], _last(text[m.start():end])]
        at = end
    out.append(text[at:])
    return "".join(out)


def bare_paths(text: str) -> str:
    """Every absolute path in a line cut to its last part.

    For the lines that say what a tool is doing -- a command, mostly. `cd "C:\\Users\\<name>\\dev"`
    becomes `cd "dev"`: still says where, without the machine's layout or the user's name."""
    text = _QUOTED_PATH.sub(lambda m: m.group(1) + _last(m.group(2)) + m.group(1), str(text or ""))
    return _bare(text)


# A whole Markdown link, as ui/markdown.js reads one: its label is drawn, its target never is -- the
# notebook opens it itself -- so the target reaches the page whole. Only a whole link: a bare
# `]` is not one, and the page draws it as it stands.
_LINK = re.compile(r"\[([^\]\r\n]+)\]\(([^)\r\n]+)\)")


def _outside_fences(text: str) -> str:
    out, at = [], 0
    for link in _LINK.finditer(text):
        out += [bare_paths(text[at:link.start()]),
                "[" + bare_paths(link.group(1)) + "](" + link.group(2) + ")"]
        at = link.end()
    out.append(bare_paths(text[at:]))
    return "".join(out)


def screen_text(text: str) -> str:
    """A minion's reply as the screen and the voice may carry it: every absolute path cut to its last
    part, the targets of its links left whole.

    Asked for the constitution, a minion can quote a line of it naming the program's folder, and
    the folder would be on the screen. What a model has read it can say; what reaches the screen is ours.

    Inside a ``` block the page draws every character, a link's target too, so nothing is kept
    there. A fence opens and closes on a line that starts with ```, as the page reads it."""
    blocks, part, fenced = [], [], False
    for line in str(text or "").split("\n"):
        if line.strip().startswith("```"):
            blocks.append((fenced, part))
            blocks.append((None, [line]))
            part, fenced = [], not fenced
        else:
            part.append(line)
    blocks.append((fenced, part))
    out = []
    for fenced, lines in blocks:
        if not lines and fenced is not None:
            continue
        body = "\n".join(lines)
        out.append(_outside_fences(body) if fenced is False else bare_paths(body))
    return "\n".join(out)


def _tasks(items: object, text_key: str, done: callable) -> dict | None:
    if not isinstance(items, list):
        return None
    out = []
    for item in items[:TASKS_CAP]:
        if not isinstance(item, dict):
            continue
        text = item.get(text_key)
        if isinstance(text, str) and text.strip():
            out.append({"text": text.strip()[:300], "state": done(item)})
    return {"type": "tasks", "items": out} if out else None


def _claude_state(item: dict) -> str:
    state = item.get("status")
    return state if state in ("pending", "in_progress", "completed") else "pending"


def view(tool: str, params: dict) -> dict | None:
    """What to draw for one call, by its canonical name, or None when a line says it all."""
    if not isinstance(params, dict):
        return None
    if tool == "Edit":
        old, cut_old = _cap(params.get("old_string"))
        new, cut_new = _cap(params.get("new_string"))
        if not (old or new):
            return None
        return {"type": "diff", "file": _name(params), "hunks": [{"old": old, "new": new}],
                "cut": cut_old or cut_new}
    if tool == "MultiEdit":
        hunks, cut = [], False
        for edit in (params.get("edits") or [])[:HUNKS_CAP]:
            if isinstance(edit, dict):
                old, c1 = _cap(edit.get("old_string"))
                new, c2 = _cap(edit.get("new_string"))
                hunks.append({"old": old, "new": new})
                cut = cut or c1 or c2
        return {"type": "diff", "file": _name(params), "hunks": hunks, "cut": cut} if hunks else None
    if tool == "Write":
        text, cut = _cap(params.get("content"))
        return {"type": "write", "file": _name(params), "text": text, "cut": cut,
                "lines": len(str(params.get("content") or "").splitlines())}
    if tool == "TodoWrite":
        # Claude's own and the broker's: both {content, status}.
        return _tasks(params.get("todos", params.get("tasks")), "content", _claude_state)
    return None


def detail(tool: str, params: dict, shown: dict | None) -> str:
    """The short line for a broker call from an engine whose own describe does not know its
    arguments (Codex). A file's name, a search's words, or how far a task list is along."""
    if tool == "Grep":
        return str(params.get("pattern") or "")[:70]
    if tool == "Skill":
        return str(params.get("name") or "")[:70]
    return _name(params) or (_name({"path": params.get("folder")}) if params.get("folder") else "") \
        or detail_for_tasks(shown)


def detail_for_tasks(v: dict | None) -> str:
    """The one line under a task list: how far along it is."""
    if not v or v.get("type") != "tasks":
        return ""
    items = v["items"]
    return f"{sum(1 for i in items if i['state'] == 'completed')}/{len(items)}"


def codex(item: dict) -> tuple[str, dict, dict | None] | None:
    """A Codex item as (canonical tool, params, view), for the items that are a hand the notebook
    knows. None leaves the item to the driver's own naming."""
    kind = item.get("type")
    if kind == "mcp_tool_call" and item.get("server") == "vault":
        name = BROKER_AS.get(str(item.get("tool") or ""))
        params = item.get("arguments") if isinstance(item.get("arguments"), dict) else {}
        if name:
            return name, params, view(name, params)
    if kind == "todo_list":
        v = _tasks(item.get("items"), "text",
                   lambda i: "completed" if i.get("completed") else "pending")
        return "TodoWrite", {}, v
    return None
