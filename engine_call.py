r"""One narrow way for the program's own services to ask the engine something.

WHY. The brokered lock goes through
`bridge`, and the bridge is not the only place this program starts an engine. The inbox sorter and
the icon designer each build their own command and each spawn with `{**os.environ}` inherited whole.
So "the panel is locked" was true of the conversation and not of the program: the sorter's command
carried `--tools ""`, which the CLI's own help says removes the BUILT-IN set only -- the account's
MCP servers, the auto-memory, the CLAUDE.md above the working directory and every `ANTHROPIC_*` name
on the machine were all still in reach. The icon designer did not even carry `--tools ""`, though
its comment said "no tools".

Neither of those is a leak anybody measured. They are a promise the program was not keeping, and the
answer is one door instead of three.

WHAT A SERVICE CALL IS
  One question, one answer, no tools, no session, no memory, and no folder of its own to read. The
  sorter deciding where a file goes and the designer drawing a grid are both exactly that: the words
  go in, a decision comes back, and nothing on disk is touched by the engine at either end.

WHAT THIS IS NOT
  Not the brokered mode. A service has no tools at all, so it needs no broker and no policy -- and
  it is not a minion, so nothing here reads the registry. It borrows the brokered mode's environment
  allow list because the narrowing is the same narrowing, not because it is the same thing.

  And not a sandbox: the process is the user's, like every other. What this controls is what the
  engine is handed, not what the machine would let it do.

MEASURED (`--version`, rc=0, 2.1.207, no model call): the four flags below parse together
and `--strict-mcp-config` is accepted without `--mcp-config` -- which is how a service says "no tool
servers at all" rather than naming an empty file. What an accepted flag DOES at runtime is a
different question, and only a live turn answers it.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import brokered
import proctree
from brokered import Refused

#: What every service call carries, whatever else it asks for.

#: --tools "" no built-in tools. A service that needs one is not a service call.
#: --strict-mcp-config no tool servers: not the account's, not the project's, not the user's.
#: --setting-sources "" no user, project or local settings, so no hooks and no plugins.
#: --disable-slash-commands the CLI's own words for this flag are "Disable all skills".
FLAGS = ("--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands")

#: Flags that would undo the point of the above. Checked by `verify` so a service that grows a
#: feature cannot grow a hole with it.
FORBIDDEN = ("--allowedTools", "--allowed-tools", "--dangerously-skip-permissions",
             "--allow-dangerously-skip-permissions", "--add-dir", "--agents", "--plugin-dir",
             "--plugin-url", "--permission-mode", "--ide", "--continue", "-c", "--resume",
             "--worktree", "-w", "--fork-session", "--mcp-config")


def env(source: dict[str, str] | None = None) -> dict[str, str]:
    """The COMPLETE environment a service call runs with -- not a patch over `os.environ`.

    The same allow list a brokered session gets (`brokered.INHERITED` + `IMPOSED`), for the same
    reasons, spelled in one place so the two cannot drift: the auto-memory, the CLAUDE.md collector
    and the git instructions are switched off, the account's MCP servers stay out, and no
    `ANTHROPIC_BASE_URL` or `CLAUDE_CONFIG_DIR` from anywhere in the chain is inherited.
    """
    return brokered.env(source)


def folder() -> Path:
    """An empty folder to start a service call in.

    A service reads nothing from disk, so the working directory has only one job left: to be a place
    with no instruction file above it. The minion's own folder is a poor choice for that -- it is
    inside the vault, under `CLAUDE.md` -- and `CLAUDE_CODE_DISABLE_CLAUDE_MDS` is one rename away
    from silently doing nothing, which is not something to rest a promise on.
    """
    made = Path(brokered.state_root()).parent / "service"
    made.mkdir(parents=True, exist_ok=True)
    found = brokered.instructions_above(made)
    if found is not None:
        # Name the kind of file, never its path.
        raise Refused("an instruction file sits above the service folder")
    return made


def command(engine: list[str], *rest: str) -> list[str]:
    """A service command: the engine, this mode's flags, and whatever the service itself asks for."""
    made = [*engine, *FLAGS, *rest]
    verify(made, engine)
    return made


def verify(cmd: list[str], engine: list[str] | None = None) -> None:
    """Refuse a service command that is missing the narrowing or carrying a widening flag.

    A smaller check than `brokered.verify`, on purpose: a service call has no session to protect and
    no policy to bind, so what matters is that it stays tool-less. A deny list here rather than an
    allow list because services legitimately differ -- one asks for a schema, another for a system
    prompt -- and pinning their shapes would only make this a second place to edit them.
    """
    if not cmd:
        raise Refused("empty command")
    if engine is not None and list(cmd[:len(engine)]) != list(engine):
        raise Refused("this command was not built for that engine")
    if Path(cmd[0]).name.lower() in ("cmd", "cmd.exe"):
        # The shim ends the command line at the first newline, dropping every flag after it.
        raise Refused("a service call does not start through the shim")
    for flag, value in _wanted():
        if flag not in cmd:
            raise Refused(f"a service call must carry {flag}")
        if value is not None and cmd[cmd.index(flag) + 1:cmd.index(flag) + 2] != [value]:
            raise Refused(f"{flag} must be {value!r} in a service call")
    for bad in FORBIDDEN:
        if bad in cmd:
            raise Refused(f"{bad} does not belong in a service call")


def _wanted() -> tuple[tuple[str, str | None], ...]:
    """FLAGS read as (flag, value) pairs, so the list above stays the only place they are written."""
    pairs, at = [], 0
    while at < len(FLAGS):
        takes = at + 1 < len(FLAGS) and not FLAGS[at + 1].startswith("-")
        pairs.append((FLAGS[at], FLAGS[at + 1] if takes else None))
        at += 2 if takes else 1
    return tuple(pairs)


def spawn(**over) -> dict:
    """The keyword arguments every service spawn shares.

    One place, for the same reason `bridge._env()` is one place: a second spawn written later copies
    the call, and a copy that forgets `env=` inherits the machine -- which is the whole finding.
    """
    return {"cwd": str(folder()), "env": env(), **proctree.hidden(), **over}
