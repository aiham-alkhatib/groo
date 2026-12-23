"""Claude Code: the driver the panel was built around.

Everything here was in bridge.py and is unchanged in behaviour -- the command
it builds and the events it makes are pinned by tests/test_bridge.py, which was
written before this file existed for exactly that reason. Moving code is the
one kind of change where "it does the same thing" is the whole requirement.

What is new is only that it now says what it is: a driver, with the same shape
as the one next to it.
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import settings as app_settings
import code_wall
import i18n
import tool_views

# Where the installer puts its own builds on Windows.
NATIVE_HOME = pathlib.Path.home() / ".local" / "bin" / "claude-versions"

#: The two ways this machine can start Claude. `cli` is how the panel was built: we start
#: claude.exe ourselves. `sdk` (sdk_worker.py): the Agent SDK starts it.
TRANSPORTS = ("cli", "sdk")

#: What a machine that says nothing gets. `sdk`: the live cycle passed, and it is the only way
#: the program may ship to someone else. `cli` stays for a machine that asks for it by name.
DEFAULT_TRANSPORT = "sdk"

#: The worker the SDK runs inside. Beside the server, not in drivers/, because it is a program the
#: bridge starts, not a module it imports.
WORKER = Path(__file__).resolve().parent.parent / "sdk_worker.py"


class NotFound(RuntimeError):
    """The tool is not on this machine. Raised late, with a sentence to show."""


def transport() -> str:
    """Which way this machine starts Claude -- settings.json `drivers.claude.transport`.

    Nothing, or a word it does not know, is DEFAULT_TRANSPORT -- both paths are measured now, and
    the default is the one the program is allowed to ship on.
    """
    told = (app_settings.section("drivers").get("claude") or {}).get("transport")
    told = str(told or "").strip().lower()
    return told if told in TRANSPORTS else DEFAULT_TRANSPORT


def _worker() -> list[str]:
    """The command prefix that starts Claude through the Agent SDK.

    `-I`, isolated mode: no PYTHON* variable and no folder of ours on the import path decides what
    the worker imports -- it needs the SDK and nothing of the panel's. The console interpreter
    rather than pythonw: the worker's whole job is its stdin and stdout.
    """
    if importlib.util.find_spec("claude_agent_sdk") is None or not WORKER.is_file():
        raise NotFound(i18n.t("server.driver.no-sdk"))
    here = Path(sys.executable)
    console = here.with_name("python.exe")
    return [str(console if console.is_file() else here), "-I", str(WORKER)]


def _version_key(path: pathlib.Path) -> tuple:
    parts = []
    for chunk in path.name.split("."):
        parts.append(int(chunk) if chunk.isdigit() else 0)
    return tuple(parts)


def find() -> list[str]:
    """The command prefix that launches Claude Code.

    CLAUDE_BIN overrides everything -- one env var beats editing code when an
    install moves. Except the SDK: when this machine is set to it, the SDK's own bundled engine is
    the one that runs, and every caller of this function goes through it together.
    """
    if transport() == "sdk":
        return _worker()
    return cli()


def cli() -> list[str]:
    """The official Claude Code command itself, whatever transport turns run on.

    For what only the CLI does -- `claude auth login|status` for the Accounts page. The
    SDK worker runs turns; it has no login of its own, and the login the CLI saves is the one the
    SDK's bundled engine reads.
    """
    override = os.environ.get("CLAUDE_BIN")
    if override and pathlib.Path(override).exists():
        return [override]

    if NATIVE_HOME.is_dir():
        builds = [d for d in NATIVE_HOME.iterdir() if (d / "claude.exe").is_file()]
        if builds:
            newest = max(builds, key=_version_key)
            return [str(newest / "claude.exe")]

    found = shutil.which("claude")
    if not found:
        raise NotFound(
            i18n.t("server.driver.no-claude"))
    if pathlib.Path(found).suffix.lower() in (".cmd", ".bat"):
        # The npm shim only forwards %* to the real executable next to it.
        # Going through cmd cuts every argument at the first newline and drops
        # everything after it -- the note is two lines, so every turn lost its
        # session id, its directories and its tools. Skip the shim.
        native = (pathlib.Path(found).parent / "node_modules" / "@anthropic-ai"
                  / "claude-code" / "bin" / "claude.exe")
        if native.is_file():
            return [str(native)]
        return ["cmd", "/c", found]
    return [found]


# The CLI's own tools a minion can reach from the panel. The CLI offers about thirty by default --
# worktrees, cron jobs, notifications, publishing a page to the web -- and every one of them is
# described again at the start of every session. Measured on a turn that only says
# hello: 35.5k tokens with all of them, 29.6k with these. Tools this list leaves out come back
# for a minion that has them in allowed_tools, or once the user grants one (Task, for the coding minion).
PANEL_TOOLS = ("Bash", "PowerShell", "Read", "Write", "Edit", "Glob", "Grep",
               "Skill", "WebFetch", "WebSearch")


def available_tools(granted: list[str]) -> list[str]:
    """PANEL_TOOLS plus the built-in tools named in `granted`.

    A grant can be a pattern (`Bash(git:*)`) -- the tool is the part before the bracket. A
    connector's tools (`mcp__...`) are not built in and --tools does not touch them. The order
    is fixed, because the list sits at the head of what is sent and a list that changes order
    breaks the cache as surely as one that changes content."""
    names = [g.split("(", 1)[0].strip() for g in granted]
    extra = [n for n in names if n and not n.startswith("mcp__") and n not in PANEL_TOOLS]
    return list(PANEL_TOOLS) + sorted(dict.fromkeys(extra))


def merge_settings(ours: dict, theirs: dict) -> dict:
    """Two --settings into one. Lists are joined; nothing of either side is dropped."""
    import json
    out = json.loads(json.dumps(theirs))
    for key, value in ours.items():
        if isinstance(value, dict):
            out[key] = merge_settings(value, out.get(key) or {})
        elif isinstance(value, list):
            out[key] = list(out.get(key) or []) + [v for v in value if v not in (out.get(key) or [])]
        else:
            out[key] = value
    return out


def one_settings(cmd: list[str]) -> list[str]:
    """Every --settings in `cmd` folded into one, at the end (the action gate's and any other).

    The engine reads a single --settings (sdk_worker takes the first), so two would silently drop
    one of them. A command with one or none is returned as it came."""
    if cmd.count("--settings") < 2:
        return cmd
    import json
    out, merged, i = [], {}, 0
    while i < len(cmd):
        if cmd[i] == "--settings" and i + 1 < len(cmd):
            merged = merge_settings(merged, json.loads(cmd[i + 1]))
            i += 2
            continue
        out.append(cmd[i])
        i += 1
    return out + ["--settings", json.dumps(merged, separators=(",", ":"), ensure_ascii=False)]


# Where the CLI keeps each conversation, one folder per working directory.
TRANSCRIPTS = pathlib.Path.home() / ".claude" / "projects"


def _sent(line: str) -> int:
    """Tokens one transcript line says were sent to the model, or 0."""
    import json
    try:
        event = json.loads(line)
    except ValueError:
        return 0                        # a line cut by the read window
    message = event.get("message") if event.get("type") == "assistant" else None
    usage = (message or {}).get("usage") or {}
    return sum(int(usage.get(key) or 0) for key in
               ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))


def context_tokens(session_id: str, *, window: int = 512 * 1024) -> tuple[int, int] | None:
    """How big this conversation started and how big it is now: what the
    first call and the last call sent the model.

    Read off the CLI's own transcript on disk -- no request, nothing spent.
    Every turn sends all of it again, so the last one is the size of the next
    turn before it is asked. The first one is the floor no new conversation
    gets under -- the CLI's instructions, tools and the vault's CLAUDE.md,
    45-65k depending on the minion (measured) -- which is why growth,
    not size, is what a cap can act on. None when there is no call in it.
    """
    found = next(TRANSCRIPTS.glob(f"*/{session_id}.jsonl"), None) if session_id else None
    if found is None:
        return None
    try:
        with found.open("rb") as handle:
            head = handle.read(window).decode("utf-8", errors="replace").splitlines()
            size = handle.seek(0, 2)
            handle.seek(max(0, size - window))
            tail = handle.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None
    first = next((n for n in map(_sent, head) if n), 0)
    last = next((n for n in map(_sent, reversed(tail)) if n), 0)
    return (first, last) if first and last else None


def through_cmd(prefix: list[str]) -> bool:
    """True when the launcher is cmd, which ends an argument at a newline."""
    return bool(prefix) and pathlib.Path(prefix[0]).name.lower() in ("cmd", "cmd.exe")


def describe(tool: str, params: dict) -> str:
    """One short line about what a tool call is touching. Enough to follow
    along; never the contents of anything."""
    target = params.get("file_path") or params.get("path") or params.get("pattern")
    if tool == "Bash":
        # A command is full of paths; the line keeps where, not the machine's layout.
        return tool_views.bare_paths(str(params.get("description") or params.get("command", "")))[:70]
    if tool == "Skill":
        # Claude's own tool says `skill`, the broker's says `name`: one line either way.
        return str(params.get("skill") or params.get("name") or "")[:70]
    if target:
        return Path(str(target)).name
    if tool in ("WebFetch", "WebSearch"):
        return str(params.get("url") or params.get("query", ""))[:70]
    return ""


RESULT_HEAD, RESULT_TAIL = 1200, 2800
_ANSI = None


def result_text(content) -> str:
    """What a tool gave back, for the work page: the text of it, colour codes out, the start and the end kept when it is long -- a build log's last
    lines are the ones that say whether it worked. Pictures are not text and are left out."""
    global _ANSI
    if _ANSI is None:
        import re
        _ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\r(?!\n)")
    if isinstance(content, list):
        content = "\n".join(str(b.get("text") or "") for b in content
                            if isinstance(b, dict) and b.get("type") == "text")
    text = _ANSI.sub("", str(content or "")).rstrip()
    if len(text) <= RESULT_HEAD + RESULT_TAIL:
        return text
    cut = len(text) - RESULT_HEAD - RESULT_TAIL
    return f"{text[:RESULT_HEAD]}\n… {cut} …\n{text[-RESULT_TAIL:]}"


@dataclass
class ClaudeCode:
    name: str = "claude"
    label: str = "Claude Code"
    # The session id is ours from the first turn, so every following turn
    # resumes exactly this conversation -- never "the most recent one", which
    # is how you end up talking to a brother by accident.
    assigns_session: bool = True
    # It takes the prompt on stdin, so the process can be started while the user
    # is still speaking. Measured at 2.40 s of the user's wait; see MinionSession.warm.
    can_warm: bool = True
    # A cold turn writes the words on stdin too, never on the command line:
    # what the user says has newlines, quotes and percent signs, and argv is the
    # one place any of them can be cut or read as something else.
    prompt_on_stdin: bool = True
    # /compact works headless: measured on Haiku, 24.5k -> 0.5k of
    # messages, and the session still knew what it was told before.
    can_compact: bool = True

    def env(self) -> dict[str, str]:
        """The connectors of the user's claude.ai account stay out of the panel.

        Without this every minion session loaded them: about 16k tokens a
        session, and the account's mail within reach of every minion without
        anyone asking for it. They come back, per minion and
        on purpose, with the Connectors page. Measured the session's own
        server list goes from four claude.ai servers to none; anything the user adds
        themselves is untouched.

        And the engine's auto memory stays off: an agent asked to remember
        kept it there -- outside its folder, never shown in the panel, never cleared with the agent. What it
        keeps of the user goes to its profile (profile_memory.py), from the user's own words only. The
        switch is the one the brokered sessions have set (brokered.IMPOSED)."""
        return {"ENABLE_CLAUDEAI_MCP_SERVERS": "false", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}

    def installed(self) -> bool:
        try:
            return bool(find())
        except NotFound:
            return False

    def command(self, session, prompt: str | None, note: str | None = None,
                extra_tools: list[str] | None = None) -> list[str]:
        # The words always arrive on stdin, known yet or not, so the command
        # is identical either way: a warm process is the same process, started
        # earlier. `prompt` stays in the signature because the other drivers
        # still put it on the command line.
        minion = session.minion
        prefix = find()
        cmd = [*prefix, "-p", "--input-format", "stream-json",
               "--output-format", "stream-json", "--verbose",
               # The reply as it is written, so the voice can start on the
               # first sentence instead of waiting for the last (hub._Voice).
               "--include-partial-messages"]
        if minion.model:
            cmd += ["--model", minion.model]
        # A word from a closed list (model_choices.EFFORTS), so nothing the shim could cut.
        if getattr(minion, "effort", ""):
            cmd += ["--effort", minion.effort]
        if note:
            # A system note rather than text appended to the message, so the
            # minion is never asked to answer something the user did not say.
            # Only if the shim could not be skipped: one line, so cmd cannot
            # cut the flags that come after it.
            if through_cmd(prefix):
                note = " ".join(note.split("\n"))
            cmd += ["--append-system-prompt", note]

        # First turn opens the session under an id we chose; later turns resume
        # it. Same id either way -- only the flag changes.
        cmd += (["--resume", session.session_id] if session.started
                else ["--session-id", session.session_id])

        for directory in minion.add_dirs:
            if Path(directory).exists():
                cmd += ["--add-dir", directory]

        # The connectors given to this minion on the Connectors page, and no one else's.
        # Their tools are not in the allowed list, so each call is asked about first.
        mcp = getattr(session, "mcp_flags", None)
        if callable(mcp):
            cmd += mcp("claude")

        # The wall around the code, when this machine has it up (code_wall.on): no shell
        # for anyone but a keeper -- not offered, so no card can grant it -- and the file tools
        # denied the code. Off, both calls hand the tools back as they came and add nothing.
        who = getattr(minion, "id", "")
        tools = code_wall.tools(who, list(minion.allowed_tools) + list(extra_tools or []))
        cmd += ["--tools", *code_wall.tools(who, available_tools(tools))]
        if tools:
            cmd += ["--allowedTools", *dict.fromkeys(tools)]
        wall = code_wall.settings(who)
        if wall:
            import json
            cmd += ["--settings", json.dumps(wall, separators=(",", ":"), ensure_ascii=False)]
        return one_settings(cmd)

    def feed(self, prompt: str, pictures=()) -> str:
        """What to write on a warm process's stdin to start the turn. Pictures, when a turn has any,
        go ahead of the words in the same line, as the engine's own image blocks."""
        import base64
        import json
        images = [{"type": "image", "source": {"type": "base64", "media_type": p.media_type,
                                               "data": base64.b64encode(p.data).decode("ascii")}}
                  for p in pictures]
        message = {"type": "user", "message": {"role": "user",
                   "content": [*images, {"type": "text", "text": prompt}]}}
        return json.dumps(message, ensure_ascii=False) + "\n"

    def context_tokens(self, session_id: str) -> tuple[int, int] | None:
        return context_tokens(session_id)

    def stdin(self, prompt: str, note: str | None = None, pictures=()) -> str:
        """What a cold turn writes on stdin: the same as a warm one. The note
        is on the command line already."""
        return self.feed(prompt, pictures)

    def translate(self, event: dict, session) -> Iterator[dict]:
        """One event out of the CLI, as the panel's own."""
        kind = event.get("type")

        if kind == "stream_event":
            # Only the minion's own words: a subagent's carry the tool call
            # they belong to, and thinking is not text.
            delta = (event.get("event") or {}).get("delta") or {}
            if (delta.get("type") == "text_delta" and delta.get("text")
                    and not event.get("parent_tool_use_id")):
                yield {"kind": "partial", "text": delta["text"]}
            return

        if kind == "system":
            subtype = event.get("subtype")
            if subtype == "compact_boundary":
                # /compact finished: how big it was, and how big it is now.
                meta = event.get("compact_metadata") or {}
                yield {"kind": "compacted", "pre": meta.get("pre_tokens") or 0,
                       "post": meta.get("post_tokens") or 0}
                return
            if subtype == "init":
                session.started = True
                # The session says which model it opened on. That is the only
                # honest answer to "what is the default" -- nothing is set in
                # settings.json, so the default is whatever the CLI chose, and
                # asking it is better than naming a model in our own list and
                # hoping.
                yield {"kind": "ready", "model": event.get("model") or ""}
            elif subtype == "task_summary" and event.get("detail"):
                yield {"kind": "activity", "detail": event["detail"]}
            elif subtype == "permission_denied":
                params = event.get("tool_input") or event.get("input")
                if not isinstance(params, dict):
                    params = getattr(session, "permission_inputs", {}).get(event.get("tool_use_id"))
                yield {"kind": "permission", "tool": event.get("tool_name", ""),
                       "message": event.get("message", ""),
                       "detail": tool_views.permission_detail(params)}
            elif (subtype == "post_turn_summary"
                  and event.get("status_category") == "blocked"):
                yield {"kind": "activity", "detail": i18n.t("server.driver.needs-permission")}

        elif kind == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "text" and block.get("text", "").strip():
                    yield {"kind": "text", "text": block["text"]}
                elif block.get("type") == "tool_use":
                    # The broker's tools under the name of the hand they stand for, and what the
                    # notebook draws for it -- a diff, a written file, a task list (tool_views).
                    name = tool_views.canonical(block.get("name", ""))
                    params = block.get("input") or {}
                    if block.get("id"):
                        pending = getattr(session, "permission_inputs", {})
                        pending[block["id"]] = params
                        session.permission_inputs = dict(list(pending.items())[-100:])
                    shown = tool_views.view(name, params)
                    step = {"kind": "tool", "tool": name,
                            "detail": describe(name, params) or tool_views.detail_for_tasks(shown)}
                    if shown:
                        step["view"] = shown
                    if block.get("id") and not event.get("parent_tool_use_id"):
                        # Ties the step to what comes back for it (the "user" event below).
                        step["use"] = block["id"]
                    yield step

        elif kind == "user":
            # The engine hands each tool's result back as a user message. Only the minion's own: a
            # subagent's steps never reached the notebook, so their results have nothing to join.
            if event.get("parent_tool_use_id"):
                return
            content = (event.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("tool_use_id"):
                    yield {"kind": "tool_result", "use": block["tool_use_id"],
                           "ok": not block.get("is_error"), "out": result_text(block.get("content"))}

        elif kind == "rate_limit_event":
            # Everything it says, not the three fields we happened to need
            # first. The CLI's own display shows a percentage and a reset time
            # per window, so those numbers exist -- and a reader that keeps
            # only what it already knows about can never discover the rest.
            # `fields` records what arrived, so the log answers "what else is
            # in here" without guessing.
            info = event.get("rate_limit_info") or {}
            yield {"kind": "limit",
                   "info": info,
                   "status": info.get("status"),
                   "resets_at": info.get("resetsAt"),
                   "window": info.get("rateLimitType"),
                   "fields": sorted(info)}

        elif kind == "result":
            if event.get("is_error") or event.get("subtype") != "success":
                yield {"kind": "failed",
                       "message": str(event.get("result") or event.get("subtype"))}
            # What the turn cost. This event was read for errors and thrown
            # away, and it is the only place the CLI says how many tokens went
            # in and came back.
            #
            # `fields` rides along because the shape of `usage` is the CLI's
            # business and it changes between versions: recording the keys
            # means the next time it moves, the log says so instead of the
            # number quietly going blank.
            usage = event.get("usage") or {}
            yield {"kind": "usage",
                   "usage": usage,
                   "cost": event.get("total_cost_usd"),
                   "fields": sorted(usage)}


DRIVER = ClaudeCode()
