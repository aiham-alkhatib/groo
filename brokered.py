r"""Brokered mode: a Claude Code session whose only hands are a broker's three tools.

WHY: the engine stays outside the AppContainer, because a child
process with piped stdio hangs forever inside it (measured engine-in-container). What gets
locked instead is what the engine may *do*: every built-in tool is removed and a broker serves the
only tools left, so a minion reaches the disk through a policy it cannot edit.

WHAT THIS FILE IS
  The launch side of that: the command, the session-private run folder, and two checks -- `verify`
  before the process starts, and `check_init` on the engine's first event.

WHAT THIS FILE IS NOT
  Not a process sandbox. The engine runs as the user, with the user's account; a broken or malicious
  engine is not what this stops. Not the broker: the tool server is passed in as a command, so
  production never imports the spike folder. Not wired into the panel yet.

  And `check_init` is NOT a barrier. The event arrives after the
  session has started; killing the process there is detection, not prevention. `verify` is the check
  that happens before anything runs, which is why it is written as an allow list below.

HOW THE COMMAND IS CHECKED
  An earlier version kept a list of flags to refuse and read each required flag with `cmd.index`,
  which finds the FIRST one. A correct command with `--tools Bash` appended to the end passed both
  checks, and so did `--settings=other.json`. A deny list can only know the flags somebody wrote
  down, and a first-occurrence check only knows the first. So the shape is fixed instead:

    * every token after the engine prefix must be a flag in ALLOWED, at most once,
    * `--flag=value` is not read at all, and a bare word (a prompt!) is refused,
    * the flags in PINNED carry exactly one value each and it is not the caller's to choose,
    * `--mcp-config` and `--settings` must be this session's own files, and the broker config must
      match the broker command the launch was prepared with -- not merely be called "vault".

FLAGS, CHECKED AGAINST THE INSTALLED CLI (2.1.207, `--help`)
  --tools "" removes every built-in tool. NOT --allowedTools, which only skips the
                            permission question for tools that are still there.
  --mcp-config + --strict-mcp-config the broker is the only tool server; none from user, project
                            or the cloud account.
  --setting-sources "" no user/project/local settings, so no hooks or plugins from them.
  --settings <ours> the only settings the session gets.
  --disable-slash-commands the CLI's own words for this flag are "Disable all skills".
  --input-format stream-json the words arrive on stdin. Measured: a
                            prompt on the command line is cut at its first newline by the Windows
                            shim, and every flag after it -- the lock included -- was dropped.

  MEASURED without a model call: the six flags above passed together with --version
  (rc=0, 2.1.207), and `--setting-sources bogus` was rejected by name -- so the parser does read the
  value, and an empty one is accepted rather than ignored. What the empty value *does* at runtime is
  still only shown by a live turn.

STILL OPEN, SAID PLAINLY [unverified]
  These flags say nothing about the CLI's auto-memory or its CLAUDE.md auto-discovery. The one
  documented switch for those is `--bare`, and the same help entry says it reads Anthropic auth only
  from ANTHROPIC_API_KEY or apiKeyHelper -- never OAuth or the keychain. A minion session stays
  on the subscription, so
  `--bare` is refused here rather than used to tighten the lock (the product is not one user's vault). Until a live turn with a canary proves otherwise, this file assumes instructions can still
  reach the session, and narrows what it can: the run folder is private and empty, and a CLAUDE.md
  anywhere above it refuses the launch instead of loading. That remains a gap in context secrecy,
  not a solved problem.
"""
from __future__ import annotations

import json
import os
import re
import stat
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import model_choices

SERVER_NAME = "vault"
#: run_skill_program is served only when the policy gives the minion a boxed skill; it is allowed
#: always, because the box asks nothing inside it. Without the allowance
#: it was served and not allowed -- a locked session could see it and not call it.
TOOL_NAMES = ("list_files", "read_file", "write_file", "edit_file", "search_files", "view_image",
              "update_tasks", "use_skill", "run_skill_program")
#: What the session is allowed to have, spelled the way the engine reports it.
TOOLS = tuple(f"mcp__{SERVER_NAME}__{name}" for name in TOOL_NAMES)
#: Served only when the policy boxes a skill -- the one tool a session may be without.
BOX_TOOL = f"mcp__{SERVER_NAME}__run_skill_program"

