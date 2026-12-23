r"""Running the connectors a minion was given -- the core half of connectors.py.

Step 2 of the two-installers plan: the action gate classifies every mcp__ call with tool_kind, and
every session start asks for config_file and blocked. Those are the core's, in both editions. The
store half -- the registry search, icons, handing a connector out, the plugin markets -- stays in
connectors.py, which ships with the programmers' edition only and re-exports these names, so no
caller of connectors.* changes.

This module reads the settings and the checked details; it never goes to the network.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Iterable

import settings as app_settings
import instance

ROOT = Path(__file__).resolve().parent
STORE = instance.state_dir() / "connectors-store"      # per-minion files and the checked details; out of git
SECTION = "connectors"                 # settings.json: {minion id: [server names]}
KINDS_SECTION = "connector_tools"      # settings.json: {connector name: {tool: "read" | "action" | "paid"}}


def key(name: str) -> str:
    """A name both tools accept as a server name."""
    return (re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "connector")[:60]


def _known() -> dict[str, Any]:
    try:
        data = json.loads((STORE / "known.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_known(known: dict[str, Any]) -> None:
    STORE.mkdir(exist_ok=True)
    (STORE / "known.json").write_text(json.dumps(known, ensure_ascii=False, indent=2), encoding="utf-8")


def assignments() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for minion, held in app_settings.section(SECTION).items():
        if isinstance(held, list):
            out[str(minion)] = [str(n) for n in held if isinstance(n, str)]
    return out


def blocked(family: Iterable) -> set[str]:
    """Minions that never get a connector. None in the open edition: there is no Claude-only lock."""
    return set()


# A connector whose tools are fixed in code rather than by the settings: name -> {tool: "read" | "action"}.
# Groo ships none; the gate reads this table, so a built-in tool server would be declared here.
FIXED_TOOLS: dict[str, dict[str, str]] = {}
# Tools the gate counts per day across all agents (connector -> tool names), with the cap from settings.
DAILY_CAPPED: dict[str, set[str]] = {}
DAILY_CAP = 15
DAILY_CAP_MOST = 200


def daily_cap(connector: str, tool: str) -> int | None:
    if tool not in DAILY_CAPPED.get(connector, set()):
        return None
    held = app_settings.section("mail").get("daily_cap", DAILY_CAP)
    if isinstance(held, bool) or not isinstance(held, int) or not 0 <= held <= DAILY_CAP_MOST:
        return DAILY_CAP
    return held


def facts(minion_id: str, connector: str, tool: str, tool_input: Any) -> dict[str, Any] | None:
    """What the approval paper shows beside a call's input, read by the program rather than said by the
    agent. None means the paper shows the input alone; raising action_gate.Unshown refuses the call."""
    return None


CLIENT_ID =re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,199}$")


def _oauth(one: dict[str, Any]) -> dict[str, Any] | None:
    """The OAuth client a connector signs in with: its public id and the local callback port, and
    nothing else. A secret is never written here -- Claude Code keeps it, asked for when the
    connector is signed in."""
    raw = one.get("oauth")
    if not isinstance(raw, dict):
        return None
    client, port = raw.get("clientId"), raw.get("callbackPort")
    if not (isinstance(client, str) and CLIENT_ID.match(client)):
        return None
    out: dict[str, Any] = {"clientId": client}
    if isinstance(port, int) and not isinstance(port, bool) and 1024 <= port <= 65535:
        out["callbackPort"] = port
    return out


#: Tool servers the program runs itself, by connector name -> the function that gives the command
#: (Gmail's mail broker). An edition hands these in (edition_programmers.install); the
#: core names none, so an edition that hands none has none -- the entry is skipped, never guessed.
LOCAL: dict[str, Callable[[], list[str]]] = {}
#: The agent's own folder, set by the hub: a local tool server is told it with --folder, so
#: the mail broker can read the agent's companies board and allow a draft only to an address from there
#: or from a mail it read. None, or "", and no --folder is passed.
FOLDER_OF: Callable[[str], str] | None = None
#: Local tool servers a minion gets without being given them, while its folder says so: name -> the test
#: on the folder (the CV tools, for an agent with a companies board). Handed in by an edition
#: like LOCAL; a name here and not in LOCAL serves nothing.
AUTO: dict[str, Callable[[str], bool]] = {}


def _folder(minion_id: str) -> str:
    try:
        return FOLDER_OF(minion_id) if FOLDER_OF else ""
    except Exception as why:              # noqa: BLE001 -- no folder is a broker that allows less
        print(f"[mcp] folder of {minion_id}: {why}", flush=True)
        return ""


def _auto(minion_id: str) -> list[str]:
    folder = _folder(minion_id) if AUTO else ""
    out = []
    for name, test in AUTO.items():
        try:
            if folder and name in LOCAL and test(folder):
                out.append(name)
        except Exception as why:          # noqa: BLE001 -- a test that cannot answer gives nothing
            print(f"[mcp] {name} for {minion_id}: {why}", flush=True)
    return out


def names_for(minion_id: str) -> list[str]:
    """The connectors a minion has: the ones given to it, then the automatic ones."""
    given = assignments().get(minion_id, [])
    return given + [n for n in _auto(minion_id) if n not in given]


def servers_for(minion_id: str) -> list[dict[str, Any]]:
    """The connectors one minion's sessions load, from the details checked when they were given."""
    known = _known()
    out = []
    auto = set(_auto(minion_id))
    for name in names_for(minion_id):
        one = known.get(name)
        # A name the program serves itself is served by it, whatever an older entry says -- Gmail given
        # was Google's preview connector, and must not go on starting it.
        if name in LOCAL or (isinstance(one, dict) and one.get("transport") == "stdio"):
            if name not in LOCAL or not (isinstance(one, dict) or name in auto):
                continue
            command = LOCAL[name]()
            folder = _folder(minion_id)
            if folder:
                command = command + ["--folder", str(folder)]
            out.append({"key": key(name), "type": "stdio", "command": command[0], "args": command[1:]})
            continue
        if isinstance(one, dict) and one.get("url", "").startswith("https://") and one.get("transport") in ("http", "sse"):
            server: dict[str, Any] = {"key": key(name), "type": one["transport"], "url": one["url"]}
            oauth = _oauth(one)
            if oauth:
                server["oauth"] = oauth
            out.append(server)
    return out


