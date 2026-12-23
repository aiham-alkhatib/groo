r"""One minion, one process, one session.

Each minion uses its selected driver, working directory and session id.
Separate sessions prevent accidental conversation reuse; they do not by
themselves enforce filesystem isolation. Read/write boundaries depend on the
configured runtime sandbox and require verification for each environment.

Protocol, confirmed by experiment against claude 2.1.237:

    system/init once, at startup
    assistant + text what the minion says -> spoken
    assistant + tool_use what it is doing -> shown, never spoken
    system/task_summary "Writing probe.txt" -> shown live
    system/permission_denied it needed a permission it does not have
    system/post_turn_summary status_category "blocked" when it gave up
    rate_limit_event the account's own limit and when it resets
    result once, at the end

There is no interactive permission channel in this build: a headless session is
not asked, it is refused, and it says so in its reply. So permission is decided
before the run through --allowedTools, and the panel turns a refusal into a
button.
"""

from __future__ import annotations

import json
import os
import pathlib
import queue
import shutil
import subprocess
import threading
import time
from collections import deque
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import broker_policy
import i18n
import brokered
import brokered_codex
import code_wall
import drivers
import model_choices
import proctree
import session_origin
import skill_runtime
import vault
from drivers import claude_code, codex

#: Engine name -> the mode its brokered sessions run in. An engine missing from here cannot run
#: under the broker at all, and says so instead of quietly taking the ordinary path.

#: The two names are not decoration. "brokered" means the built-in tools were removed before the
#: process started (`--tools ""`). "watched" means they could not be, and every event is read as it
#: arrives instead (`brokered_codex`). They are separate words so nothing downstream -- the ledger,
#: the panel, a message to the user -- can promise one while doing the other.
BROKER_MODES = {"claude": "brokered", "codex": brokered_codex.MODE}

#: Mode -> (the module that builds and checks it, how to find its engine).

#: The engine lookup is a lambda and NOT `claude_code.find` itself: binding the function here binds
#: it at import, so a test (or anything else) that patches `claude_code.find` would be looking at a
#: name this table no longer reads -- and the whole point of `test_bridge` is that it never asks
#: this machine where the engine is: code must not quietly reach past what the caller set up.
BROKERS = {"brokered": (brokered, lambda: claude_code.find()),
           brokered_codex.MODE: (brokered_codex, lambda: codex.find())}

STARTUP_TIMEOUT = 300     # a minion that reads files can take minutes, not seconds

#: How long a minion's engine stays up with nothing to do before it is put down.
#: Measured through the SDK worker: a second turn on a
#: process already up gave its first word in 0.7 s against 5.4 s, and the whole turn in 2.2 s
#: against 8.7 s. The price is memory -- 281 MB for one idle engine (191 of it claude.exe) -- so an
#: engine nobody has spoken to for this long goes, and the next turn starts it again.
IDLE_SECONDS = 600


def _persistent(cmd: list[str]) -> bool:
    """True when this command starts the Agent SDK worker: the one engine that stays up between turns.

    Read off the command, not the settings file, on purpose: a test that pins the engine to a fixed
    path is then never persistent by accident because of what this machine's settings say (a test
    that read them would fail only on machines with the SDK turned on).
    """
    return str(claude_code.WORKER) in cmd[:3]


def _without_session(cmd: list[str]) -> tuple[str, ...]:
    """The command as a key: everything but which session it opens or resumes. A process that opened
    a session is the same process that would resume it, so that flag alone must not restart it."""
    out, skip = [], False
    for token in cmd:
        if skip:
            skip = False
        elif token in ("--session-id", "--resume"):
            skip = True
        else:
            out.append(token)
    return tuple(out)


def _drain(process: subprocess.Popen, into: deque) -> None:
    """Keep a long-lived engine's stderr read, so a full pipe never blocks it, keeping the last of it."""
    try:
        while chunk := process.stderr.read(4096):
            into.append(chunk)
    except (OSError, ValueError):
        pass          # a pipe closed while the process went down

def _pump(stream, lines: queue.Queue) -> None:
    """Read a long-lived engine's output into a queue, so a turn can wait on it with a timeout (the
    moment after a turn with words steered into it, below). None marks the end of the output."""
    try:
        for line in stream:
            lines.put(line)
    except Exception:          # a pipe closed while the process went down, or a test's fake gave up
        pass
    finally:
        lines.put(None)


#: How long a turn that took words mid-way waits after its `result` for the engine to start a turn of
#: its own on them. Measured: words that arrive while
#: the minion writes its last answer, with no tool step left to slip in at, are answered as a second
#: turn whose `system/init` came 20 ms after the first `result`. Words that did slip in start nothing.
STEER_GRACE = 2.0

