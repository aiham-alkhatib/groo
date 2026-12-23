r"""Who a brokered session is, decided by the server -- never by whoever assembles a command.

WHY. Step 1 took the engine's tools away and step 2 took the environment it
inherits. Both stop at the same place: they lock what the session *has*. They say nothing about
**who it is**. The broker trusts one thing completely -- the `--identity` it is started with -- and
that was a free string in a list the caller built by hand. A caller that wrote "gamma" instead of
"beta" got gamma's folder served to a beta session, and every check in `brokered.verify` would
have passed, because the command was well formed. It was.

So the identity stops being a word in a command and becomes a lookup:

  * the folder comes from the panel's own registry (`minions.json`), resolved through `vault`,
  * a minion the registry does not list has no policy, and therefore no session,
  * the policy names **exactly one** agent. The broker's docstring has said "it serves one agent and
    knows no other"; until now a policy listing the whole family would have satisfied
    it, leaving every sibling's folder written down in a file on disk for no reason.

AND THE FOLDERS ARE CHECKED AGAINST EACH OTHER. `brokered.Launch.cwd` used to say that the session's
own files "are not reachable through [the broker], because it serves the minion's folder only". That
was an assumption about two paths nobody compared. Now they are: a run folder inside the served
folder -- or a served folder inside the run folder -- refuses the session, because either one would
hand the minion its own policy and settings through the very tools the policy is supposed to bound.

NOT THIS FILE'S JOB: starting the broker. The tool server is still passed in as a program, so
production does not import the spike (same rule as `brokered.py`).
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import broker_program
import brokered
import settings
import vault
from brokered import Refused
import instance

#: The policy file's name inside a session's private run folder.
POLICY_FILE = "policy.json"

#: The panel's registry, beside the program. Named here rather than imported from `hub` so this
#: module stays importable by the bridge without the two importing each other.
REGISTRY = instance.state_dir() / "minions.json"


def registry() -> dict:
    """The panel's registry as it is on disk right now.

    Read per session on purpose: a folder the user changes takes effect at the next turn rather than
    at the next restart, and a session that is already open keeps the policy it was prepared with.
    """
    try:
        return json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("the registry cannot be read") from None


def _folder_of(entry: dict) -> Path:
    """The minion's own folder, absolute, from the registry -- and it has to be there.

    Only `cwd` is read. `add_dirs` and `writable_dirs` are deliberately ignored: they are the
    grants the panel gives a *normal* session, and a brokered session is the one place where the
    folder is the whole of the answer. Widening it here would quietly undo the lock.
    """
    stored = entry.get("cwd")
    if not isinstance(stored, str) or not stored.strip():
        raise Refused("this minion has no folder in the registry")
    folder = Path(vault.resolve(stored)).resolve()
    if not folder.is_dir():
        raise Refused("the minion's folder is not there")
    return folder


#: A root's name as an agent says it: a word, not a path and not anything a shell would read.
ROOT_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

#: What the minion's own folder is called when a session has more than one.
HOME = "vault"


def extra_roots(minion_id: str, config: dict | None = None) -> dict:
    """The folders outside the vault this minion may also reach, from the setting and only from it.

    WHY THIS EXISTS. `for_minion` reads `cwd` and nothing else, and that is right for most
    minions. A coding minion is the exception: its code folders can live outside the vault, because a
    multi-gigabyte environment inside it would break Obsidian's index and an Arabic path breaks
    build tools. A brokered session with one root cannot reach them, so the session would be locked
    out of the repository it exists to work in.

    WHY A SETTING AND NOT `add_dirs`: `add_dirs` is the grant an
    ORDINARY session gets, and copying it here would mean every widening of a normal session
    silently widened the locked one too -- which is the one thing this mode must never do. A root
    is named, written down on purpose, and read only from the same section that decides who runs
    brokered at all.

    Shape, under the `brokered` section (one backslash pair per separator in real JSON):

        "roots": {"alpha": {"app": {"path": "C:/dev/app", "write": true}}}

    A root with `write` false is served read-only by the broker. Absent means read-only: the
    narrower reading of a missing word is the right one here.
    """
    section = dict(config if config is not None else settings.section(SETTING, {}) or {})
    roots = section.get("roots") or {}
    if not isinstance(roots, dict):
        raise Refused("the brokered roots setting is not a table of minions")
    mine = roots.get(minion_id) or {}
    if not isinstance(mine, dict):
        raise Refused("this minion's extra roots are not a table")
    return mine


def _extra_root(name: str, stated: object, home: Path) -> dict:
    """One extra root, checked hard enough to write down. Never widened, never guessed.

    Refused: a name that is not a plain word, a relative path, a drive root, a folder that is not
    there, and any overlap with the minion's own folder in either direction. The overlap check is
    not tidiness -- two roots that contain each other make "which one did the agent mean" a
    question with two answers, and a refusal that depends on the answer is not a refusal.
    """
    if not ROOT_NAME.match(str(name)):
        raise Refused("a root name is a plain word")
    if name == HOME:
        raise Refused("that name belongs to the minion's own folder")
    stated = stated if isinstance(stated, dict) else {"path": stated}
    where = stated.get("path")
    if not isinstance(where, str) or not where.strip():
        raise Refused("an extra root needs a folder")
    folder = Path(where).resolve()
    if not folder.is_absolute() or folder.parent == folder:
        # A drive letter has itself for a parent. A drive is not a root -- it is the machine.
        raise Refused("an extra root is a folder, not a drive")
    if not folder.is_dir():
        raise Refused("an extra root's folder is not there")
    if folder == home or folder in home.parents or home in folder.parents:
        raise Refused("an extra root overlaps the minion's own folder")
    return {"root": str(folder), "write": bool(stated.get("write", False))}


def for_minion(registry: dict, minion_id: str, config: dict | None = None) -> dict:
    """The policy for one session: one agent, its folders resolved and real.

    `registry` is the parsed `minions.json`. Fail closed -- an id the registry does not list, or
    lists twice, does not get a narrower policy, it gets no session.

    `root` stays what it always was, the minion's own folder, so a broker that knows nothing about
    extra roots still reads the right one. `roots` is added only when the setting names any, so six
    of the seven minions get exactly the policy they got yesterday, byte for byte.
    """
    if not isinstance(minion_id, str) or not minion_id.strip():
        raise Refused("a session needs an identity")
    entries = registry.get("minions") if isinstance(registry, dict) else None
    if not isinstance(entries, list):
        raise Refused("the registry has no minions")
    found = [e for e in entries if isinstance(e, dict) and e.get("id") == minion_id]
    if not found:
        raise Refused("this identity is not in the registry")
    if len(found) > 1:
        # Two rows with one id: which folder is "theirs" has no answer, so there is no session.
        raise Refused("this identity is in the registry more than once")
    home = _folder_of(found[0])
    agent = {"root": str(home)}
    # A caller that hands in the settings (a test) gets no read of this machine's skills or consent.
    boxed = (box_section(minion_id) if config is None
             else box_section(minion_id, config.get("box_given") or {}, config.get("box_consent") or {}))
    if boxed:
        agent["box"] = boxed
    extra = extra_roots(minion_id, config)
    if extra:
        others = {name: _extra_root(name, stated, home) for name, stated in sorted(extra.items())}
        _check_no_sibling(registry, minion_id, others)
        _check_no_overlap(others)
        agent["roots"] = {HOME: {"root": str(home), "write": True}, **others}
        agent["home"] = HOME
    return {"agents": {minion_id: agent}}


#: The settings section where the person's consent to run a skill open is kept, per skill id, with
#: its date: {"open": {"store:x": {"at": "..."}}}. Written by the panel's notice, never by a minion.
BOX_SETTING = "box"


def box_state() -> Path:
    """Where rooms, the box's runtime and its packages live: beside the brokered run folders, outside
    the vault and every minion folder."""
    return brokered.state_root().parent / "box"


def box_section(minion_id: str, given: dict | None = None, consent: dict | None = None) -> dict | None:
    """The box part of one minion's policy: every skill it was given whose programs run boxed.

    TRUST COMES FROM HERE, NOT FROM THE MINION'S FOLDER. What the skill is, what its programs need and
    whether it may run open are read from the panel's own store and settings. The copy of the skill in
    the minion's folder is not used at all -- the minion could have changed it.
    """
    import skill_runtime                            # panel-side: only when a policy is built
    given = skill_runtime.assignments() if given is None else given
    consent = (settings.section(BOX_SETTING, {}) or {}).get("open") or {} if consent is None else consent
    # Where a given skill's own copy lives, by the kind in its id. `store`: brought by the person onto
    # this machine. `builtin`: written and tested by us, shipped in the program (catalog/skills).
    shelves = {"store": skill_runtime.STORE, "builtin": skill_runtime.BUILTIN}
    found = {}
    for skill_id, minions in sorted(given.items()):
        kind, _, name = skill_id.partition(":")
        if kind not in shelves or minion_id not in minions or not SKILL_FOLDER.match(name):
            continue
        folder = shelves[kind] / name
        try:
            meta = json.loads((folder / "source.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        need = meta.get("box") if meta.get("boxed") else None
        if not isinstance(need, dict) or not (need.get("runnable") or need.get("other")):
            continue
        one = {"id": skill_id, "store": str(folder), "runnable": list(need.get("runnable") or []),
               "other": list(need.get("other") or []), "net": bool(need.get("net")),
               # None for a skill brought: its programs keep the skill's answer.
               "net_programs": list(need["net_programs"]) if isinstance(need.get("net_programs"), list) else None,
               "pip": list(need.get("pip") or []), "open": skill_id in consent}
        if kind == "builtin":
            # Ours, shipped with the program: never run open, its wheels fetched by pin, and its own
            # words carried to the session -- a built-in skill is not copied into the minion's folder,
            # so use_skill has nothing to read.
            if not _builtin_wheels(need.get("pip") or []):
                continue
            one["open"] = False
            one["about"] = _about(folder)
        found[name] = one
    if not found:
        return None
    return {"state": str(box_state()), "wheels": str(skill_runtime.WHEELS), "skills": found}


SKILL_FOLDER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

#: The most of a built-in skill's own words the session is handed with the tool (sent every turn).
#: 4000, not 2500: at 2500 the end of a long skill never reached the minion. A cap
#: is a guard against a runaway file, not meant to cut a skill.
ABOUT_MOST = 4000


def _about(folder: Path) -> str:
    """A built-in skill's SKILL.md without its header -- what use_skill would have answered."""
    try:
        text = (folder / "SKILL.md").read_text(encoding="utf-8")
    except OSError:
        return ""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        text = text[end + 4:] if end != -1 else text
    return text.strip()[:ABOUT_MOST]