def config_file(minion_id: str) -> Path | None:
    """The minion's --mcp-config file for Claude, written fresh; None when it has no connectors."""
    servers = servers_for(minion_id)
    path = STORE / f"mcp-{key(minion_id)}.json"
    if not servers:
        return None
    STORE.mkdir(exist_ok=True)
    path.write_text(json.dumps({"mcpServers": {s["key"]: {k: s[k] for k in ("type", "url", "oauth", "command", "args") if k in s}
                                               for s in servers}}, indent=2), encoding="utf-8")
    return path


def codex_overrides(minion_id: str) -> list[str]:
    """The same connectors as Codex config overrides. Codex speaks streamable HTTP only."""
    out = []
    for s in servers_for(minion_id):
        if s["type"] == "http":
            out += ["-c", f"mcp_servers.{s['key']}.url={json.dumps(s['url'])}"]
    return out


def tool_kind(minion_id: str, tool: str) -> tuple[str, str, str] | None:
    """The gate's classification of one mcp__ call (action_gate.py): (connector, tool, kind), or None.

    The kind is what the user's settings say, never what the connector says about itself. None when
    the connector was not given to this minion, or the tool has no kind yet -- and None is a no."""
    kinds = app_settings.section(KINDS_SECTION)
    for server in servers_for(minion_id):
        prefix = f"mcp__{server['key']}__"
        if not tool.startswith(prefix):
            continue
        short = tool[len(prefix):]
        for name in names_for(minion_id):
            if key(name) == server["key"]:
                table = FIXED_TOOLS.get(name, kinds.get(name))
                kind = table.get(short) if isinstance(table, dict) else None
                return (name, short, kind) if kind in ("read", "action", "paid") else None
    return None