# Windows keeps two `claude` installs side by side: an npm shim on PATH
# (claude.cmd, a batch file CreateProcess cannot launch on its own) and the
# native executable the desktop app runs. We want the.exe: launching it needs
# no shell, so a message containing &, | or ^ cannot be reinterpreted as a
# command on the way in. The.cmd is the documented fallback, wrapped in
# cmd /c because that is the only way to run a batch file from here.
NATIVE_HOME = pathlib.Path(os.environ.get("APPDATA", "")) / "Claude" / "claude-code"


class BridgeError(RuntimeError):
    pass


def find_claude() -> list[str]:
    """Where Claude Code is, for the three tools that ask outside a turn.

    The panel itself goes through drivers/claude_code.py; callers that want the
    executable and nothing else use this name and need not know that a driver
    layer exists.
    """
    try:
        return claude_code.find()
    except claude_code.NotFound as why:
        raise BridgeError(str(why)) from why


@dataclass
class Minion:
    id: str
    name: str
    emoji: str
    field: str
    cwd: str
    voice: str                       # Gemini voice name
    google_voice: str = ""           # Chirp 3 HD voice — thirty to choose from
    # The same voice speaking German, for the German inside an Arabic answer.
    # Chirp 3 carries its voice names across locales, so this is the same
    # person and not a second one. Empty for everyone who never needs it.
    german_voice: str = ""
    german_rate: float = 0.0         # slower for the part being taught; 0 = same
    style: str = ""                  # tone instruction — what separates two
                                     # minions that share a voice name
    color: str = "#888888"
    # Which model answers as this minion. Empty means whatever the CLI is set
    # to, which is the right default: a minion should not pin a model just by
    # existing. Per minion rather than global, which makes the
    # choice part of who a minion is, like the voice and the colour.
    model: str = ""
    greeting: str = ""
    # One line sent with every turn, on top of whatever the panel already says.
    # For things the panel can see and the minion's own card cannot -- how the
    # answer will be read out, not how the minion should think. Anything about
    # what a minion knows or how it teaches belongs in its card in the vault.
    note: str = ""
    # Where this minion's card is, when it is not the one card-shaped file at the top of its own
    # folder (card_cap.find): a minion that works from the vault root keeps its card in the family's
    # folder. Stored relative to the vault, like cwd. Empty means "look in my folder".
    card: str = ""
    # Which language this minion's ear listens in, and what it may be hinted
    # with. Empty means whatever ear.json says, which is Arabic -- right for
    # six of the seven. The language tutor has to hear German, and a recogniser asked for one
    # language writes the other one badly, so this cannot be made global without taking
    # the others' Arabic down with it. Same reasoning as `model` above: the ear is
    # part of who a minion is, not a setting of the panel.
    tongue: dict = field(default_factory=dict)
    # Which panels this minion's notebook offers, in the order shown. Empty
    # means the notebook alone, which is right for six of the seven: a calendar
    # with nothing in it and a gallery with no files are two tabs that cost a
    # glance every time and give nothing back. The language tutor earns all four, because
    # the study plan, the uploads and the mistake log are their actual work.
    # Same reasoning as `tongue` and `model` above -- what a minion offers is
    # part of who it is, not a setting of the panel.
    panels: list[str] = field(default_factory=list)
    # Made, but not finished being made. It sits in the row wearing a mark
    # that says so, because a minion half set up and a minion set up look the
    # same from outside and the difference is the whole of whether it works.
    draft: bool = False
    add_dirs: list[str] = field(default_factory=list)
    # What this minion may use without asking. Starts empty and grows only when
    # the user presses a button — never on its own, and never wider than the
    # directories it already has.
    allowed_tools: list[str] = field(default_factory=list)
    # Which program actually answers as this minion: "claude" or "codex".
    #
    # Per minion for the same reason the model and the ear are: it is part of
    # who a minion is, and it means one minion can be moved to a second tool
    # while the other seven carry on untouched. Empty is Claude -- so every
    # minion that existed before this field did behaves exactly as it did.
    driver: str = ""
    models: dict = field(default_factory=dict)
    # How hard it thinks, per engine like `models`: {"claude": "high"}. Empty is the engine's own
    # default. Read through `effort`, never directly -- the stored word is checked there.
    efforts: dict = field(default_factory=dict)
    # Explicit write roots for Codex; add_dirs alone is not a write grant.
    writable_dirs: list[str] = field(default_factory=list)
    # The tested card this minion was made from (catalog/cards/<id>.json); card_ceiling.py keeps
    # setup changes within what that card was tested on.
    template: str = ""
    # Its side panel's pages, from the starter it was made from (rail.py · ui/rail.js).
    # Empty is its files and its profile; plugins, connectors and skills only in the developer mode.
    rail: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        # Stored relative to the vault, used absolute. Every minion in the
        # program is built here or by hub._load_family, which builds them here
        # too, so this is the single place the two forms meet -- see vault.py
        # for why they are two forms at all.
        self.cwd = vault.resolve(self.cwd)
        self.card = vault.resolve(self.card) if self.card else ""
        self.model =model_choices.selected(self.driver or 'claude', self.model, self.models)

    @property
    def label(self) -> str:
        return f"{self.emoji} {self.name}"

    @property
    def effort(self) -> str:
        return model_choices.effort_for(self.driver or 'claude', self.efforts)