def _builtin_wheels(pins: list[str]) -> bool:
    """The wheels a built-in skill's programs need, in the box's wheel folder: fetched once, each
    checked against its pin (box_packages.fetch). False when they cannot be had -- the skill is then
    not offered, rather than offered to fail on its first call."""
    if not pins:
        return True
    import box_packages
    import skill_runtime
    catalog = box_packages.load()
    tops = [name for name, entry in catalog["imports"].items() if entry["requirement"] in pins]
    need = box_packages.needs(tops, catalog)
    if sorted(need["names"]) != sorted(pins) or need["missing"]:
        return False
    try:
        box_packages.fetch(need["wheels"], skill_runtime.WHEELS, catalog)
    except (OSError, ValueError):
        return False
    return True


def _check_no_sibling(registry: dict, minion_id: str, roots: dict) -> None:
    """An extra root may not be, contain, or sit inside another minion's folder.

    The whole family's folders are in the registry, so this is checkable rather than trusted: a
    setting that hands the coding minion a path which happens to be the legal minion's folder is refused by the same rule
    that catches a mistyped one. It says nothing about folders outside the vault that belong to
    nobody -- those are the user's to grant, by writing the setting.
    """
    entries = registry.get("minions") if isinstance(registry, dict) else []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("id") == minion_id:
            continue
        try:
            theirs = _folder_of(entry)
        except Refused:
            continue                      # a row we cannot resolve is not a permission to widen
        for made in roots.values():
            folder = Path(made["root"])
            if folder == theirs or theirs in folder.parents or folder in theirs.parents:
                # Never a name and never a path in a refusal.
                raise Refused("an extra root reaches another minion's folder")


