r"""Claude, started by the Agent SDK instead of by us.

WHY:
starting `claude.exe` as a child process of our own collides with section 3 of Anthropic's consumer
terms, and programmatic use is sanctioned through the Agent SDK. This file is where the SDK starts
the engine. Everything above it -- the driver, the bridge, the brokered mode, the services -- builds
the command it always built and reads the lines it always read.

WHY A WORKER, AND NOT THE SDK INSIDE THE SERVER (read out of claude-agent-sdk 0.2.158):
  * The SDK starts the engine with `{**os.environ,...}` -- the whole environment of whoever calls
    it; `options.env` can add a name and never take one away. The brokered mode's promise is a
    COMPLETE environment (brokered.env). In here `os.environ` already IS that environment, because
    the bridge started this process with it. A process has two inputs, not one.
  * Stop ends a process tree (proctree). This worker is the root of it and the engine a child.
  * The SDK passes no CREATE_NO_WINDOW. This worker is started hidden and the engine inherits that.
  * The SDK is async and the server is threads. The worker owns its own loop.

WHAT IT TAKES: the engine's own flags, read against an allow list (FLAGS). A flag that is not in it
stops the turn rather than being dropped -- a dropped flag is a lock that silently is not there.

WHAT IT GIVES: the engine's output lines as the engine wrote them (`Checked.read_messages`), so
`translate()` and `brokered.check_init` see what they always saw. A service that asked for `json` or
`text` gets that, the way the engine itself would have printed it.

WHAT IS CHECKED BEFORE THE ENGINE STARTS (`Checked._build_command`): the command the SDK actually
built, read back and compared with the flags this worker was given. The SDK may add its three
transport flags and nothing else; anything more or less refuses the launch. brokered.verify still
runs in the bridge on the command it was always shown -- this is the same promise one step further
down, where the process is really started.

SAID PLAINLY: `SubprocessCLITransport` is not part of the SDK's public surface (only `Transport` is).
Subclassing it is what lets the check sit before the spawn instead of after it. The version is
pinned in requirements.txt, and tests/test_sdk_worker.py builds the SDK's command for each of our
three shapes -- so an SDK that moves a flag fails a test here before it runs a minion.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, AsyncIterator, Callable

#: How many values a flag takes. MANY: every following token up to the next flag.
MANY = -1
FLAGS = {
    "-p": 0, "--verbose": 0, "--include-partial-messages": 0, "--strict-mcp-config": 0,
    "--disable-slash-commands": 0,
    "--input-format": 1, "--output-format": 1, "--model": 1, "--append-system-prompt": 1,
    "--session-id": 1, "--resume": 1, "--mcp-config": 1, "--settings": 1, "--setting-sources": 1,
    "--effort": 1,
    "--json-schema": 1, "--add-dir": 1, "--plugin-dir": 1,
    "--tools": MANY, "--allowedTools": MANY,
}
#: The only flags that may appear more than once.
REPEATED = ("--add-dir", "--plugin-dir")
#: Flags that tell THIS worker how to talk, not the engine what to be. The SDK always talks
#: stream-json both ways; the worker turns that into what the caller asked for.
OURS = ("-p", "--input-format", "--output-format", "--verbose")
#: What the SDK adds to every command on its own. Anything else it adds is refused.
SDK_ADDS = {"--output-format": ["stream-json"], "--input-format": ["stream-json"], "--verbose": []}
#: A single line the engine writes can be a whole file read back as a tool result. The SDK's own
#: default is 1 MB, and the bridge before it had no limit -- a turn must not start failing on a
#: big file just because the reader changed.
BUFFER = 64 * 1024 * 1024


class Refused(RuntimeError):
    """The worker will not start the engine this way. The message can reach the user."""


def parse(argv: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    """The flags, as {flag: values}, and the words that belong to no flag.

    An allow list: a flag nobody thought of is refused, not passed along. `--flag=value` is refused
    too -- nothing we build writes it, so something that does was not built by us.
    """
    seen: dict[str, list[str]] = {}
    loose: list[str] = []
    at = 0
    while at < len(argv):
        token = argv[at]
        if not token.startswith("-") or token == "-":
            loose.append(token)
            at += 1
            continue
        if "=" in token or token not in FLAGS:
            raise Refused("unknown option in the engine command")
        if token in seen and token not in REPEATED:
            raise Refused("repeated option in the engine command")
        takes = FLAGS[token]
        if takes == MANY:
            values = []
            at += 1
            while at < len(argv) and not argv[at].startswith("-"):
                values.append(argv[at])
                at += 1
        else:
            values = argv[at + 1:at + 1 + takes]
            if len(values) != takes:
                raise Refused("an option in the engine command is missing its value")
            at += 1 + takes
        seen.setdefault(token, []).extend(values)
    if len(loose) > 1:
        raise Refused("the engine command carries more than one prompt")
    return seen, loose


def _names(values: list[str]) -> list[str]:
    """A tool list as the SDK will write it: joined by commas. So a name with a comma in it cannot
    be passed faithfully, and is refused rather than split into two tools nobody granted."""
    names = [v for v in values if v != ""]
    if any("," in n for n in names):
        raise Refused("a tool name has a comma in it")
    return names


def options(flags: dict[str, list[str]], cwd: str):
    """The same session, said as SDK options."""
    from claude_agent_sdk import ClaudeAgentOptions

    one = lambda flag: flags[flag][0] if flag in flags else None          # noqa: E731
    # Claude Code's own system prompt, and the role's note after it -- never None: the SDK reads
    # None as "no system prompt at all" and starts the engine with `--system-prompt ""`.
    # snapshot False: the note changes between turns, and from 2.1.257 a resumed session keeps the
    # prompt of its first turn unless told not to. Rebuilt every turn is how 2.1.207 always behaved.
    prompt: dict[str, Any] = {"type": "preset", "preset": "claude_code", "snapshot": False}
    if "--append-system-prompt" in flags:
        prompt["append"] = one("--append-system-prompt")
    made = ClaudeAgentOptions(
        system_prompt=prompt,
        cwd=cwd,
        model=one("--model"),
        effort=one("--effort"),
        resume=one("--resume"),
        session_id=one("--session-id"),
        add_dirs=list(flags.get("--add-dir", [])),
        plugins=[{"type": "local", "path": p} for p in flags.get("--plugin-dir", [])],
        mcp_servers=one("--mcp-config") or {},
        strict_mcp_config="--strict-mcp-config" in flags,
        settings=one("--settings"),
        include_partial_messages="--include-partial-messages" in flags,
        max_buffer_size=BUFFER,
    )
    if "--tools" in flags:
        made.tools = _names(flags["--tools"])
    if "--allowedTools" in flags:
        made.allowed_tools = _names(flags["--allowedTools"])
    if "--setting-sources" in flags:
        made.setting_sources = [s for s in one("--setting-sources").split(",") if s]
    if "--json-schema" in flags:
        made.output_format = {"type": "json_schema", "schema": json.loads(one("--json-schema"))}
    if "--disable-slash-commands" in flags:
        made.extra_args = {"disable-slash-commands": None}
    return made


def service_options(cwd: str):
    """A control-only SDK session: no account connectors, settings, tools, or inherited MCP."""
    from claude_agent_sdk import ClaudeAgentOptions

    return ClaudeAgentOptions(tools=[], setting_sources=[], mcp_servers={}, strict_mcp_config=True,
                              env={"ENABLE_CLAUDEAI_MCP_SERVERS": "false"}, cwd=cwd)


def _normal(argv: list[str]) -> dict[str, Any]:
    """The SDK's command read as {flag: values}: `--flag=value` and `--flag value` alike, tool lists
    split on their commas, the schema as the object it spells. For comparing, never for running."""
    zero = {"--verbose", "--include-partial-messages", "--strict-mcp-config",
            "--disable-slash-commands"}
    seen: dict[str, Any] = {}
    at = 0
    while at < len(argv):
        token = argv[at]
        if not token.startswith("--"):
            raise Refused("the SDK command has a value with no option")
        flag, eq, value = token.partition("=")
        if eq:
            values, at = [value], at + 1
        elif flag in zero:
            values, at = [], at + 1
        else:
            if at + 1 >= len(argv):
                raise Refused("the SDK command has an option with no value")
            values, at = [argv[at + 1]], at + 2
        if flag in ("--tools", "--allowedTools"):
            values = [v for v in values[0].split(",") if v]
        elif flag == "--json-schema":
            values = [json.loads(values[0])]
        if flag in seen and flag not in REPEATED:
            raise Refused("the SDK command repeats an option")
        seen.setdefault(flag, []).extend(values)
    return seen


def expected(flags: dict[str, list[str]]) -> dict[str, Any]:
    """What the SDK's command must say, given ours: ours, less the worker's own talk, plus its three."""
    want: dict[str, Any] = {}
    for flag, values in flags.items():
        if flag in OURS:
            continue
        if flag in ("--tools", "--allowedTools"):
            values = _names(values)
        elif flag == "--json-schema":
            values = [json.loads(values[0])]
        want[flag] = list(values)
    if not want.get("--allowedTools", True):
        del want["--allowedTools"]    # an empty grant is not written at all
    return {**want, **SDK_ADDS}


def check(sdk_argv: list[str], want: dict[str, Any]) -> None:
    """Refuse the launch unless the SDK is about to run exactly the session we were given."""
    got = _normal(sdk_argv)
    if got != want:
        extra = sorted(set(got) - set(want))
        missing = sorted(set(want) - set(got))
        # The flag names are the engine's, not paths -- they say what moved without saying where.
        changed = sorted(f for f in set(got) & set(want) if got[f] != want[f])
        print(f"the SDK command differs -- extra: {extra} · missing: {missing} · changed: {changed}",
              file=sys.stderr, flush=True)
        raise Refused("the SDK built a command other than the one asked for -- the engine was not started")


def _transport_class():
    from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport

    class Checked(SubprocessCLITransport):
        """The SDK's own transport, with our check before the spawn and our copy of every line."""

        def __init__(self, prompt, options, *, want: dict[str, Any],
                     out: Callable[[dict], None]) -> None:
            super().__init__(prompt=prompt, options=options)
            self._want = want
            self._out = out

        def _build_command(self) -> list[str]:
            cmd = super()._build_command()
            check(cmd[1:], self._want)
            return cmd

        def read_messages(self) -> AsyncIterator[dict[str, Any]]:
            return self._copy(super().read_messages())

        async def _copy(self, source: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
            async for message in source:
                self._out(message)
                yield message

    return Checked


def user(text: str) -> dict[str, Any]:
    """One message from the user, in the shape the engine reads on stdin."""
    return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


class Output:
    """The engine's lines, as the caller asked for them."""

    def __init__(self, mode: str, write: Callable[[str], None]) -> None:
        self.mode = mode
        self.write = write
        self.result: dict[str, Any] | None = None

    def __call__(self, message: dict[str, Any]) -> None:
        kind = str(message.get("type") or "")
        if kind.startswith("control_"):
            return                          # the SDK's own conversation with the engine
        if kind == "result":
            self.result = message
        if self.mode == "stream-json":
            self.write(json.dumps(message, ensure_ascii=False) + "\n")

    def finish(self) -> int:
        """Print what a `json` or `text` caller waits for, and the exit the engine would have given."""
        if self.mode == "json" and self.result is not None:
            self.write(json.dumps(self.result, ensure_ascii=False) + "\n")
        elif self.mode == "text" and self.result is not None:
            self.write(str(self.result.get("result") or "") + "\n")
        failed = self.result is None or self.result.get("is_error")
        return 1 if failed else 0


async def _prompts(loose: list[str], stream: bool) -> AsyncIterator[dict[str, Any]]:
    """What the user said: on the command line (a service's one question), or on stdin -- read only
    once it is there, which is what lets a warm worker start the engine before the user has finished."""
    import anyio

    if loose:
        yield user(loose[0])
        return
    if not stream:
        yield user(await anyio.to_thread.run_sync(sys.stdin.read))
        return
    while True:
        line = await anyio.to_thread.run_sync(sys.stdin.readline)
        if not line:
            return
        if line.strip():
            yield json.loads(line)


async def run(argv: list[str], write: Callable[[str], None]) -> int:
    from claude_agent_sdk import query

    flags, loose = parse(argv)
    out = Output((flags.get("--output-format") or ["text"])[0], write)
    stream = (flags.get("--input-format") or [""])[0] == "stream-json"
    made = options(flags, os.getcwd())
    prompts = _prompts(loose, stream)
    transport = _transport_class()(prompts, made, want=expected(flags), out=out)
    async for _ in query(prompt=prompts, options=made, transport=transport):
        pass                                # every line was already copied out as it was read
    return out.finish()


async def usage(write: Callable[[str], None]) -> int:
    """The plan's usage, and nothing else: `get_usage` with `skip_behaviors` (plan_usage.py).

    No prompt is ever sent, so no turn is spent -- measured 2.9 s, cost 0. The engine
    starts with no tool, no settings file and no tool server, in an empty folder, because the only
    thing asked of it is one control request. `_query` is the SDK's own handle for control requests;
    the SDK has no public method for this one yet (the engine calls it EXPERIMENTAL).
    """
    import tempfile
    from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

    with tempfile.TemporaryDirectory(prefix="plan-usage-", ignore_cleanup_errors=True) as where:
        client = ClaudeSDKClient(options=service_options(where))
        await client.connect()
        try:
            answer = await client._query._send_control_request({"subtype": "get_usage", "skip_behaviors": True})
        finally:
            await client.disconnect()
    write(json.dumps(answer, ensure_ascii=False) + "\n")
    return 0


async def models(write: Callable[[str], None]) -> int:
    """The models this engine offers, and nothing else: `get_server_info`'s `models` (model_list.py).

    Measured no prompt, nothing spent -- the list is part of the answer every session
    gets when it opens. Each row is the engine's own: its value, name, description, and the thinking
    levels it takes. Started like `usage`: no tool, no settings file, no tool server, an empty folder.
    """
    import tempfile
    from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

    with tempfile.TemporaryDirectory(prefix="model-list-", ignore_cleanup_errors=True) as where:
        client = ClaudeSDKClient(options=service_options(where))
        await client.connect()
        try:
            info = await client.get_server_info() or {}
        finally:
            await client.disconnect()
    write(json.dumps({"models": info.get("models") or []}, ensure_ascii=False) + "\n")
    return 0


def main() -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    # The engine it runs is the one bundled with this exact SDK, so asking it its version is one
    # more 226 MB process started per turn to learn nothing.
    os.environ["CLAUDE_AGENT_SDK_SKIP_VERSION_CHECK"] = "1"

    def write(text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    import anyio
    try:
        if sys.argv[1:] == ["--usage"]:
            return anyio.run(usage, write)
        if sys.argv[1:] == ["--models"]:
            return anyio.run(models, write)
        return anyio.run(run, sys.argv[1:], write)
    except Refused as why:
        print(str(why), file=sys.stderr, flush=True)
        return 2
    except Exception as why:                  # noqa: BLE001 -- the bridge reads stderr and exit
        # The kind of failure and not its text: the bridge hands stderr to the panel as it is, and
        # the SDK's own messages name the engine's path (no path on any screen). The
        # engine's own stderr is this process's stderr, so what it said still arrives.
        print(f"could not start the engine ({type(why).__name__})", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