def load_minions(path: Path) -> list[Minion]:
    """The registry's minions. No registry yet is a first start -- an empty family, not a crash."""
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    known = Minion.__dataclass_fields__.keys()
    return [Minion(**{k: v for k, v in m.items() if k in known})
            for m in data["minions"]]


def describe(tool: str, params: dict) -> str:
    """One short line about what a tool call is touching. Enough to follow
    along; never the contents of anything."""
    target = params.get("file_path") or params.get("path") or params.get("pattern")
    if tool == "Bash":
        return str(params.get("description") or params.get("command", ""))[:70]
    if target:
        return Path(str(target)).name
    if tool in ("WebFetch", "WebSearch"):
        return str(params.get("url") or params.get("query", ""))[:70]
    return ""


class MinionSession:
    """A live conversation with one minion. The session id is ours from the
    first turn, so every following turn resumes exactly this conversation —
    never 'the most recent one', which is how you end up talking to a brother
    by accident."""

    # The connectors a minion's sessions load: set once by the hub from connectors.py, as
    # (minion id, tool) -> the tool's flags. Unset in tests and anywhere else, so nothing is loaded.
    connectors: Callable[[str, str], list[str]] | None = None
    # The action gate's hook for this session (action_gate.Gate.flags), as (minion id, session id)
    # -> flags. Claude only: every mcp__ call of the session is asked about at the gate, whatever
    # server it came from. Unset in tests.
    gate: Callable[[str, str], list[str]] | None = None

    def mcp_flags(self, tool: str) -> list[str]:
        hook, gate = type(self).connectors, type(self).gate
        flags = list(hook(self.minion.id, tool) or []) if hook else []
        if tool == "claude" and gate:
            flags += list(gate(self.minion.id, self.session_id) or [])
        return flags

    def __init__(self, minion: Minion, *, session_id: str | None = None) -> None:
        self.minion = minion
        # Which program answers, and therefore which flags are built and which
        # events come back. Looked up once: a session belongs to one tool for
        # its whole life, because its id only means anything to that tool.
        self.driver = drivers.get(minion.driver)
        self.session_id = session_id or str(uuid.uuid4())
        self.started = False
        self.last_error: str | None = None
        self._process: subprocess.Popen | None = None
        self._warm: subprocess.Popen | None = None   # launched before the words exist
        self._warm_for: tuple | None = None          # the flags it was launched with
        # Prepared on first use and kept for the session's life: the run folder, its three files
        # and the broker command are what a later `--resume` must come back to. None means this
        # minion runs the ordinary way -- which is all of them until the user turns it on.
        self._brokered = None
        self._decided = False                        # the mode, answered once and then frozen
        self._brokered_checked = False               # the engine's first event, per PROCESS
        #: Which broker this session runs under, frozen with `_brokered`: "brokered" for Claude,
        #: where the tools are gone before the process starts, or "watched" for Codex, where they
        #: are not and every event is read instead (`brokered_codex`). None when it runs ordinary.
        self._broker_mode: str | None = None
        #: The engine that stays up between turns -- the SDK worker only (`_persistent`). Kept with
        #: the command it was started with minus the session flag, because a process whose flags
        #: are baked in is the wrong process for a turn that wants different ones.
        self._live: subprocess.Popen | None = None
        self._live_key: tuple | None = None
        self._live_err: deque | None = None
        self._live_lock = threading.RLock()
        self._idle_timer: threading.Timer | None = None
        self._live_lines: queue.Queue | None = None      # the live engine's output, read by _pump
        #: Words written into the turn that is running (`steer`), not yet seen to end. And whether a
        #: turn is open to take them at all: it closes the moment its `result` is read with nothing
        #: steered, so words can never slip in after the panel has decided the turn is over.
        self._steered = 0
        self._open = False

    # ---- the command -----------------------------------------------------

    def _launch(self):
        """The brokered session for this minion, or None if it is not one.

        DECIDED ONCE, FOR THE SESSION'S WHOLE LIFE. Three places
        ask this question -- the command, the working directory and the environment -- and they ask
        it at different moments. When the answer was recomputed each time, a setting changed in
        between produced a half-brokered turn: a locked command in the minion's own folder, or the
        machine's whole environment behind a locked command. So the answer is frozen here, and a
        setting the user changes takes effect for the NEXT session rather than mid-turn. A warm process
        cannot disagree with it either, for the same reason: it was started under this same frozen
        answer.

        AND THE ENGINE IS CHECKED AFTER THE SETTING, NOT BEFORE IT. The driver name used to be the
        first condition, so a minion listed in the brokered setting whose engine was switched to
        another tool quietly took the ordinary path -- the lock was on, and nothing said otherwise.
        Refusing to run is the honest answer: this mode is built around one engine's flags.

        A refusal here is not caught and turned into an ordinary session: a minion the user has set to
        run brokered either runs brokered or does not run (`broker_policy`).

        TWO BROKERS, TWO NAMES. Claude runs "brokered": `--tools ""` takes the
        built-in tools away before the process starts. Codex runs "watched": it has no such switch
        (measured, `brokered_codex`), so everything that can be shut is shut and every event is
        read as it arrives. The names are different because the guarantees are, and the mode
        travels into the session ledger under its own name -- a watched session can never be
        resumed as a brokered one, or the other way round, because `may_resume` compares the mode.
        """
        if self._decided:
            return self._brokered
        self._decided = True
        engine = getattr(self.driver, "name", "")
        server = broker_policy.server_for(self.minion.id)
        if not server:
            self._open_ordinary(engine)
            return None
        mode = BROKER_MODES.get(engine)
        if mode is None:
            raise brokered.Refused(
                "this minion is set to run brokered, which only the Claude and Codex engines support")
        registry = broker_policy.registry()
        policy = broker_policy.for_minion(registry, self.minion.id)
        self._own_session(mode, engine, policy)
        self._broker_mode = mode
        self._brokered = broker_policy.session_for(
            registry, self.minion.id, self.session_id, server)
        session_origin.note(self.session_id, minion=self.minion.id, driver=engine,
                            mode=mode, policy=policy)
        return self._brokered

    def adopt_engine_session(self, thread: str) -> None:
        """The engine minted an id and announced it. What that means depends on the mode.

        ORDINARY: it IS the session id -- Codex's thread is how the panel resumes, and nothing
        else in the program invents one (`drivers/codex.py`).

        WATCHED: it is NOT. Our id already names the run folder, the policy file and the ledger
        row, all written before the process started. Letting the engine's id replace it would send
        the next turn to a folder nobody prepared. So the two are kept apart: ours names the
        session, the engine's names the conversation, and the link is written beside the policy
        (`brokered_codex.remember_thread`). Found before the first live call -- no test
        could have caught it, because no test starts a process.
        """
        if not thread:
            return
        launch = self._launch()
        if launch is not None and self._broker_mode == brokered_codex.MODE:
            try:
                brokered_codex.remember_thread(launch, thread)
            except brokered.Refused:
                # A thread id we will not write down is a session we will not resume. Said by the
                # next turn refusing, not by quietly resuming the wrong conversation.
                pass
            return
        self.session_id = thread

    def _own_session(self, mode: str, engine: str, policy: dict | None = None) -> None:
        """Make sure the id we are about to resume is this session, in this mode, under this policy.

        WHY NOT JUST `{self.session_id}`: telling `brokered.build` that the session being
        resumed is brokered by handing it its own id proves nothing. The panel restores an id from the conversation store with `started=True`, and that id
        may have been opened with every built-in tool in it. Resuming it replays what those tools
        read, inside a session a policy was supposed to bound.

        The remedy is a new id, not a refusal: the mode changing is the user turning a setting on, and
        a turn that fails because of it is a lock arriving by surprise. The old
        conversation is not touched -- it keeps its id and its row, and the user can still open it.
        """
        if not self.started:
            return
        if session_origin.may_resume(self.session_id, minion=self.minion.id, driver=engine,
                                     mode=mode, policy=policy):
            return
        self.session_id = brokered.new_session_id()
        self.started = False

    def _open_ordinary(self, engine: str) -> None:
        """The same check for a session that is NOT brokered, and a row for it.

        The reverse crossing matters too: a brokered id resumed by an ordinary session would come
        back to a run folder that is not there any more. And an ordinary session gets a row so the
        ledger can answer "what was this id" for both modes rather than only one.

        Best effort on purpose. There is no lock on this path to protect, and a ledger this session
        could not write is not a reason to refuse the user their ordinary turn.
        """
        try:
            self._own_session("ordinary", engine)
            session_origin.note(self.session_id, minion=self.minion.id, driver=engine,
                                mode="ordinary")
        except (OSError, brokered.Refused):
            pass

    def _command(self, prompt: str | None, note: str | None = None,
                 extra_tools: list[str] | None = None) -> list[str]:
        """The command line for one turn, in whichever tool's language.

        prompt=None means the words are not known yet and will arrive on
        stdin -- a warm process is the same process, started earlier.
        """
        # The code wall, when this machine has it up (code_wall.on): Claude carries it, Codex and
        # Antigravity cannot, so anyone but a keeper on those is refused -- never started unwalled.
        if not code_wall.engine_allowed(self.minion.id, drivers.name_of(self.minion.driver)):
            raise BridgeError(i18n.t("server.wall.engine-refused", engine=drivers.name_of(self.minion.driver)))
        launch = self._launch()
        if launch is not None:
            # None of the driver's flags: a brokered command is built from the allow list in
            # `brokered.build` (or `brokered_codex.build`), which is the whole point -- add_dirs,
            # allowedTools and the connectors' MCP flags are exactly the widening this refuses.
            broker, find = BROKERS[self._broker_mode]
            return broker.build(
                find(), launch, session_id=self.session_id,
                model=self.minion.model or None, effort=self.minion.effort or None, note=note,
                resume=self.started,
                brokered_sessions=session_origin.brokered_ids(mode=self._broker_mode))
        return self.driver.command(self, prompt, note, extra_tools)

    def _stdin_text(self, prompt: str, note: str | None) -> str:
        """What goes on stdin for one turn.

        Ordinarily the driver's own answer -- Claude puts the note on the command line, so its
        stdin is just the words. A WATCHED session has no command line to put it on: Codex has no
        `--append-system-prompt`, and every other way of handing it over writes the role's rules
        somewhere the session itself could have written them (`brokered_codex.build`). So the note
        rides with the words, ahead of them, and this is the only place that knows that.
        """
        if self._broker_mode == brokered_codex.MODE:
            said = " ".join(str(note).split()) if note else ""
            # Its hands, once: the first turn stays in the conversation (brokered_codex.HANDS).
            hands = "" if self.started else brokered_codex.hands(skill_runtime.given_to(self.minion.cwd))
            return "\n\n".join(part for part in (hands, said, prompt) if part) + "\n"
        pictures = getattr(self, "_pictures", ())
        return self.driver.stdin(prompt, note, pictures) if pictures else self.driver.stdin(prompt, note)

    def _cwd(self) -> str:
        """Where the process starts: the session's private folder when brokered, else the
        minion's own -- because a brokered session reaches its folder through the broker."""
        launch = self._launch()
        return str(launch.cwd) if launch is not None else self.minion.cwd

    def _env(self) -> dict[str, str] | None:
        """The environment: built from an allow list when brokered, and the machine's
        with the driver's additions when not. `None` means inherit, which is Popen's own default."""
        if self._launch() is not None:
            return BROKERS[self._broker_mode][0].env()
        return {**os.environ, **self.driver.env()} if hasattr(self.driver, "env") else None

    # ---- running a turn --------------------------------------------------

    def ask(self, prompt: str, on_event: Callable[[dict], None] | None = None,
            note: str | None = None) -> str:
        """Send one turn and return what the minion said. `on_event` fires for
        every event as it arrives: text to speak, tools to show, permissions to
        ask about."""
        parts: list[str] = []
        for event in self.stream(prompt, note):
            if event["kind"] == "text":
                parts.append(event["text"])
            if on_event:
                on_event(event)
        return "\n".join(parts).strip()

    def warm(self, note: str | None = None,
             extra_tools: list[str] | None = None) -> None:
        """Start the process now, while the user is still talking.

        Measured, and it is the whole reason this exists: spawning cost 2.40 s
        of the user's wait -- a quarter of it -- to do nothing but come up. Two probes
        settled how to move it. Fed a prompt two seconds after launch, the CLI
        answered system/init one second later; fed it after six, it answered in
        0.07. So the process warms itself from the moment it starts and then
        waits for input, which means the startup can be spent inside the seven
        seconds the user is already spending speaking.

        Cheap to be wrong about: if the user says nothing, cool() puts it down.
        """
        if self._warm is not None:
            return
        # Not every tool can be started before the words exist. Warming is an
        # optimisation, and a driver that cannot do it says so rather than
        # being started wrong.
        if not self.driver.can_warm:
            return
        try:
            # An engine that stays up is warmed by being up: started now if it is not, and left
            # alone if it already is (and was started the same way).
            if self._live_for(note, extra_tools) is not None:
                self._rest()
                return
        except OSError:
            return
        try:
            self._warm = subprocess.Popen(
                self._command(None, note, extra_tools),
                cwd=self._cwd(),
                env=self._env(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace",
                **proctree.hidden(),
            )
            self._warm_for = (note, tuple(extra_tools or ()), self.started)
        except OSError:
            # Warming is an optimisation. Failing to warm is not failing.
            self._warm = None
            self._warm_for = None

    def cool(self) -> None:
        """The user said nothing, or changed their mind. Put the warm process down."""
        process, self._warm = self._warm, None
        self._warm_for = None
        if process is not None and process.poll() is None:
            proctree.end(process)

    def _take_warm(self, prompt: str, note: str | None,
                   extra_tools: list[str] | None) -> subprocess.Popen | None:
        """The warm process, if it is still the right one for this turn."""
        process, self._warm = self._warm, None
        want, self._warm_for = self._warm_for, None
        if process is None:
            return None
        # Flags are baked into the command line, so a process warmed under
        # different ones is the wrong process -- not a slower one.
        if want != (note, tuple(extra_tools or ()), self.started) or process.poll() is not None:
            if process.poll() is None:
                proctree.end(process)
            return None
        try:
            process.stdin.write(self._feed(prompt))
            process.stdin.flush()
            process.stdin.close()
        except OSError:
            if process.poll() is None:
                proctree.end(process)
            return None
        return process

    def _feed(self, prompt: str) -> str:
        """The turn's opening line, with this turn's pictures when the eye sent any (eye.py).
        Steered words never carry one: a picture goes only with the words the user sent it with."""
        pictures = getattr(self, "_pictures", ())
        return self.driver.feed(prompt, pictures) if pictures else self.driver.feed(prompt)

    def stream(self, prompt: str, note: str | None = None,
               extra_tools: list[str] | None = None, *, cancel=None, pictures=()) -> Iterator[dict]:
        """The turn, with pictures for its first line when there are any."""
        self._pictures = tuple(pictures)
        if self._pictures and self.driver.name != "claude":
            self._pictures = ()
            raise BridgeError("This engine does not accept screen pictures.")
        try:
            yield from self._stream(prompt, note, extra_tools, cancel=cancel)
        finally:
            self._pictures = ()

    def _stream(self, prompt: str, note: str | None = None,
                extra_tools: list[str] | None = None, *, cancel=None) -> Iterator[dict]:
        """Yield the turn as it happens.

        Every event is a dict with a `kind`:
            ready the process is up and the session is resumed -- it has
                        not thought a word yet. Emitted so the wait before an
                        answer can be split into "starting up" and "thinking",
                        which are two very different problems.
            text something the minion said
            tool something it is doing (name plus a short line)
            activity the session's own summary of the step
            permission it was refused and needs one granted
            limit the account's rate limit moved
        """
        if cancel is not None and cancel.is_set():
            return
        live = self._live_for(note, extra_tools, turn=True)
        if live is not None:
            yield from self._stream_live(live, prompt, cancel)
            return
        process = self._take_warm(prompt, note, extra_tools)
        # The mode, before anything asks what it is. `_launch` is what decides and freezes it, and
        # it used to be reached only through `_command` further down -- so `_broker_mode` was still
        # None here and a watched turn was opened as if it were an ordinary one. The live probe did
        # not catch this because it builds the command first; the panel does not.
        self._launch()
        # A WATCHED COMMAND ALWAYS TAKES ITS WORDS ON STDIN, whatever the driver's ordinary habit
        # is (found on the first live run). Codex normally gets the prompt as the last
        # argument, so its driver says `prompt_on_stdin = False` -- but the brokered command ends
        # in `-`, which means "read the prompt from stdin". Taking the driver's word for it opened
        # the process with stdin on DEVNULL: Codex read nothing, said nothing, and the turn failed
        # with "the session ended before it opened a conversation" -- with no error anywhere,
        # because nothing had gone wrong except that nobody spoke.
        on_stdin = (getattr(self.driver, "prompt_on_stdin", False)
                    or self._broker_mode == brokered_codex.MODE)
        if process is None and on_stdin:
            # The words go on stdin, never on the command line: a driver that says so has a tool
            # whose argv would be parsed by a shell or mangled on the way (cmd cuts at a newline).
            process = subprocess.Popen(
                self._command(prompt, note, extra_tools),
                cwd=self._cwd(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.PIPE,
                env=self._env(),
                text=True,
                encoding="utf-8",
                errors="replace",
                **proctree.hidden(),
            )
            try:
                process.stdin.write(self._stdin_text(prompt, note))
                process.stdin.close()
            except OSError:
                pass          # it died before reading; its exit and stderr say why below
        if process is None:
            process = subprocess.Popen(
                self._command(prompt, note, extra_tools),
                cwd=self._cwd(),
                env=self._env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                **proctree.hidden(),
            )
        assert process.stdout is not None
        self._process = process
        # Per PROCESS, not per session object. If it were set once and
        # never cleared, the second process of a session -- a warm one taken later, a retry --
        # would run with its first event unread. One look per process, every process.
        self._brokered_checked = False
        # Stop may have arrived while Popen was creating the child, before
        # stop() could see it. Observe the same request after registration.
        if cancel is not None and cancel.is_set():
            self.stop()

        # Drain diagnostics while stdout streams: a full stderr pipe would
        # otherwise block the child before it can produce the next event.
        stderr_chunks = deque(maxlen=16)  # at most 64 Ki characters retained
        stderr_lock = threading.Lock()
        def drain_stderr():
            if process.stderr is None:
                return
            try:
                while chunk := process.stderr.read(4096):
                    with stderr_lock:
                        stderr_chunks.append(chunk)
            except (OSError, ValueError):
                pass  # a pipe closed during process shutdown
            finally:
                process.stderr.close()
        stderr_worker = threading.Thread(target=drain_stderr, name="cli-stderr", daemon=True)
        stderr_worker.start()
        failure: str | None = None
        try:
            for line in process.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue          # a stray non-JSON line is not worth dying over

                if self._brokered is not None:
                    # Claude: the FIRST event says what the session really has, and that is the
                    # whole check -- a second look, not a gate, since it arrives after the session
                    # started. `brokered.verify` is what runs before the process does.
                    #
                    # Codex: EVERY event, because there was no way to take its built-in tools away
                    # (`brokered_codex`). The first item that is not the broker's stops the turn.
                    # Still after the fact -- it stops the next thing, not the one just reported.
                    try:
                        if self._broker_mode == brokered_codex.MODE:
                            brokered_codex.check_event(event)
                            if event.get("type") == "thread.started":
                                # Codex's opening event. Recorded for the same reason Claude's is:
                                # a session that ends without one never really started.
                                self._brokered_checked = True
                        elif not self._brokered_checked:
                            self._brokered_checked = True
                            brokered.check_init(event)
                    except brokered.Refused as why:
                        # The tree, not the parent: the engine spawns children, and killing the one
                        # we hold leaves whatever it started running with the tools we just refused.
                        proctree.end(process)
                        failure = str(why)
                        break

                # Whatever the tool said, as the panel's own events. The
                # translation is the driver's; everything below this line is
                # the same for both of them.
                for out in self.driver.translate(event, self):
                    if out["kind"] == "failed":
                        failure = out["message"]
                        continue
                    yield out

        finally:
            try:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proctree.end(process)
                    process.wait(timeout=10)
                # Descendants can inherit a pipe; never wait indefinitely for
                # their EOF after the tracked process itself has exited.
                stderr_worker.join(timeout=1)
                with stderr_lock:
                    stderr = "".join(stderr_chunks)
            finally:
                if hasattr(process.stdout, "close"):
                    process.stdout.close()
                self._process = None

        if self._brokered is not None and not self._brokered_checked and not failure:
            # No opening event at all: the process ended before it said anything. Silence is not a
            # pass -- the one event this mode holds the session to never arrived.
            #
            # EACH MODE HAS ITS OWN EVENT (fixed on the first live Codex run). Claude
            # announces `system/init` with its tool list; Codex announces `thread.started` with the
            # id it minted. This check was written for Claude's and refused every watched session
            # on the spot -- the flag it reads was only ever set on Claude's path.
            failure = ("the session ended before it said which tools it had"
                       if self._broker_mode != brokered_codex.MODE
                       else "the session ended before it opened a conversation")
        if failure:
            self.last_error = failure
            raise BridgeError(failure)
        if process.returncode not in (0, None):
            self.last_error = (stderr.strip()
                               or f"{self.driver.name} exited with {process.returncode}")
            raise BridgeError(self.last_error)

    def stop(self, wait: float = 5.0) -> bool:
        """Cut a turn short. The conversation survives; only this run dies.

        An engine that stays up goes with it: has always meant the whole tree
        is gone, and the hub also calls this when it lets a session go -- a new conversation, an
        engine switched -- where an engine left up would sit on 281 MB for nobody. The next turn
        starts it again, with `--resume`.

        True only when every engine process this session had is seen gone within `wait` seconds
        (the eye must not forget a session's files after a stop nobody checked: an engine
        still alive could write them back). The root process is what is checked; its children are
        the tree kill's (proctree.end). Callers that only cut a turn may ignore the answer.
        """
        processes = [p for p in (self._process, self._live) if p is not None]
        process = self._process
        if process and process.poll() is None:
            proctree.end(process)
        self._drop_live()
        until = time.monotonic() + max(0.0, wait)
        for p in processes:
            try:
                p.wait(timeout=max(0.0, until - time.monotonic()))
            except subprocess.TimeoutExpired:
                return False
        return True

    # ---- an engine that stays up ------------------------------

    def _live_for(self, note: str | None, extra_tools: list[str] | None, *,
                  turn: bool = False) -> subprocess.Popen | None:
        """The engine for this turn if this session's engine stays up, else None.

        The one already up when it was started the same way; otherwise the old one goes and a new
        one starts. `turn` marks it as the process of a running turn, under the same lock the idle
        clock takes, so the clock can never put down an engine that is mid-answer.
        """
        if getattr(self.driver, "name", "") != claude_code.DRIVER.name:
            return None           # only the SDK worker stays up, and it runs Claude only
        cmd = self._command(None, note, extra_tools)
        if not _persistent(cmd):
            return None
        key = _without_session(cmd)
        with self._live_lock:
            self._hold()
            live = self._live
            if live is None or live.poll() is not None or key != self._live_key:
                self._drop_live()
                live = subprocess.Popen(
                    cmd, cwd=self._cwd(), env=self._env(),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, encoding="utf-8", errors="replace", **proctree.hidden())
                self._live, self._live_key = live, key
                self._live_err = deque(maxlen=16)
                self._live_lines = queue.Queue()
                threading.Thread(target=_pump, args=(live.stdout, self._live_lines),
                                 name="cli-stdout", daemon=True).start()
                self._brokered_checked = False          # a new process gets its own first look
                threading.Thread(target=_drain, args=(live, self._live_err),
                                 name="cli-stderr", daemon=True).start()
            if turn:
                self._process = live
            return live

    def _stream_live(self, live: subprocess.Popen, prompt: str, cancel) -> Iterator[dict]:
        """One turn on an engine that stays up: the words in, events out until its `result`.

        The same reading as `stream` -- the brokered look at the first event, the driver's
        translation -- except that the turn ends at the engine's `result`, not at the end of its
        output, and the process is left up for the next one. Measured the engine opens
        every turn with its own `system/init`, so `ready` and the model still arrive per turn.
        """
        if cancel is not None and cancel.is_set():
            self.stop()
        failure: str | None = None
        ended = False
        said = ""
        lines = self._live_lines
        grace = False           # waiting to see whether steered words start a turn of their own
        with self._live_lock:
            self._steered, self._open = 0, True
        try:
            try:
                live.stdin.write(self._feed(prompt))
                live.stdin.flush()
            except (OSError, ValueError):
                pass          # it went down before reading; the end of its output says so below
            while True:
                try:
                    line = lines.get(timeout=STEER_GRACE) if grace else lines.get()
                except queue.Empty:
                    break         # nothing followed: the words went into the turn that just ended
                if line is None:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if self._brokered is not None and not self._brokered_checked:
                    self._brokered_checked = True
                    try:
                        brokered.check_init(event)
                    except brokered.Refused as why:
                        proctree.end(live)
                        failure = str(why)
                        break
                for out in self.driver.translate(event, self):
                    if out["kind"] == "failed":
                        failure = out["message"]
                        continue
                    yield out
                if grace and event.get("type") == "system" and event.get("subtype") == "init":
                    grace = False     # a turn of its own on the steered words: read it as this one
                if event.get("type") == "result":
                    ended = True
                    with self._live_lock:
                        steered, self._steered = self._steered, 0
                        self._open = bool(steered)
                    if not steered:
                        break
                    grace = True
        finally:
            with self._live_lock:
                self._open = False
                self._process = None
                # a login that changed mid-answer (account_changed) left no key: the engine goes now
                keep = ended and live.poll() is None and self._live is live and self._live_key is not None
            if keep:
                self._rest()
            elif self._live is live:
                said = self._drop_live()
        if self._brokered is not None and not self._brokered_checked and not failure:
            failure = "the session ended before it said which tools it had"
        if failure:
            self.last_error = failure
            raise BridgeError(failure)
        if not ended:
            self.last_error = said.strip() or f"{self.driver.name} exited with {live.returncode}"
            raise BridgeError(self.last_error)

    def steer(self, prompt: str) -> bool:
        """Words for the turn that is running, into the engine now -- not after the turn, so they
        are heard mid-work. False when there is no turn open to take them:
        an engine that does not stay up has no line left open, so the words wait as before.

        Measured: written after a tool call, they reach the
        minion at its next step and the turn answers them. Written while it writes its last answer,
        the engine answers them as a turn of its own, which `_stream_live` reads as part of this one.
        """
        with self._live_lock:
            live = self._live
            if not self._open or live is None or self._process is not live or live.poll() is not None:
                return False
            try:
                live.stdin.write(self.driver.feed(prompt))
                live.stdin.flush()
            except (OSError, ValueError):
                return False
            self._steered += 1
            return True

    def _drop_live(self) -> str:
        """Put the engine that stays up down, if there is one. Returns the last of its stderr."""
        with self._live_lock:
            self._hold()
            live, err = self._live, self._live_err
            self._live, self._live_key, self._live_err = None, None, None
            self._live_lines, self._open = None, False
            if live is None:
                return ""
            if live.poll() is None:
                proctree.end(live)
            try:
                live.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            for pipe in (live.stdin, live.stdout):
                try:
                    if pipe is not None:
                        pipe.close()
                except OSError:
                    pass
            return "".join(err or ())

    def account_changed(self) -> None:
        """The engine's login changed (accounts.py). The engine that stays up still holds the login it
        started with, and would keep answering on it until the panel closed. An idle one goes now; one
        mid-answer finishes its turn and goes after it; the next turn starts a new one. The warm one,
        started before the user finished speaking, goes too."""
        self.cool()
        with self._live_lock:
            self._live_key = None                  # matches no command: the next turn starts afresh
            if self._live is not None and self._process is not self._live:
                self._drop_live()

    def _hold(self) -> None:
        """Stop the idle clock: a turn is starting, or the engine is going anyway."""
        timer, self._idle_timer = self._idle_timer, None
        if timer is not None:
            timer.cancel()

    def _rest(self) -> None:
        """Start the idle clock on the engine that is up now."""
        with self._live_lock:
            self._hold()
            if self._live is None:
                return
            timer = threading.Timer(IDLE_SECONDS, self._idle_end, args=(self._live,))
            timer.daemon = True
            self._idle_timer = timer
            timer.start()

    def _idle_end(self, which: subprocess.Popen) -> None:
        """Nobody spoke to it for IDLE_SECONDS -- unless a turn started meanwhile, or it was replaced."""
        with self._live_lock:
            if self._live is which and self._process is None:
                self._drop_live()