#: Every flag a brokered command may carry, and how many values it takes. Anything else -- unknown,
#: repeated, or written as --flag=value -- refuses the launch.
ALLOWED = {
    "-p": 0, "--verbose": 0, "--include-partial-messages": 0, "--strict-mcp-config": 0,
    "--disable-slash-commands": 0,
    "--input-format": 1, "--output-format": 1, "--tools": 1, "--mcp-config": 1,
    "--setting-sources": 1, "--settings": 1, "--model": 1, "--append-system-prompt": 1,
    "--session-id": 1, "--resume": 1, "--effort": 1,
}

#: Flags whose value is not the caller's to choose.
PINNED = {"--input-format": "stream-json", "--output-format": "stream-json",
          "--tools": "", "--setting-sources": ""}

#: (flag, value) -- value None means the flag stands alone. Every one of these must be there.
REQUIRED = (("--tools", ""), ("--setting-sources", ""), ("--input-format", "stream-json"),
            ("-p", None), ("--strict-mcp-config", None), ("--disable-slash-commands", None))

#: Flags of 2.1.207 that widen a session. They are outside ALLOWED already, so the parser refuses
#: them as unknown; the list is kept because naming them is how the next reader learns which flags
#: this mode is defending against, and because each one is a test.
FORBIDDEN = ("--allowedTools", "--allowed-tools", "--dangerously-skip-permissions",
             "--allow-dangerously-skip-permissions", "--add-dir",
             "--agents", "--plugin-dir", "--plugin-url", "--permission-mode", "--ide",
             "--continue", "-c", "--worktree", "-w", "--fork-session", "--system-prompt",
             # Not a widening flag: --bare narrows. It is refused because it takes Anthropic auth
             # from an API key only, and a minion session stays on the subscription. An API-key
             # mode would get its own launch, not a flag slipped into this one.
             "--bare")

#: Files whose presence in the run folder or above it would be read into the session by itself.

#: Read out of the bundle (2.1.207): the collector joins the working directory with
#: "CLAUDE.md" AND with ".claude/CLAUDE.md", so checking one name left the other open. The local
#: override is checked too: the CLI's own docs call it CLAUDE.local.md and it costs nothing here.
#: `CLAUDE_CODE_DISABLE_CLAUDE_MDS` in IMPOSED should stop all of them -- this stays because a
#: switch is one rename away from silently doing nothing, and a refusal to launch is not.
INSTRUCTIONS = ("CLAUDE.md", "CLAUDE.local.md", os.path.join(".claude", "CLAUDE.md"))

#: The plugins the engine ships inside itself, seen in a locked session's init.
#: `agents-md` was probed with an AGENTS.md planted above the run folder: not shown (a miss, not a
#: proof); the run folder itself may hold only OUR_FILES, so none can sit there. A new built-in
#: after an engine update stops the session until it is looked at -- on purpose.
BUILTIN_PLUGINS = frozenset({"agents-md", "telemetry"})

#: A session id the server minted: letters, digits and the three safe marks, starting with a letter
#: or a digit. Not a path, not a traversal, not a Windows device name with a trailing dot.
SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

#: The files a prepared run folder may hold. Anything else and it is not ours.
#: `policy.json` is one of them: the identity a broker is started with is no longer a word
#: in a command line, it is the single agent named in this file (see `broker_policy`).
#: `thread.txt` joined them, for Codex: it mints its own thread id and announces it,
#: so the id that names this FOLDER and the id that resumes the CONVERSATION are two different
#: things. The link between them is state belonging to this session, so it lives here.
OUR_FILES = ("mcp.json", "settings.json", "policy.json", "thread.txt")


class Refused(RuntimeError):
    """The launch does not happen. Never a narrower launch, never a warning: no launch."""


def new_session_id() -> str:
    """A session id minted here, by the program. Nothing a model says ever names a folder.

    WITH ITS DASHES. It names a folder here, and it is also the `--session-id` Claude
    is started with -- and Claude refuses anything that is not a dashed UUID. `.hex` was a valid folder name and a dead turn: every ordinary session
    whose id the ledger did not know was re-minted as 32 bare hex digits and never started again.
    """
    return str(uuid.uuid4())


def state_root() -> Path:
    """Where a session's private run folder lives: outside the vault, outside every minion folder.

    Not under the repo either -- a run folder there would sit beneath the repo's own instruction
    files, which is the thing `instructions_above` exists to refuse. The folder is named by
    instance.py.
    """
    import instance
    return instance.private_dir() / "brokered"