def _check_no_overlap(roots: dict) -> None:
    """Two roots of the same session may not contain each other either."""
    made = [Path(one["root"]) for one in roots.values()]
    for at, folder in enumerate(made):
        for other in made[at + 1:]:
            if folder == other or other in folder.parents or folder in other.parents:
                raise Refused("two of this session's roots overlap")


def identity_of(policy: dict) -> str:
    """The single agent a policy names, or a refusal.

    Callers use this instead of carrying the identity alongside the policy, so the two cannot drift
    apart: there is one place the name comes from, and it is the file the broker will read.
    """
    agents = policy.get("agents") if isinstance(policy, dict) else None
    if not isinstance(agents, dict) or len(agents) != 1:
        raise Refused("a brokered policy names exactly one agent")
    (name,), = (tuple(agents),)
    root = agents[name].get("root") if isinstance(agents[name], dict) else None
    if not isinstance(root, str) or not root:
        raise Refused("the policy has no folder for its agent")
    return name


def served_folders(policy: dict) -> list[Path]:
    """Every folder this policy hands the broker -- the minion's own, plus any extra roots.

    One reader for both shapes, so a check written for the single-root policy does not quietly
    stop covering the second root the day one is granted.
    """
    identity_of(policy)                      # shape first: no folders without one agent
    agent = policy["agents"][next(iter(policy["agents"]))]
    made = [Path(agent["root"]).resolve()]
    for one in (agent.get("roots") or {}).values():
        where = one.get("root") if isinstance(one, dict) else None
        if not isinstance(where, str) or not where:
            raise Refused("a root in this policy has no folder")
        folder = Path(where).resolve()
        # `root` and the home entry of `roots` are the same folder under two names; a caller
        # counting these should see the folders, not the spellings.
        if folder not in made:
            made.append(folder)
    return made


