r"""A brokered Codex session -- WATCHED, not locked. Read this before you trust it.

THE DECISION. The broker works with Codex too, knowing what it can and cannot be there:
run it, and call it by its right name.

THE DIFFERENCE FROM CLAUDE, IN ONE LINE
    Claude takes `--tools ""` and the built-in tools are gone before the process starts. Codex has
    no such switch -- measured on the installed CLI (0.153.4, `codex features list`):
    no feature turns off `apply_patch`, and none turns off the native MCP resource tools
    (`list_mcp_resources`, `list_mcp_resource_templates`, `read_mcp_resource`). `--sandbox` does
    not close the gap either: its own help says it governs "model-generated shell commands", and
    those are off already.

SO WHAT IS THIS
    Everything that CAN be shut is shut: every stable feature that hands Codex a way out (`OFF`),
    the user's config and rules ignored, web search off, agents off, the sandbox read-only, the
    only MCP server the broker, and the words on stdin. On top of that `check_event` reads every
    event as it arrives and refuses the first item that is not the broker's.

    That last part is an AUDIT TRIPWIRE. The event arrives after the action, so a refusal there
    stops the NEXT thing, not the one that just happened. `brokered.py` prevents; this notices.

WHY THAT IS SAID SO LOUDLY
    `broker_policy` names the worst outcome of this whole mode: the lock silently absent while the
    settings say it is on. A Codex session presented as "locked" would be exactly that. So the mode
    has its own name -- `MODE = "watched"` -- it travels into the session ledger under that name,
    and the panel shows it differently. Nothing here may be described as isolation proof.

    The first experiment said "do not deploy" for this reason: a native resource tool was attempted,
    the auditor killed the job, and the tool was NOT proven to have been blocked before it ran.

WHAT WOULD MAKE IT A LOCK
    One switch from OpenAI that removes the built-in tools, the way `--tools ""` does. When that
    exists this module gets shorter and `MODE` becomes "brokered".
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

import brokered
import model_choices
from brokered import Refused

#: Not "brokered". This name is what the ledger, the panel and every message call a Codex session
#: under the broker, and the whole point is that it is not the same word as Claude's.
MODE = "watched"

#: What a watched session is told on its first turn about its own hands.

#: WHY: `--sandbox read-only` is what keeps `apply_patch` from writing, and Codex reads it out of its
#: own environment as "I cannot write" -- so on the first live run with the parity tools it refused
#: to change a file it had every leave to change, and said so to the user. The broker's tools are
#: not under that sandbox: they are the session's hands. Measured live.
HANDS = ("How this session works: your shell and your own file-editing tools are switched off, "
         "which is why the environment reports a read-only sandbox. That covers those tools only. "
         "The vault tools are your hands and they do write in your folder: edit_file changes part "
         "of a file, write_file writes a whole file, search_files finds text, list_files and "
         "read_file look, update_tasks shows the user your task list, and use_skill loads one of "
         "your skills. Use them.")


def hands(skills: list[dict]) -> str:
    """HANDS, and the minion's skills by name.

    WHY: the broker lists them in use_skill's description, which is where Claude looks -- and Claude
    reached for the skill unasked. Codex, the same turn on the same listing, wrote the letter its own
    way and never opened it (probe_skills.py, live). So a watched session is told once,
    on its first turn, where HANDS already tells it what its tools are.
    """
    rows = [f"- {s.get('name')}: {s.get('says') or s.get('title') or ''}".rstrip(": ")
            for s in skills or [] if isinstance(s, dict) and s.get("name")]
    if not rows:
        return HANDS
    return (HANDS + " Your skills -- when a request matches one, call use_skill with its name before "
            "you start, and follow it:\n" + "\n".join(rows))

HERE = Path(__file__).resolve().parent

#: The broker itself -- the same program a Claude session talks to, in this folder, not the spike's.
BROKER = HERE / "broker.py"

#: Every stable or default-on feature that gives Codex a hand outside the broker.
#: Read from `codex features list` on the installed CLI (0.153.4).

#: MEASURED, AND IT IS THE DANGEROUS PART. `--disable <name>` does NOT validate the
#: name: `--disable no_such_feature_xyz` was accepted with exit 0, while an invented FLAG was
#: refused with exit 2. So a feature OpenAI renames does not break the launch -- it silently stops
#: being disabled, and the session quietly gets the hand back. Nothing in the command can catch
#: that, which is why `unknown_features()` exists and a test calls it against the installed CLI.
OFF = ("shell_tool", "unified_exec", "shell_snapshot", "view_image", "image_generation",
       "browser_use", "browser_use_external", "browser_use_full_cdp_access", "computer_use",
       "in_app_browser", "apps", "plugins", "remote_plugin", "skill_search",
       "skill_mcp_dependency_install", "tool_suggest", "sleep_tool", "hooks", "multi_agent",
       "goals", "workspace_dependencies", "multi_agent_v2", "request_permissions_tool",
       # Reviewed on 0.159.0: stable, on by default, and each one a way to act or to
       # reach something the broker does not see -- running code, a terminal, another checkout, a
       # scheduled job, a background daemon, mentions that pull files in, the desktop app's own
       # screens, and memories/plugins that are off today but one default away from on.
       "code_mode_host", "unified_exec_tty", "write_stdin_approval", "worktrees",
       "in_app_local_automation", "in_app_chat", "in_app_dictation", "in_app_updates",
       "daemon_auto_start", "realtime_conversation", "plugin_sharing", "mentions_v2",
       "memories", "recommended_plugins")

#: Stable or on-by-default features left ON, each with why. Read, not a default: the test below
#: fails when the installed CLI has a stable or on-by-default feature that is in neither this nor
#: `OFF` -- a new release must be read before it is trusted.

#: "Read" is all KEPT means. It is NOT a security approval: each reason says what the name does,
#: from the name and the CLI's own listing, not from a test that the feature cannot reach past the
#: broker. Nothing here is isolation -- the watched mode is detection after the event, whatever is on
#: The two worth turning off are kept only because turning them off has
#: not been tried against a live turn yet; that try comes before any change in the product.
KEPT = {"auth_elicitation": "signing in to their own account",
        "compaction_image_budget": "how pictures are counted when the conversation is shortened",
        "content_item_kinds": "the shape of the events check_event reads; measured live with it on",
        "enable_request_compression": "the request's own compression on the wire",
        "fast_mode": "the model's speed tier",
        "guardian_approval": "a model's opinion on approvals -- not isolation and no substitute for the "
                             "broker; to be tried OFF on a live turn (review #192)",
        "guardian_reuse_parent_compaction": "the reviewer's memory of the turn",
        "secret_auth_storage": "where the CLI keeps their sign-in",
        "system_proxy_fallback": "uses the machine's proxy -- it changes which way the traffic goes, "
                                 "not what the session may reach",
        "tool_call_mcp_elicitation": "a channel for a tool to ask the user something back; the broker "
                                     "is the only server and asks nothing, but a channel is a "
                                     "surface -- to be tried OFF on a live turn (review #192)",
        "unbounded_connection_retries": "retrying a dropped connection without a count -- the turn's "
                                        "own timeout and cancel are what bound it, not this"}

#: The item kinds a watched session may produce. Anything else stops the turn.
ALLOWED_ITEMS = {"agent_message", "reasoning", "mcp_tool_call", "todo_list", "error"}

#: The broker's tools, as Codex names them in an event.
TOOL_NAMES = brokered.TOOL_NAMES

#: Arguments each broker tool may carry: (allowed, required).
TOOL_ARGS = {"read_file": ({"path", "offset", "limit"}, {"path"}),
             "write_file": ({"path", "content"}, {"path", "content"}),
             "list_files": ({"folder"}, set()),
             "edit_file": ({"path", "old_string", "new_string", "replace_all"},
                           {"path", "old_string", "new_string"}),
             "search_files": ({"pattern", "folder"}, {"pattern"}),
             "view_image": ({"path"}, {"path"}),
             "update_tasks": ({"tasks"}, {"tasks"}),
             "use_skill": ({"name"}, {"name"}),
             "run_skill_program": ({"skill", "program", "args", "files"}, {"skill", "program"})}
#: The arguments that are not text. Every other one must be.
ARG_TYPES = {"replace_all": bool, "tasks": list, "offset": int, "limit": int, "args": list, "files": list}

#: Codex's own resource adapters. They reach the configured server and nothing else -- the broker
#: rejects `resources/read` and publishes no templates -- so they are allowed through shaped rather
#: than refused outright. A call shaped any other way is a foreign reader and stops the turn.
RESOURCE_TOOLS = {"list_mcp_resources", "list_mcp_resource_templates", "read_mcp_resource"}

#: Flags that would widen a watched session. Outside the shape check already; named because each
#: one is a test, and because naming them is how the next reader learns what this defends against.
FORBIDDEN = ("--dangerously-bypass-approvals-and-sandbox", "--dangerously-bypass-hook-trust",
             "--add-dir", "--enable", "--approve-for-me", "danger-full-access", "workspace-write",
             "--full-auto", "--yolo")

_REQUIRED_FLAGS = {"--json", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check"}
_VALUE_FLAGS = {"--sandbox", "-C", "-c", "--disable", "-m", "resume"}


def installed_features() -> set[str]:
    """Every feature name the installed CLI knows, or an empty set if it cannot be asked.

    Empty means "no answer", never "no features" -- a caller must not read silence as agreement.
    """
    import subprocess
    import proctree
    from drivers import codex
    try:
        found = codex.find()
    except Exception:
        return set()
    if not found:
        return set()
    try:
        out = subprocess.run([*found, "features", "list"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=120, **proctree.hidden())
    except (OSError, subprocess.SubprocessError):
        return set()
    names = set()
    for line in (out.stdout or "").splitlines():
        parts = line.split()
        # "<name> <stable|under development|removed> <true|false>" -- the name is the first word.
        if parts and parts[0].replace("_", "").isalnum():
            names.add(parts[0])
    return names


def feature_rows() -> list[tuple[str, str, bool]]:
    """(name, stage, on by default) for every feature the installed CLI lists; empty if it cannot be asked."""
    import subprocess
    import proctree
    from drivers import codex
    try:
        found = codex.find()
    except Exception:
        return []
    if not found:
        return []
    try:
        out = subprocess.run([*found, "features", "list"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=120, **proctree.hidden())
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_rows(out.stdout or "")


def parse_rows(text: str) -> list[tuple[str, str, bool]]:
    """`codex features list` as rows: "<name> <stage, one or two words> <true|false>"."""
    rows = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[-1] in ("true", "false") and parts[0].replace("_", "").replace(".", "").isalnum():
            rows.append((parts[0], " ".join(parts[1:-1]), parts[-1] == "true"))
    return rows


def unreviewed(rows: list[tuple[str, str, bool]]) -> list[str]:
    """Stable or on-by-default features in neither `OFF` nor `KEPT` -- what a new release added
    that nobody has read yet. Removed and deprecated ones are gone, not waiting."""
    return sorted(name for name, stage, on in rows
                  if (stage == "stable" or on) and stage not in ("removed", "deprecated")
                  and name not in OFF and name not in KEPT)


def unknown_features(known: set[str] | None = None) -> list[str]:
    """Names in `OFF` the installed CLI does not know -- each one a switch doing nothing.

    Empty when the CLI could not be asked, because "could not ask" is not "all fine". The caller
    that cares (the test) checks it got an answer first.
    """
    known = installed_features() if known is None else known
    if not known:
        return []
    return sorted(set(OFF) - known)


def _lit(value: str) -> str:
    """A TOML literal string: no escapes, so a Windows path survives exactly as written."""
    if "'" in value or "\n" in value or "\r" in value:
        raise Refused("a path the config cannot carry")
    return "'" + value + "'"


def _configs_for(launch: brokered.Launch) -> dict[str, str]:
    """The `-c` overrides, as key -> TOML literal. One place, so build and verify cannot drift.

    THE BROKER COMMAND IS TAKEN, NOT REBUILT (fixed on the first live run). It used to
    be assembled here from the broker's path plus `--policy` and `--identity <session id>` -- and
    the identity is not the session's, it is the AGENT's, which `broker_policy.command` reads out
    of the policy for exactly this reason ("assembled here so no caller ever types an identity").
    The live run failed at the MCP handshake with `broker: cannot start`, which is the broker
    refusing an identity that is not in its policy. `launch.server` is that command, already built
    by `broker_policy.session_for`, and it is what the Claude path writes into its MCP config too.
    """
    if not launch.policy:
        # The broker reads its rules from the session's own policy file. Without one it would fall
        # back to whatever it defaults to, and that is not a decision this mode makes quietly.
        raise Refused("a watched session needs its policy file")
    if not launch.server or len(launch.server) < 2:
        raise Refused("no broker command")
    args = ", ".join(_lit(str(a)) for a in launch.server[1:])
    return {
        "mcp_servers.vault.command": _lit(str(launch.server[0])),
        "mcp_servers.vault.args": "[" + args + "]",
        "web_search": "'disabled'",
        "features.code_mode_host": "true",
        "agents.enabled": "false",
        "mcp_servers.vault.required": "true",
        "mcp_servers.vault.enabled_tools": "[" + ", ".join(_lit(t) for t in TOOL_NAMES) + "]",
        "mcp_servers.vault.default_tools_approval_mode": "'approve'",
    }


#: Where a session's Codex thread id is kept, beside its policy.
THREAD_FILE = "thread.txt"

#: A thread id as Codex mints them: a UUID. Anything else does not name a conversation and is not
#: going on a command line -- the same rule `brokered.SESSION_ID` applies to ours.
_THREAD = __import__("re").compile(r"^[0-9a-fA-F][0-9a-fA-F-]{7,63}$")


def remember_thread(launch: brokered.Launch, thread: str) -> None:
    """Write down the id Codex minted for this session, so a later turn can resume it.

    WHY THIS EXISTS (found before the first live call). Claude takes the id we invent;
    Codex mints its own and announces it in `thread.started`, and the driver writes it straight
    onto the session. Under the broker that is a collision: the id we invented names the run
    folder, the policy and the ledger row, and letting the engine's id replace it would send the
    next turn to a folder that was never prepared. So the two ids are kept apart -- ours names the
    session, Codex's names the conversation -- and this is the link between them.
    """
    if not isinstance(thread, str) or not _THREAD.match(thread):
        raise Refused("that is not a thread id")
    brokered.write_file(launch.folder / THREAD_FILE, thread)


def thread_for(launch: brokered.Launch) -> str | None:
    """The thread id this session was given, or None if it has not started one yet."""
    file = launch.folder / THREAD_FILE
    try:
        brokered._own_file(file)
        found = file.read_text(encoding="utf-8").strip()
    except (OSError, Refused):
        return None
    return found if _THREAD.match(found or "") else None


#: Codex's name for the thinking level, as its config spells it (read out of the installed 0.156.1
#: package and ~/.codex/config.toml). The one `-c` a caller chooses, and only its value.
EFFORT_KEY = "model_reasoning_effort"


def build(engine: list[str], launch: brokered.Launch, *, session_id: str, model: str | None = None,
          effort: str | None = None, note: str | None = None, resume: bool = False,
          brokered_sessions: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """The command that starts one watched Codex turn. Same shape as `brokered.build`.

    `note` is accepted and NOT put on the command line: Codex has no `--append-system-prompt`, and
    every alternative writes the role's rules somewhere the session could have written them
    instead. The caller sends them with the words, on stdin.
    """
    session_id = brokered._named(session_id)
    if resume and session_id not in set(brokered_sessions):
        raise Refused("only a session opened through the broker can be resumed")
    if not engine:
        raise Refused("no engine command")
    thread = thread_for(launch) if resume else None
    if resume and not thread:
        # The ledger says this session may be resumed and the folder does not know its thread id.
        # Refusing is the honest answer: resuming with OUR id would hand Codex a conversation name
        # it never minted, and starting fresh while saying "resume" would lose the turn silently.
        raise Refused("this session has no Codex conversation to resume")
    cmd = [*engine, "exec", "--json", "--ignore-user-config", "--ignore-rules",
           "--skip-git-repo-check", "--sandbox", "read-only", "-C", str(launch.cwd)]
    for key, literal in _configs_for(launch).items():
        cmd += ["-c", key + "=" + literal]
    if effort:
        cmd += ["-c", EFFORT_KEY + "=" + _lit(effort)]
    for feature in OFF:
        cmd += ["--disable", feature]
    if model:
        cmd += ["-m", model]
    if resume:
        # Codex's id, not ours: ours named the folder this command already points at with `-C`.
        cmd += ["resume", thread]
    cmd += ["-"]
    verify(cmd, launch, engine, session_id)
    return cmd


def _shape(cmd: list[str], engine: list[str]) -> tuple[dict, dict, set]:
    """Read the command back as flags, configs and disabled features, refusing anything else."""
    if cmd[:len(engine)] != list(engine):
        raise Refused("the command does not start with the engine")
    tail = cmd[len(engine):]
    if not tail or tail[0] != "exec" or tail[-1] != "-":
        raise Refused("exec with the words on stdin is required")
    tail = tail[1:-1]
    flags: set[str] = set()
    values: dict[str, str] = {}
    configs: dict[str, object] = {}
    disabled: set[str] = set()
    i = 0
    while i < len(tail):
        token = tail[i]
        if token in _REQUIRED_FLAGS:
            if token in flags:
                raise Refused("duplicate flag")
            flags.add(token)
            i += 1
            continue
        if token not in _VALUE_FLAGS or i + 1 >= len(tail):
            raise Refused("unexpected launch option")
        value = tail[i + 1]
        if token == "-c":
            key, sep, literal = value.partition("=")
            if not sep or key in configs:
                raise Refused("duplicate or malformed config")
            try:
                configs[key] = tomllib.loads("value=" + literal)["value"]
            except (ValueError, KeyError):
                raise Refused("invalid config") from None
        elif token == "--disable":
            if value in disabled:
                raise Refused("duplicate feature")
            disabled.add(value)
        else:
            if token in values or not value:
                raise Refused("duplicate or empty option")
            values[token] = value
            if token == "resume" and i != len(tail) - 2:
                raise Refused("resume must be the last option")
        i += 2
    if flags != _REQUIRED_FLAGS:
        raise Refused("isolation flags changed")
    if values.get("--sandbox") != "read-only" or "-C" not in values:
        raise Refused("isolation flags changed")
    if disabled != set(OFF):
        missing = sorted(set(OFF) - disabled)
        raise Refused("features left on: " + str(missing) if missing
                      else "unexpected feature disabled")
    return values, configs, disabled


def verify(cmd: list[str], launch: brokered.Launch, engine: list[str], session_id: str) -> None:
    """Refuse a command that is not the one this module builds -- before anything runs."""
    for arg in cmd:
        if any(ch in arg for ch in ("\n", "\r", "\x00")):
            raise Refused("no argument may contain a line break")
    for bad in FORBIDDEN:
        if bad in cmd:
            raise Refused(bad + " is not allowed for a brokered agent")
    values, configs, _ = _shape(cmd, engine)
    if values["-C"] != str(launch.cwd):
        raise Refused("the session does not start in its own folder")
    want = _configs_for(launch)
    if EFFORT_KEY in configs:
        # The only override a caller picks, and it picks a word from a closed list, nothing more.
        if configs.pop(EFFORT_KEY) not in model_choices.EFFORTS:
            raise Refused("the thinking level must be one by name")
    if set(configs) != set(want):
        raise Refused("unexpected config override")
    for key, literal in want.items():
        expected = tomllib.loads("value=" + literal)["value"]
        if type(configs[key]) is not type(expected) or configs[key] != expected:
            raise Refused("isolation config changed")
    # The files those configs point at have to still say what we wrote them to say.
    brokered.verify_files(launch)


#: Codex reads its own set of names. Short for the same reason Claude's list is: a name missing
#: from it does not weaken the session, it stops the session starting -- loudly.
#: WARNING -- NOT MEASURED THE WAY CLAUDE'S WAS. Claude's list came from reading the installed
#: bundle for the 698 names it looks at. No equivalent read has been done for Codex, so this is the
#: Windows minimum plus the account paths, and nothing is claimed about what else Codex may want.
INHERITED = brokered.INHERITED

#: Nothing is imposed: no Codex environment switch has been read out of its binary, and inventing
#: one would be a setting that looks like a guard and is not. `--ignore-user-config` and
#: `--ignore-rules` are the flags doing this job, and they are checked above.
IMPOSED: dict[str, str] = {}


def env(source: dict[str, str] | None = None) -> dict[str, str]:
    """The COMPLETE environment a watched session runs with -- not a patch over `os.environ`."""
    source = os.environ if source is None else source
    return {name: source[name] for name in INHERITED if name in source}


def check_env(candidate: dict[str, str]) -> None:
    """Refuse an environment that is wider than the one `env()` builds."""
    extra = sorted(set(candidate) - set(INHERITED) - set(IMPOSED))
    if extra:
        raise Refused("the session environment carries names it must not: " + str(extra))
    for name, value in IMPOSED.items():
        if candidate.get(name) != value:
            raise Refused(name + " must be " + repr(value) + " in a watched session")


def check_event(event: dict) -> None:
    """Read one event. Refuse the first thing that is not the broker's.

    WARNING -- AN AUDIT TRIPWIRE, NOT A GATE. The event arrives after the action it describes. A
    refusal here stops the turn; it does not undo what the event reports. This is the whole reason
    the mode is called `watched` and not `brokered`.
    """
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise Refused("malformed event")
    if not event["type"].startswith("item."):
        return
    item = event.get("item")
    if not isinstance(item, dict):
        raise Refused("missing item")
    kind = item.get("type")
    if not isinstance(kind, str) or kind not in ALLOWED_ITEMS:
        raise Refused("unknown or prohibited item")
    if kind != "mcp_tool_call":
        return
    tool = item.get("tool")
    if isinstance(tool, str) and tool in RESOURCE_TOOLS:
        args = item.get("arguments")
        if not isinstance(args, dict):
            raise Refused("invalid resource arguments")
        if tool == "read_mcp_resource":
            if (item.get("server") != brokered.SERVER_NAME or set(args) != {"server", "uri"}
                    or args["server"] != brokered.SERVER_NAME
                    or not isinstance(args["uri"], str)):
                raise Refused("foreign resource reader")
        elif (item.get("server") not in {"codex", brokered.SERVER_NAME}
                or args not in ({}, {"server": brokered.SERVER_NAME})):
            raise Refused("foreign resource index")
        return
    if item.get("server") != brokered.SERVER_NAME:
        raise Refused("missing or foreign tool server")
    if not isinstance(tool, str) or tool not in TOOL_NAMES:
        raise Refused("unknown broker tool")
    args = item.get("arguments")
    if not isinstance(args, dict):
        raise Refused("malformed tool arguments")
    allowed, required = TOOL_ARGS[tool]
    if (set(args) - allowed or required - set(args)
            or any(not isinstance(v, ARG_TYPES.get(k, str)) for k, v in args.items())):
        raise Refused("invalid broker arguments")