def instructions_above(folder: Path) -> Path | None:
    """The first instruction file in `folder` or any folder above it, or None.

    The CLI reads these on its own from the working directory upwards. A brokered session is given
    the role's rules through the broker, so anything it picks up by itself is context nobody chose.
    """
    folder = Path(folder).resolve()
    for candidate in (folder, *folder.parents):
        for name in INSTRUCTIONS:
            found = candidate / name
            if found.is_file():
                return found
    return None


def settings_for() -> dict:
    """The only settings a brokered session is given: leave to call the broker's three tools.

    WHY THIS IS NOT AN EMPTY OBJECT ANY MORE (measured live, one haiku turn):
    `--tools ""` removes the built-in tools, and the CLI's own help says so in those words -- "from
    the built-in set". An MCP tool is not in that set, so the three broker tools were present at
    init and every call to one still needed a permission answer. In `-p` there is nobody to answer,
    so all three were refused and the turn came back saying it had no leave to read anything, with
    the broker's log empty. A lock that also locks out the one allowed door is not a lock; it is a
    session that cannot work.

    WHY HERE AND NOT `--allowedTools`: that flag takes a list from the caller, and a caller that can
    name a tool can name Bash. This file's settings are written by `prepare`, sit in the session's
    own folder, are the only settings the session gets (`--setting-sources ""`), and `_check_files`
    compares them to this exact object before every launch. The names come from `TOOLS`, which is
    the same tuple `check_init` holds the session to -- so the leave granted here cannot name a tool
    the session is allowed to have.

    `deny` and `ask` are spelled out empty on purpose: an object compared whole cannot grow a key
    quietly, and a reader should see that nothing else was smuggled in beside `allow`.

    [unverified] until a live turn shows it: that the CLI reads `permissions.allow` from a `--settings`
    file for MCP tools in this version. Acceptance of the file is measured; the tools actually
    reaching the broker is not, and is exactly what the canary's second question asks.
    """
    return {"permissions": {"allow": list(TOOLS), "deny": [], "ask": []}}


def config_for(server) -> dict:
    """The one MCP config a brokered session may be given, from the broker command it was made with.

    Kept as a function because `verify` rebuilds it and compares: a config whose server is *called*
    vault but starts something else would otherwise pass a name check.
    """
    server = list(server)
    return {"mcpServers": {SERVER_NAME: {"type": "stdio", "command": server[0],
                                         "args": server[1:]}}}


@dataclass(frozen=True)
class Launch:
    """A prepared session: its private folder, the files the command points at, and the broker
    command those files were written for."""

    folder: Path
    mcp_config: Path
    settings: Path
    server: tuple = field(default=())
    policy: Path | None = field(default=None)
    #: The policy exactly as it was written, so `_check_files` can catch a swap. A string and not a
    #: dict because this class is frozen and a dict is not.
    policy_json: str = field(default="")

    @property
    def cwd(self) -> Path:
        """The working directory the engine is started in: empty, private, and not the minion's.

        The minion's folder is reached through the broker, which is the whole point -- a working
        directory the minion can write is a working directory it can put instructions in. That
        these files are out of the broker's reach used to be an assumption about two paths nobody
        compared; now `broker_policy.check_folders` compares them and refuses an overlap.
        """
        return self.folder


def _named(session_id: str) -> str:
    """The session id, or a refusal. A folder name, and nothing that could be anything else."""
    if not isinstance(session_id, str) or not SESSION_ID.match(session_id):
        raise Refused("bad session id")
    if session_id.endswith((".", " ")) or session_id.strip(".") == "":
        # Windows strips a trailing dot, so "..." and "x." are not the names they look like.
        raise Refused("bad session id")
    return session_id


def run_folder(session_id: str, *, root: Path | None = None) -> Path:
    """Where a session's private folder will be -- computable before anything is created.

    One source for that path: a caller that has to check something about the folder before it is
    made (`broker_policy` compares it with the folder the broker will serve) would otherwise work it out a
    second time, and the day the two spellings drift is the day the check stops checking.
    """
    return Path(root or state_root()).resolve() / _named(session_id)