def check_folders(policy: dict, run_folder: Path) -> None:
    """Refuse a session whose run folder and a served folder overlap, either way round.

    The run folder holds the policy, the MCP config and the settings. If it sits inside a folder
    the broker serves, the minion can read -- and `write_file` -- the very rules that bound it. The
    other direction is just as bad: a served folder underneath the run folder would put those files
    on the path to everything the minion reads.

    EVERY root, not the first one: a session with a second root granted would
    otherwise have had one folder checked and the rest taken on trust.
    """
    run = Path(run_folder).resolve()
    agent = policy["agents"][next(iter(policy["agents"]))]
    state = (agent.get("box") or {}).get("state")
    for served in served_folders(policy):
        if state:
            # The rooms are the box's, not the minion's: a room inside a served folder would hand the
            # minion a way to plant files a program then runs with, and the other way round.
            box = Path(state).resolve()
            if box == served or served in box.parents or box in served.parents:
                raise Refused("the box and a served folder overlap")
        if run == served or served in run.parents or run in served.parents:
            # Never the paths themselves in a message.
            raise Refused("the session's own folder and a served folder overlap")


def command(server: list[str], policy_file: Path, policy: dict, log: Path | None = None) -> list[str]:
    """The broker's command line, assembled here so no caller ever types an identity.

    `server` is the program that runs the broker -- passed in, not imported, so production stays
    clear of the spike folder.
    """
    cmd = [*server, "--policy", str(policy_file), "--identity", identity_of(policy)]
    if log is not None:
        cmd += ["--log", str(log)]
    return cmd


