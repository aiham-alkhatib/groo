"""OpenAI's Codex CLI, as a second way for a minion to think.

Written against the tool itself rather than against its documentation: every
flag below came out of `codex exec --help`, and every event
name below was captured from a real turn (codex-cli 0.153.4). The documentation
pages for non-interactive mode were incomplete when this was written, and a
driver guessed from prose is a driver that fails in front of the person using
it.

WHAT A TURN LOOKS LIKE, VERBATIM

    {"type":"thread.started","thread_id":"01a082a8-2160-7341-9f3f-a201af36de93"}
    {"type":"turn.started"}
    {"type":"item.completed","item":{"id":"item_0","type":"agent_message",
                                     "text":"Damascus"}}
    {"type":"turn.completed","usage":{"input_tokens":14948,
        "cached_input_tokens":11008,"cache_write_input_tokens":0,
        "output_tokens":6,"reasoning_output_tokens":0}}

and when it goes wrong:

    {"type":"turn.failed","error":{"message":"…"}}
    {"type":"item.completed","item":{"type":"error","message":"…"}}

TWO THINGS THAT ARE NOT LIKE CLAUDE, AND MATTER

THE SESSION ID IS NOT OURS. Claude takes an id we invent; Codex mints a thread
id and announces it in `thread.started`. So this driver LEARNS the id and the
runner writes it down -- `assigns_session` is False, and the panel stores ids
per driver so the two namespaces can never be handed to the wrong tool.

THE TEXT ARRIVES WHOLE. Claude streams an answer in blocks as it writes them;
Codex publishes `agent_message` once the item is complete. Nothing downstream
breaks -- the voice cuts the reply into pieces itself -- but the first word is
heard later, and that is a real difference to expect rather than to debug.

ABOUT THE MODEL

`gpt-6-astra` is the id, and it works on a ChatGPT account -- verified by
a real turn, a few hours after the same id was refused with "The
'gpt-6-astra' model is not supported when using Codex with a ChatGPT account."
It is rolling out account by account, so BOTH of those are true answers on
different days, and a minion that names it may find it refused on a machine
where it has not landed yet. `gpt-5.6-terra` is what the CLI falls back to and
is what a minion with no model at all will use.

One number worth carrying: a trivial turn ("answer in one word") spent 14,948
input tokens before the question was even read -- that is Codex's own preamble,
not ours. Free inside a subscription. On an API key it is the floor under every
single turn, which is why the panel does not offer to switch to one.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import i18n
import tool_views


class NotFound(RuntimeError):
    """The tool is not on this machine."""


def find() -> list[str]:
    found = shutil.which("codex")
    if not found:
        raise NotFound(i18n.t("server.driver.no-codex"))
    if Path(found).suffix.lower() in (".cmd", ".bat"):
        return ["cmd", "/c", found]
    return [found]


def _toml(text: str) -> str:
    """A string the -c override reads back exactly as it was written.

    The value of `-c key=value` is parsed as TOML and only falls back to the
    raw characters when that parse fails. A note is a sentence of prose, so it
    usually fails and survives by luck -- but a note holding a quote, an equals
    sign or a newline might parse as something else entirely, and then the
    minion is told something nobody wrote. Quoting makes the parse succeed on
    purpose.
    """
    escaped = (text.replace(chr(92), chr(92) * 2)
                   .replace('"', chr(92) + '"')
                   .replace(chr(10), chr(92) + "n")
                   .replace(chr(13), chr(92) + "r")
                   .replace(chr(9), chr(92) + "t"))
    return '"' + escaped + '"'


def describe(item: dict) -> str:
    """One short line about what a step touched. Never contents.

    Codex names its steps by item type rather than by tool name, and the shape
    of each one is its own business -- so this reads the few fields that are
    worth showing and says nothing rather than guessing at the rest.
    """
    for key in ("command", "path", "file", "query", "url", "message"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            value = value.strip()
            # A file is said by its name and a command without its paths -- never the machine's
            # layout, the user's folder name in it. A URL stays what it is.
            if key in ("path", "file"):
                return Path(value.replace("\\", "/")).name or value[:70]
            return (value if key == "url" else tool_views.bare_paths(value))[:70]
    changes = item.get("changes")
    if isinstance(changes, list) and changes:
        first = changes[0]
        if isinstance(first, dict) and first.get("path"):
            return Path(str(first["path"])).name
    return ""


@dataclass
class Codex:
    name: str = "codex"
    label: str = "Codex (ChatGPT)"
    # It mints its own thread id and tells us in `thread.started`.
    assigns_session: bool = False
    # It can read a prompt from stdin, but a warm process would have to be
    # started with the sandbox and directory of a turn that has not been
    # decided yet. Warming is an optimisation; being wrong about it is not.
    can_warm: bool = False

    def installed(self) -> bool:
        try:
            return bool(find())
        except NotFound:
            return False

    def command(self, session, prompt: str | None, note: str | None = None,
                extra_tools: list[str] | None = None) -> list[str]:
        minion = session.minion
        cmd = [*find(), "exec"]

        cmd += ["--json"]
        if minion.model:
            cmd += ["-m", minion.model]
        # Codex's config name for it; the value is a word from model_choices.EFFORTS.
        if getattr(minion, "effort", ""):
            cmd += ["-c", "model_reasoning_effort='" + minion.effort + "'"]

        # HOW A MINION IS KEPT IN ITS OWN FOLDER, IN THIS TOOL'S WORDS

        # This is the line where the panel's oldest rule -- a minion sees its
        # own folder and nobody else's -- has to survive being translated, and
        # it is the one thing in this file that must never be loosened.

        # Claude expresses it as a list of allowed tools plus --add-dir.
        # Codex expresses it as a sandbox with three settings. The mapping is
        # deliberately the strict one:

        # no granted tools -> read-only it may look, not write
        # an explicit file-write grant -> workspace-write, inside its
        # own working root and the
        # directories it was given

        # `danger-full-access` is never passed, by anything, ever. Neither is
        # --dangerously-bypass-approvals-and-sandbox. Granting a tool through
        # the panel widens what a minion may do INSIDE its folder; it must
        # never widen the folder.
        
        granted = set(minion.allowed_tools) | set(extra_tools or [])
        can_write = bool(granted & {"Write", "Edit", "MultiEdit"})
        cmd += ["--sandbox", "workspace-write" if can_write else "read-only"]

        # Codex --add-dir grants WRITE access, unlike a mere read permission.
        # Require both a directory grant and an explicit writable declaration.
        # This limits extra write roots; it does not establish read isolation.
        cmd += ["-C", minion.cwd]
        writable = {Path(p).resolve() for p in getattr(minion, "writable_dirs", [])}
        for directory in minion.add_dirs if can_write else []:
            if Path(directory).is_dir() and Path(directory).resolve() in writable:
                cmd += ["--add-dir", directory]

        # The vault is not a git repository from Codex's point of view -- and
        # even now that the panel keeps a history in it, a minion's folder is
        # not a checkout it should reason about.
        cmd += ["--skip-git-repo-check"]

        # The panel's note, as an instruction rather than as something to
        # answer.
        #
        # It was prepended to the prompt in the first version of this
        # driver, and that was wrong in a way only a real turn showed:
        # asked "what is the most important rule in clean code" with the
        # note "answer in Levantine Arabic", the minion answered THE NOTE
        # and never saw the question. Claude has --append-system-prompt for
        # exactly this reason, and the comment there says why: the minion
        # must never be asked to answer something the user did not say.
        #
        # `codex exec` has no such flag but it has config overrides, and
        # `developer_instructions` is one -- found by asking the tool
        # rather than by guessing: --strict-config names any field it does
        # not know, so the valid keys can be discovered instead of
        # invented. Tested the same way it failed: the instruction was
        # obeyed AND the question was answered.
        if note:
            cmd += ["-c", f"developer_instructions={_toml(note)}"]

        # The connectors given to this minion on the Connectors page, as config overrides.
        mcp = getattr(session, "mcp_flags", None)
        if callable(mcp):
            cmd += mcp("codex")

        # Parent-only options must precede the resume subcommand.
        # Otherwise the real CLI rejects --sandbox, -C and --add-dir.
        if session.started and session.session_id:
            cmd += ["resume", session.session_id]

        if prompt is not None:
            cmd += [prompt]
        return cmd

    def feed(self, prompt: str) -> str:
        return prompt + "\n"

    def translate(self, event: dict, session) -> Iterator[dict]:
        kind = event.get("type")

        if kind == "thread.started":
            # The id is the tool's, so this is where the panel learns it. The
            # runner writes it down; nothing else in the program invents one.
            thread = str(event.get("thread_id") or "")
            if thread:
                # Asked of the session rather than assigned here: under the broker our own id
                # already names the run folder and the ledger row, so the engine's id is the
                # CONVERSATION's name and not the session's (`bridge.adopt_engine_session`).
                adopt = getattr(session, "adopt_engine_session", None)
                if callable(adopt):
                    adopt(thread)
                else:
                    session.session_id = thread
            session.started = True
            yield {"kind": "ready", "model": ""}

        elif kind == "item.completed":
            item = event.get("item") or {}
            what = item.get("type")
            if what == "agent_message":
                text = str(item.get("text") or "")
                if text.strip():
                    yield {"kind": "text", "text": text}
            elif what == "error":
                yield {"kind": "activity", "detail": str(item.get("message") or "")[:120]}
            elif what:
                # A hand the notebook knows (the broker's tools, its task list) under the same name
                # as Claude's, with what to draw for it (tool_views).
                known = tool_views.codex(item)
                if known:
                    name, params, shown = known
                    step = {"kind": "tool", "tool": name,
                            "detail": tool_views.detail(name, params, shown)}
                    if shown:
                        step["view"] = shown
                    yield step
                else:
                    # Every other item is a step it took. Named by its own type,
                    # because a driver that only shows the step types it already
                    # knows about can never show a new one.
                    step = {"kind": "tool", "tool": str(what), "detail": describe(item)}
                    out = item.get("aggregated_output")
                    if out is None or not item.get("id"):
                        yield step
                    else:
                        # A command comes back done, its output with it: the step and its result at once,
                        # in the same shape as Claude's (the work page).
                        from drivers.claude_code import result_text
                        yield {**step, "use": str(item["id"])}
                        yield {"kind": "tool_result", "use": str(item["id"]),
                               "ok": item.get("exit_code") in (0, None) and item.get("status") != "failed",
                               "out": result_text(out)}

        elif kind == "turn.completed":
            usage = event.get("usage") or {}
            yield {"kind": "usage", "usage": usage, "cost": None,
                   "fields": sorted(usage)}

        elif kind in ("turn.failed", "error"):
            problem = event.get("error") or {}
            message = problem.get("message") if isinstance(problem, dict) else None
            yield {"kind": "failed",
                   "message": str(message or event.get("message") or i18n.t("server.driver.turn-failed"))}


DRIVER = Codex()