def write_file(file: Path, text: str) -> None:
    """Write one of the session's files in a single step.

    WHY NOT `write_text`: a launch file is written by `prepare` and read
    back by `_check_files`, and between those two moments another prepare for the same id can be
    writing the same name. `write_text` truncates first, so the reader's window includes "half a
    file". Written to a temporary name in the same folder and moved over the old one, the reader
    sees either the old file or the new one and never a torn one.
    """
    handle, temp = tempfile.mkstemp(dir=str(file.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(temp, file)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _is_reparse(path: Path) -> bool:
    """True for a junction, a symlink, or anything else Windows resolves elsewhere.

    `Path.is_symlink()` is not enough on Windows: a DIRECTORY JUNCTION is a reparse point that
    `is_symlink()` reports as False, and a junction is the one a program can make without any
    privilege at all. So the attribute is read instead of the kind.
    """
    try:
        return bool(getattr(os.lstat(path), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


def _own_file(path: Path) -> None:
    """One of the session's own files, and nothing standing in for it.

    WHY: the guard checks the agent's files on an open HANDLE, but these
    three -- the broker config, the settings and the policy -- are written and read BY PATH, by us
    and then by the CLI. A name that is really a link, or a second name for a file somebody else
    also holds, means the file this launch verified is not the file the engine reads.

    Refused: a reparse point, and a file with more than one name (a hard link, which needs no
    privilege to make). What stays open is the gap in time -- a swap between `verify` and the
    moment the CLI opens the file -- and that is written down rather than claimed closed.
    """
    if _is_reparse(path):
        # Never the path itself in a message.
        raise Refused("one of the session's files is a link, not a file")
    try:
        info = os.stat(path)
    except OSError:
        raise Refused("one of the session's files cannot be read") from None
    if not stat.S_ISREG(info.st_mode):
        raise Refused("one of the session's files is not a file")
    if getattr(info, "st_nlink", 1) != 1:
        raise Refused("one of the session's files has a second name")


def _check_not_rebound(folder: Path, policy: dict | None) -> None:
    """A run folder that already serves an identity may not be handed to another one.

    WHY (measured on `session_for`): calling prepare twice for the same
    session id, once for minion a and once for minion b, succeeded the second time and overwrote
    the first one's policy. `_check_files` would eventually catch the swap when the first launch was
    verified again -- but only if it was, and only after the file had already changed underneath a
    process that may have been reading it.

    So the identity is pinned to the folder at the moment it is first written: the same id may be
    prepared again for the same agent as often as the panel likes, and never for a different one.
    """
    existing = folder / "policy.json"
    if not existing.is_file():
        return
    if policy is None:
        raise Refused("this run folder was prepared for a brokered identity")
    try:
        written = json.loads(existing.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("the run folder holds a policy that cannot be read") from None
    if written != policy:
        # Never the identity itself in a message: a refusal is not a place to name minions.
        raise Refused("this run folder was prepared for another identity")


def prepare(session_id: str, server, *, root: Path | None = None,
            policy: dict | None = None) -> Launch:
    """Make the session's private folder and write the files that lock it.

    `server` is the command that starts the broker (the caller owns it, so production never imports
    the spike). It is written into an MCP config with exactly one server and nothing else, and the
    command itself is kept on the Launch so `verify` can check the file still says that.

    The folder must end up a real, direct child of the state folder: `..` used to pass the old name
    check and would have written these two files into the folder above.
    """
    session_id = _named(session_id)
    server = tuple(server or ())
    if not server:
        raise Refused("no broker command")
    base = Path(root or state_root()).resolve()
    base.mkdir(parents=True, exist_ok=True)
    folder = run_folder(session_id, root=base)
    if folder.exists():
        # A folder that is already there may be ours from a moment ago -- or somebody else's.
        if folder.is_symlink() or _is_reparse(folder) or not folder.is_dir():
            # A junction here would be resolved away by `settled` below and refused for landing
            # outside the state folder -- unless it pointed at a SIBLING session, which lands
            # inside it. Refusing the reparse point itself is the check that does not depend on
            # where the link happens to go.
            raise Refused("the run folder is not a folder we made")
        if any(item.name not in OUR_FILES for item in folder.iterdir()):
            raise Refused("the run folder already holds something that is not ours")
        for name in OUR_FILES:
            if (folder / name).exists():
                _own_file(folder / name)       # before anything reads one of them
        _check_not_rebound(folder, policy)
    folder.mkdir(exist_ok=True)
    settled = folder.resolve()
    if settled.parent != base or settled.name != session_id:
        raise Refused("the run folder must be a direct child of the state folder")
    found = instructions_above(folder)
    if found is not None:
        # Name the kind of file, never its path: nothing about how the machine is arranged goes
        # into a message.
        raise Refused("an instruction file sits above the run folder")
    mcp_config = folder / "mcp.json"
    write_file(mcp_config, json.dumps(config_for(server), ensure_ascii=False))
    settings = folder / "settings.json"
    # --setting-sources "" already keeps user, project and local settings out; this file is the one
    # the session does get, and it carries nothing but leave to call the broker (see settings_for).
    write_file(settings, json.dumps(settings_for(), ensure_ascii=False))
    policy_file, policy_json = None, ""
    if policy is not None:
        # Written here, beside the other two, so the broker reads its rules from the session's own
        # folder rather than from a file somewhere a caller chose. What a valid policy looks like is
        # `broker_policy`'s business; what this checks is that the file still says what we wrote.
        policy_json = json.dumps(policy, ensure_ascii=False)
        policy_file = folder / "policy.json"
        write_file(policy_file, policy_json)
    return Launch(folder=folder, mcp_config=mcp_config, settings=settings, server=server,
                  policy=policy_file, policy_json=policy_json)


#: Names inherited from the process that starts a brokered session. Everything else is dropped.

#: WHY AN ALLOW LIST: reading the installed CLI's own bundle turned up 698
#: environment names it looks at, among them `ANTHROPIC_BASE_URL`, `ANTHROPIC_API_KEY`,
#: `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CONFIG_DIR`, `CLAUDE_MEMORY_STORES`, `CLAUDE_ENV_FILE` and
#: `CLAUDE_CODE_EXTRA_BODY`. A brokered session used to be started with `{**os.environ,...}`, so
#: any one of those, set anywhere in the chain that reaches the panel, would have been inherited --
#: a session pointed at another endpoint, or handed another config directory, without a single flag
#: changing. The flags are checked to the letter and the environment was not looked at at all.

#: This list is deliberately short. What is missing from it does not make the session weaker; it
#: makes it fail to start, which is a loud failure and the one we want.
INHERITED = (
    # Windows needs these to start a process at all.
    "SystemRoot", "SystemDrive", "windir", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
    # Where the CLI finds the account it is already signed in as. A minion
    # session stays on the subscription, so the session has to be able to reach it.
    "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH", "HOME", "ProgramData",
)

#: Set on every brokered session, whatever the machine says.

#: READ OUT OF THE INSTALLED BUNDLE (2.1.207) -- not from memory, and not guessed:
#: CLAUDE_CODE_DISABLE_AUTO_MEMORY `let e=process.env.…; if(ct(e))return!1;` and, in the
#: telemetry beside it, `disabled_by_env_var: ct(…)`.
#: CLAUDE_CODE_DISABLE_CLAUDE_MDS the function that collects instruction files opens with
#: `if(be.CLAUDE_CODE_DISABLE_CLAUDE_MDS) return [];`
#: CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS same shape as auto-memory.
#: `ct(e)` is the truthy test in all three, so "1" is the value each one wants.

#: WHAT THIS CHANGES ABOUT `--bare`: the open question was that `--bare` looked like the
#: only documented switch for auto-memory and CLAUDE.md discovery, and it takes auth from an API key
#: only. These three do the same narrowing WITHOUT touching auth -- so the subscription stays, which
#: is what a minion session needs. `--bare` remains refused.

#: SAID PLAINLY: a name in a bundle and a line of minified source are evidence of intent, not of
#: behaviour. That the memory and the instruction files really stay out is what the canary's third
#: question measures, and it has not been measured with these set.
IMPOSED = {
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",   # measured four account servers become none
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1",
}


def env(source: dict[str, str] | None = None) -> dict[str, str]:
    """The COMPLETE environment a brokered session runs with -- not a patch over `os.environ`.

    Callers pass this as the whole `env=`. Anything the machine happens to have set that is not in
    `INHERITED` does not reach the session.
    """
    source = os.environ if source is None else source
    kept = {name: source[name] for name in INHERITED if name in source}
    return {**kept, **IMPOSED}


def check_env(candidate: dict[str, str]) -> None:
    """Refuse an environment that is not the locked one.

    `env()` is easy to call and just as easy to spread over `os.environ` by habit -- which is the
    mistake this whole section exists because of. So the shape is checked too, the way the command
    is: a caller that widens the environment is refused rather than trusted to have been careful.
    """
    extra = sorted(set(candidate) - set(INHERITED) - set(IMPOSED))
    if extra:
        raise Refused(f"the session environment carries names it must not: {extra}")
    for name, value in IMPOSED.items():
        if candidate.get(name) != value:
            raise Refused(f"{name} must be {value!r} in a brokered session")


def _flags(cmd: list[str], start: int) -> dict[str, list[str]]:
    """Read the command as flags, refusing anything that is not one of ours.

    An allow list, not a deny list: a flag nobody thought of is refused because it is not in the
    table, rather than allowed because it is not in a list of bad ones.
    """
    seen: dict[str, list[str]] = {}
    at = start
    while at < len(cmd):
        token = cmd[at]
        if not token.startswith("-"):
            raise Refused("a brokered command carries flags only -- the words go on stdin")
        if "=" in token:
            raise Refused("a flag written as --flag=value is not accepted here")
        if token not in ALLOWED:
            raise Refused(f"{token} is not part of a brokered command")
        if token in seen:
            raise Refused(f"{token} appears more than once")
        takes = ALLOWED[token]
        values = cmd[at + 1:at + 1 + takes]
        if len(values) != takes:
            raise Refused(f"{token} is missing its value")
        if takes and token in PINNED and values[0] != PINNED[token]:
            raise Refused(f"{token} must be {PINNED[token]!r}")
        # A value that looks like a flag is a value that ate one -- except the role's note, which is
        # free text the panel wrote.
        if takes and token != "--append-system-prompt" and values[0].startswith("--"):
            raise Refused(f"{token} was given a flag instead of a value")
        seen[token] = values
        at += 1 + takes
    return seen


def verify(cmd: list[str], launch: Launch, engine: list[str] | None = None) -> None:
    """Refuse a command that is not the locked one. Called by `build`, and callable again after.

    `engine` is the trusted prefix the command was built from. Passing it pins where the flags
    start; without it the first token is taken as the engine, which is enough for a caller checking
    a command it already holds but not enough to trust a command from somewhere else.
    """
    if not cmd:
        raise Refused("empty command")
    for arg in cmd:
        if any(ch in arg for ch in ("\n", "\r", "\x00")):
            raise Refused("no argument may contain a line break")
    if engine is not None:
        if list(cmd[:len(engine)]) != list(engine):
            raise Refused("this command was not built for that engine")
        start = len(engine)
    else:
        start = 1
    if Path(cmd[0]).name.lower() in ("cmd", "cmd.exe"):
        # The shim ends the command line at the first newline; a lock that can be dropped by a
        # quotation mark is not a lock. A brokered session refuses to start that way at all.
        raise Refused("a brokered session does not start through the shim")
    seen = _flags(cmd, start)
    for flag, value in REQUIRED:
        if flag not in seen:
            raise Refused(f"missing {flag}")
        if value is not None and seen[flag][:1] != [value]:
            raise Refused(f"{flag} must be {value!r}")
    for bad in FORBIDDEN:
        if bad in seen:
            raise Refused(f"{bad} widens a brokered session")
    if ("--session-id" in seen) == ("--resume" in seen):
        raise Refused("a turn either opens a session or resumes one")
    if seen.get("--mcp-config", []) != [str(launch.mcp_config)]:
        raise Refused("--mcp-config must be the session's own file")
    if seen.get("--settings", []) != [str(launch.settings)]:
        raise Refused("--settings must be the session's own file")
    if "--effort" in seen and seen["--effort"][0] not in model_choices.EFFORTS:
        # A free word would be a free word on the engine's command line; the level is one of ours.
        raise Refused("--effort must be a thinking level by name")
    _check_files(launch)


def _check_files(launch: Launch) -> None:
    """The two files as they are on disk right now, not as they were written."""
    for file in (launch.mcp_config, launch.settings, launch.policy):
        if file is not None:
            _own_file(file)            # the file itself, before what it says
    try:
        config = json.loads(launch.mcp_config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("the broker config cannot be read") from None
    if launch.server and config != config_for(launch.server):
        # Not "is there a server called vault": is this the broker this launch was prepared with.
        raise Refused("the broker config is not the one this session was prepared with")
    if list(config.get("mcpServers", {})) != [SERVER_NAME]:
        raise Refused("the broker must be the only tool server")
    try:
        settings = json.loads(launch.settings.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("the session settings cannot be read") from None
    if settings != settings_for():
        # Whole-object equality, like the broker config above: a file that merely *contains* the
        # three tools could also contain a hook, a permission mode, or a fourth name.
        raise Refused("the session's settings are not the locked ones")
    if launch.policy is not None:
        # The identity in the broker command is pinned by the config above, but the FOLDER that
        # identity gets is in this file -- so a swap here serves another minion's folder under the
        # right name, and every other check still passes.
        try:
            written = json.loads(launch.policy.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Refused("the session policy cannot be read") from None
        if written != json.loads(launch.policy_json):
            raise Refused("the session policy is not the one this session was prepared with")


#: The same check, under a name another module may call. `brokered_codex` verifies its own command
#: shape but the prepared files are these files, written by `prepare` here, so there is one checker
#: for them and not a second one that can drift.
def verify_files(launch: Launch) -> None:
    """The prepared files as they are on disk right now, not as they were written."""
    _check_files(launch)


def build(engine: list[str], launch: Launch, *, session_id: str, model: str | None = None,
          effort: str | None = None, note: str | None = None, resume: bool = False,
          brokered_sessions: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """The command that starts a brokered turn. The words are not in it -- they go on stdin.

    RESUME: a session that was ever open with built-in tools already holds what those tools read,
    and resuming replays it. So only a session this mode opened may be resumed; anything else is
    refused rather than quietly started fresh.
    """
    session_id = _named(session_id)
    if resume and session_id not in set(brokered_sessions):
        raise Refused("only a session opened brokered can be resumed")
    cmd = [*engine, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
           "--verbose", "--include-partial-messages",
           "--tools", "", "--mcp-config", str(launch.mcp_config), "--strict-mcp-config",
           "--setting-sources", "", "--settings", str(launch.settings),
           "--disable-slash-commands"]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    if note:
        # The role's rules, from the panel and not from the model. Flattened to one line because
        # `verify` refuses a line break anywhere in the command -- the rule a live turn settled.
        cmd += ["--append-system-prompt", " ".join(str(note).split())]
    cmd += (["--resume", session_id] if resume else ["--session-id", session_id])
    verify(cmd, launch, engine)
    return cmd


def check_init(event: dict) -> None:
    """The engine's first event says what the session really has. Anything else: stop the process.

    A SECOND LOOK, NOT A GATE: this event arrives after the session has
    started, so whatever a wrong command allowed may already have happened. It catches a flag an
    update renamed or a wrapper that dropped arguments; it does not prevent anything. `verify` is
    the check that runs before the process does.
    """
    if event.get("type") != "system" or event.get("subtype") != "init":
        raise Refused("the engine did not report its tools first")
    tools = sorted(event.get("tools") or [])
    # The box's tool is the one the broker offers only to a minion with a boxed skill; without one
    # the session simply lacks it (without this, such a minion was refused).
    if tools not in (sorted(TOOLS), sorted(set(TOOLS) - {BOX_TOOL})):
        extra = sorted(set(tools) - set(TOOLS))
        raise Refused(f"the session has tools it must not have: {extra}" if extra
                      else "the session is missing the broker's tools")
    servers = [s.get("name") for s in event.get("mcp_servers") or []]
    if servers != [SERVER_NAME]:
        raise Refused("the broker is not the only tool server")
    # What the session DISCOVERED by itself (measured live on a machine
    # with skills and plugins installed): skills [] · slash_commands [] · plugins = the two
    # the engine ships. Anything more is the machine's own setup leaking into a locked session.
    # `agents` is not checked: without the Agent tool -- and `tools` above is exact -- a listed
    # agent cannot be started.
    for field in ("skills", "slash_commands"):
        if event.get(field):
            raise Refused(f"the session found {field} nobody gave it")
    for plugin in event.get("plugins") or []:
        entry = plugin if isinstance(plugin, dict) else {"name": str(plugin)}
        if entry.get("path") != "builtin" or entry.get("name") not in BUILTIN_PLUGINS:
            raise Refused(f"the session loaded a plugin nobody gave it: {entry.get('name')}")


def feed(prompt: str) -> str:
    """What to write on stdin to start the turn -- the same shape the panel's driver uses."""
    message = {"type": "user", "message": {"role": "user",
               "content": [{"type": "text", "text": prompt}]}}
    return json.dumps(message, ensure_ascii=False) + "\n"