#: The settings section that decides which minions run brokered. Absent means nobody does.
SETTING = "brokered"

def server_for(minion_id: str, config: dict | None = None) -> list[str] | None:
    """The broker program for this minion's sessions, or None if it runs the ordinary way.

    OFF FOR EVERYONE UNTIL IT IS TURNED ON, ONE MINION AT A TIME. Wiring this
    mode in is not the same as switching the panel over to it: the user's minions work today, and a
    lock that arrives by surprise is a lock nobody agreed to.

    FAIL CLOSED, LOUDLY. A minion listed here whose broker cannot be started does **not** fall
    back to an ordinary session -- that is the one outcome worse than either: the lock silently
    absent while the settings say it is on. It refuses, and the refusal is visible.

    WHERE THE PROGRAM COMES FROM: the broker is part of this program,
    so the ordinary answer is `broker_program.program()` -- an absolute interpreter, the
    absolute path of the broker beside it, and a version the file has to answer with. The setting
    may still name a command, for an install whose folders are laid out differently, and that
    command is put through exactly the same version check. What is gone is the case this used to
    have to refuse: a minion switched on with no program at all.
    """
    section = dict(config if config is not None else settings.section(SETTING, {}) or {})
    listed = section.get("minions") or []
    if not isinstance(listed, list):
        raise Refused("the brokered setting is not a list of minions")
    if minion_id not in listed and "*" not in listed:
        return None
    server = section.get("server")
    if server is None:
        return broker_program.program(section)
    if not isinstance(server, list) or not server or not all(
            isinstance(part, str) and part for part in server):
        raise Refused("the broker program named in the settings is not a command")
    broker_program.verify(server)
    return list(server)


def session_for(registry: dict, minion_id: str, session_id: str, server: list[str], *,
                root: Path | None = None, log: Path | None = None,
                config: dict | None = None) -> brokered.Launch:
    """A prepared brokered session for one minion, start to finish. The production entry point.

    The order matters and is the point of step 3:

      1. the policy is built from the registry, so the folder is looked up and not stated,
      2. the run folder and the served folder are compared **before anything is written** -- an
         overlap refuses the session rather than leaving files inside a minion's folder,
      3. the run folder is made and the policy written into it,
      4. the broker command is assembled around *that* file and *that* identity,
      5. the MCP config is rewritten for the finished command.

    A caller cannot reach in between those. It passes an id and gets a session, or it gets a
    refusal -- never a session for a minion it named wrongly.
    """
    return session_with(for_minion(registry, minion_id, config), session_id, server, root=root, log=log)


def session_with(policy: dict, session_id: str, server: list[str], *, root: Path | None = None,
                 log: Path | None = None) -> brokered.Launch:
    """Steps 2-5 of `session_for`, for a policy that does not come from the panel's registry.
    Same order, same checks: one agent, folders compared before
    anything is written, the command assembled around the file actually written."""
    identity_of(policy)
    check_folders(policy, brokered.run_folder(session_id, root=root))
    launch = brokered.prepare(session_id, tuple(server), root=root, policy=policy)
    full = command(list(server), launch.policy, policy, log=log)
    # The config written by `prepare` was for the bare program; rewrite it for the real command and
    # hand back a Launch that carries the same command, so `verify` compares like with like.
    brokered.write_file(launch.mcp_config,
                        json.dumps(brokered.config_for(full), ensure_ascii=False))
    return replace(launch, server=tuple(full))
