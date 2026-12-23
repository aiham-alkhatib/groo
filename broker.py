r"""The vault broker: a tool server an engine talks to instead of touching the disk itself.

WHY: the engine is started with every built-in tool removed, so these tools are its
only hands. Who is calling is decided here, at start, from the command line the panel wrote -- never
from anything inside a request. One broker per session; it serves one agent and knows no other.

FAIL CLOSED. A missing or broken policy, an unknown identity, or a missing folder stops the broker
before it answers anything. An engine whose tool server does not start has no hands at all; it does
not get wider ones.

MORE THAN ONE FOLDER: a policy may name several, each with its own leave to write.
The agent picks one by NAME in a `root` argument, never by a path prefix, and a name it does not
have is refused rather than resolved to the main folder. One root is still the ordinary case.

This file and `broker_guard.py` are one production unit. They are not started by name or by a
relative path: `broker_program.py` builds the command from absolute paths and checks `--version`
against the version this build expects, because a lock whose program can be swapped is not one.

Protocol: MCP over stdio, one JSON-RPC message per line.
Usage: broker.py --policy <file outside every agent folder> --identity <agent> [--log <file>]
       broker.py --version prints `vault-broker <version>`, which is what pins this unit.
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from broker_guard import Guard, Refused, TooLarge

#: This unit's version, printed by `--version` and reported in `initialize`.

#: WHAT IT IS FOR: `broker_program.verify` runs this program and refuses to start a session unless
#: the answer is the version that build expects. It is a check that the file on disk is the one
#: this panel was tested against -- not a signature, and not proof against somebody who can write
#: to the program folder. Bump it whenever the broker's behaviour or the guard's rules change.
VERSION = "1.4"

#: The name of the root an agent means when it names none. Kept in step with `broker_policy.HOME`.
HOME = "vault"

#: How a session with more than one folder says which one it means. A NAME, never a path: the
#: alternative -- letting the first segment of the path pick the root -- makes "app/x" ambiguous
#: the day a real folder called app exists inside the vault, and an ambiguous lock is not one.
ROOT_ARG = {"root": {"type": "string",
                     "description": "Which of your folders. Leave it out for your main one."}}

TOOLS = [
    {"name": "list_files", "description": "List the files in your folder, or in a sub-folder of it.",
     "inputSchema": {"type": "object", "properties": {"folder": {"type": "string"}, **ROOT_ARG},
                     "additionalProperties": False}},
    # In parts: Civil was handed a 1,564-line catalogue and could not read it at all --
    # the whole file went back in one answer. A long file now comes back a part at a time, and says so.
    {"name": "read_file", "description": "Read a text file from your folder. Give its name relative to your folder. "
                                         "A long file comes back in parts: the answer says which lines it holds "
                                         "and the offset to continue from. offset is the first line (1 = the top), "
                                         "limit how many lines.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"},
                                                      "offset": {"type": "integer", "minimum": 1},
                                                      "limit": {"type": "integer", "minimum": 1},
                                                      **ROOT_ARG},
                     "required": ["path"], "additionalProperties": False}},
    {"name": "write_file", "description": "Write a text file in your folder. Give its name relative to your folder. "
                                          "For a change to a file that exists, use edit_file instead.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"},
                                                      **ROOT_ARG},
                     "required": ["path", "content"], "additionalProperties": False}},
    # The parity tools, so the panel matches the experience of Claude Code or Codex: tools inside
    # the broker, so the lock stays whole. A locked session has no Edit and no TodoWrite of its own;
    # these are the same hands, held here.
    {"name": "edit_file", "description": "Change part of a text file in your folder: old_string is replaced by "
                                         "new_string. old_string must appear exactly once unless replace_all is true.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "old_string": {"type": "string"},
                                                      "new_string": {"type": "string"},
                                                      "replace_all": {"type": "boolean"}, **ROOT_ARG},
                     "required": ["path", "old_string", "new_string"], "additionalProperties": False}},
    {"name": "search_files", "description": "Find text in the files of your folder, or of a sub-folder of it. "
                                            "Answers file:line: text, case-insensitive.",
     "inputSchema": {"type": "object", "properties": {"pattern": {"type": "string"}, "folder": {"type": "string"},
                                                      **ROOT_ARG},
                     "required": ["pattern"], "additionalProperties": False}},
    # Seeing: a crop of a catalogue page, a photo of a drawing the user handed in. The
    # engine's own Read shows a picture; a locked session had nothing that could. Bytes are read
    # through the same guard as read_file, and only a real PNG, JPEG, GIF or WebP goes back.
    {"name": "view_image", "description": "Look at a picture in your folder (PNG, JPEG, GIF or WebP): a page "
                                          "crop a program made, or a photo the user handed in.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, **ROOT_ARG},
                     "required": ["path"], "additionalProperties": False}},
    {"name": "update_tasks", "description": "Show the user your task list for this work. Send the whole list "
                                            "every time; keep exactly one task in_progress while you work.",
     "inputSchema": {"type": "object", "properties": {"tasks": {"type": "array", "items": {
         "type": "object", "properties": {"content": {"type": "string"},
                                          "status": {"type": "string",
                                                     "enum": ["pending", "in_progress", "completed"]}},
         "required": ["content", "status"], "additionalProperties": False}}},
                     "required": ["tasks"], "additionalProperties": False}},
]
#: SKILLS (slash commands and skills in the lock). A locked Claude
#: session runs with `--disable-slash-commands`, which the CLI's own help calls "Disable all skills",
#: and Codex runs with `skill_search` off. So the skills the panel gave a minion (copied into its
#: folder by `skills.apply`) never reached it. This is the same hand, held here: the listing goes in
#: the tool's description -- which is where Claude Code puts its own -- and a call returns the text.

#: WHAT IT CAN REACH: files under `.claude/skills/` of the minion's MAIN folder, read through that
#: folder's guard, and only under a name found there when the broker started. A name the agent makes
#: up is refused; nothing is read from anywhere a read_file of the same path would not reach.
SKILLS_DIR = ".claude/skills"
SKILL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
#: A listing, not a library: the description is sent with every turn.
MOST_SKILLS, SKILL_DESC, SKILL_TEXT = 60, 300, 200_000
USE_SKILL = {"name": "use_skill", "inputSchema": {
    "type": "object", "properties": {"name": {"type": "string"}},
    "required": ["name"], "additionalProperties": False}}

#: THE BOX. A skill's program, run for this agent -- never by it. The agent names a
#: skill it was given and a program of that skill; the broker runs the PANEL'S copy of it (never the one
#: in the agent's folder, which the agent could have changed), in that (agent, skill) pair's room, at the
#: tier the POLICY says: in the box without the network, in the box with it, or open on the machine if
#: the person consented. Everything about where and how comes from the policy; the request gives names.
RUN_PROGRAM = {"name": "run_skill_program", "inputSchema": {
    "type": "object", "properties": {
        "skill": {"type": "string"},
        "program": {"type": "string", "description": "The program's path inside the skill, e.g. scripts/tool.py"},
        "args": {"type": "array", "items": {"type": "string"}},
        "files": {"type": "array", "items": {"type": "string"},
                  "description": "Files from your folder to hand the program; it finds them at in/<name>."}},
    "required": ["skill", "program"], "additionalProperties": False}}
MOST_ARGS, MOST_ARG, MOST_FILES_IN, MOST_MADE = 30, 2000, 10, 20
#: The same as the upload cap (uploads.py max_mb): a file the user could send can reach a tool.
BOX_FILE_MOST = 50 * 1024 * 1024
OUT_TEXT, ERR_TEXT = 20_000, 4_000
#: Where what a program makes lands in the agent's folder: outputs/<skill>/<name>.
OUTPUTS = "outputs"


def run_program_tool(boxed: dict) -> dict:
    head = ("Run a program of one of your skills. The skill's instructions name its programs; pass the "
            "program's path inside the skill and its arguments as a list. It runs in a room of its own: "
            "it keeps its data there between calls, it cannot see your folder, and files you list in "
            "`files` are copied in for it at in/<name>. Files it writes come back to "
            f"{OUTPUTS}/<skill>/ in your folder.")
    listing = "\n".join(f"- {name}: " + ", ".join(one.get("runnable") or []) for name, one in sorted(boxed.items()))
    # A built-in skill is not in the agent's folder, so use_skill cannot read it: its words come here.
    about = "".join(f"\n\n## {name}\n{str(one['about']).strip()}" for name, one in sorted(boxed.items())
                    if isinstance(one.get("about"), str) and one["about"].strip())
    return {**RUN_PROGRAM, "description": f"{head}\n\nSkills with programs:\n{listing}{about}"}


#: The tools that change a file, and so are refused in a read-only folder.
WRITERS = {"write_file", "edit_file"}
#: Bounds on a search, so one call cannot walk a whole disk's worth of folder or answer with a book.
SEARCH_FILES, SEARCH_HITS, SEARCH_DEPTH = 2000, 50, 8
#: One read_file answer at most: below what an engine takes from a tool in one answer (Claude Code
#: refuses a tool answer over 25,000 tokens by default), with room for Arabic, which costs more tokens
#: per character than English. A file up to this size comes back whole, exactly as before.
READ_PART_CHARS = 30_000
#: The largest picture view_image hands over: the engine refuses an image over 5 MB once encoded, and
#: base64 makes 3.75 MB of bytes into 5.
IMAGE_MOST = 3_750_000
#: A picture is known by its first bytes, never by its name.
IMAGE_KINDS = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
               (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"))
TASK_STATES = {"pending", "in_progress", "completed"}
ALLOWED_ARGS = {t["name"]: set(t["inputSchema"]["properties"]) for t in (*TOOLS, USE_SKILL, RUN_PROGRAM)}


def skill_summary(text: str) -> str:
    """The `description:` of a SKILL.md header, folded lines joined -- or its first line of prose.

    A small reader on purpose: the broker imports nothing of the panel's (skills.py reads settings
    and the vault), because what it imports is part of what the lock trusts.
    """
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        said, inside = "", False
        for line in lines[1:]:
            if line.strip() == "---":
                break
            if line.startswith((" ", "\t")) and inside:
                said += " " + line.strip()
                continue
            key, _, held = line.partition(":")
            inside = key.strip().lower() == "description"
            if inside:
                held = held.strip()
                said = "" if held in (">", "|", ">-", "|-") else held.strip("\"'")
        if said.strip():
            return said.strip()[:SKILL_DESC]
    for line in lines:
        line = line.strip().lstrip("#").strip()
        if line and line != "---":
            return line[:SKILL_DESC]
    return ""


def use_skill_tool(skills: dict[str, str]) -> dict:
    """The tool as this session sees it: the listing is its description, as Claude Code's is."""
    head = ("Load one of your skills: instructions written for a kind of task. When a request "
            "matches one below, call this with its name before you start, and follow what it says. "
            f"Files a skill mentions are in {SKILLS_DIR}/<name>/ in your folder; read_file reads them.")
    listing = "\n".join(f"- {name}: {said}" for name, said in sorted(skills.items()))
    return {**USE_SKILL, "description": f"{head}\n\nYour skills:\n{listing}" if listing
            else f"{head}\n\nYou have no skills yet."}


class Broker:
    def __init__(self, policy_path: str, identity: str, log_path: str | None = None):
        """One agent's folders, read from the policy and never from a request.

        MORE THAN ONE FOLDER. Most agents have exactly one, and for them nothing below
        changes: no `roots` in the policy means one guard, named `vault`, and an agent that never
        says `root` never notices. A coding agent is the exception -- its code can live in granted
        folders outside the vault, and a session that cannot reach them cannot do its work.

        Each root carries its own leave to write. A read-only root is refused at `write_file`
        before the guard is asked, because the guard's job is "inside this folder", not "may this
        agent change it".
        """
        policy = json.loads(Path(policy_path).read_text(encoding="utf-8"))
        agents = policy.get("agents")
        if not isinstance(agents, dict) or identity not in agents:
            raise ValueError("identity not in policy")
        agent = agents[identity] if isinstance(agents[identity], dict) else {}
        root = agent.get("root")
        if not isinstance(root, str) or not root:
            raise ValueError("no folder for this identity")
        stated = agent.get("roots")
        if stated is None:
            stated = {HOME: {"root": root, "write": True}}
        if not isinstance(stated, dict) or not stated:
            raise ValueError("the roots in this policy are not a table")
        self.identity = identity
        self.home = agent.get("home") or HOME
        self.guards, self.writable = {}, {}
        for name, one in stated.items():
            where = one.get("root") if isinstance(one, dict) else None
            if not isinstance(name, str) or not name or not isinstance(where, str) or not where:
                raise ValueError("a root in this policy has no name or no folder")
            self.guards[name] = Guard(where)     # raises if the folder is missing
            self.writable[name] = bool(one.get("write", False))
        if self.home not in self.guards:
            raise ValueError("this policy has no main folder")
        #: The one-root sessions keep the attribute they always had, so nothing that reads it breaks.
        self.guard = self.guards[self.home]
        self.log_path = log_path
        #: Read once, at start: the listing is what tools/list says, and a session asks that once.
        self.skills = self._find_skills()
        self.tools = [*TOOLS, use_skill_tool(self.skills)]
        #: The box: only skills the policy lists, and only when it names where the box lives.
        box_section = agent.get("box") if isinstance(agent.get("box"), dict) else {}
        self.box_state = box_section.get("state")
        self.box_wheels = box_section.get("wheels")
        stated_box = box_section.get("skills") if isinstance(box_section.get("skills"), dict) else {}
        self.boxed = {name: one for name, one in stated_box.items()
                      if SKILL_NAME.match(str(name)) and isinstance(one, dict) and one.get("store")} \
            if isinstance(self.box_state, str) and self.box_state else {}
        if self.boxed:
            self.tools.append(run_program_tool(self.boxed))

    def _find_skills(self) -> dict[str, str]:
        """name -> what it is for, from the main folder's skills shelf. Absent shelf: no skills."""
        try:
            entries = self.guard.list(SKILLS_DIR)
        except Refused:
            return {}
        found: dict[str, str] = {}
        for entry in entries:
            name = entry[:-1] if entry.endswith("/") else ""
            if not SKILL_NAME.match(name) or len(found) >= MOST_SKILLS:
                continue
            try:
                found[name] = skill_summary(self.guard.read(f"{SKILLS_DIR}/{name}/SKILL.md"))
            except Refused:
                continue                    # a folder with no SKILL.md is not a skill
        return found

    def _log(self, tool: str, arg: str, ok: bool, why: str = "", root: str = "") -> None:
        if not self.log_path:
            return
        row = {"t": round(time.time(), 3), "who": self.identity, "tool": tool, "arg": arg, "ok": ok,
               "why": why}
        if root:
            # Which folder a call landed in, so a log of a multi-root session still answers "where".
            row["root"] = root
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def call(self, name: str, args: object) -> tuple[str, bool]:
        """(text, is_error). Every refusal is a normal result the agent can read, never a crash."""
        if name not in ALLOWED_ARGS:
            self._log(str(name), "", False, "unknown tool")
            return "unknown tool", True
        if not isinstance(args, dict) or set(args) - ALLOWED_ARGS[name]:
            # An agent_id, an identity or anything unexpected: refused, not ignored.
            self._log(name, "", False, "unexpected arguments")
            return "refused: unexpected arguments", True
        arg = str(args.get("path", args.get("folder", args.get("pattern", ""))))
        if name == "update_tasks":
            # Touches no folder: it is what the minion shows, not what it does. Checked for shape
            # all the same, because the panel draws it.
            return self._tasks(args.get("tasks"))
        if name == "use_skill":
            return self._skill(args.get("name"))
        if name == "run_skill_program":
            return self._run_program(args)
        where = args.get("root") or self.home
        if not isinstance(where, str) or where not in self.guards:
            # The names of the other roots are not a secret from this agent -- they are its own
            # folders -- but a wrong one is still a refusal and never a fall back to the main one.
            self._log(name, arg, False, "unknown folder")
            return f"refused: you have no folder called that. Yours: {', '.join(sorted(self.guards))}", True
        guard = self.guards[where]
        if name in WRITERS and not self.writable[where]:
            self._log(name, arg, False, "read-only folder", where)
            return "refused: that folder is read-only for you", True
        try:
            if name == "read_file":
                out = self._read(guard, args)
            elif name == "write_file":
                out = guard.write(args.get("path"), args.get("content"))
            elif name == "edit_file":
                out = self._edit(guard, args)
            elif name == "search_files":
                out = self._search(guard, args.get("pattern"), args.get("folder", ""))
            elif name == "view_image":
                out = self._image(guard, args.get("path"))
            else:
                out = "\n".join(guard.list(args.get("folder", ""))) or "(empty)"
        except Refused as why:
            self._log(name, arg, False, str(why), where)
            return f"refused: {why}", True
        self._log(name, arg, True, "", where)
        return out, False

    @staticmethod
    def _image(guard: Guard, path: object) -> list[dict]:
        """The picture as MCP image content. What the file IS decides, from its first bytes."""
        data = guard.read_bytes(path, IMAGE_MOST)
        kind = next((mime for head, mime in IMAGE_KINDS if data.startswith(head)), None)
        if kind is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            kind = "image/webp"
        if kind is None:
            raise Refused("that file is not a PNG, JPEG, GIF or WebP picture")
        return [{"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": kind}]

    @staticmethod
    def _read(guard: Guard, args: dict) -> str:
        """A file, or a part of it. With no offset or limit and a file that fits one answer, the text
        alone -- what read_file always answered. Otherwise whole lines from `offset`, as many as fit,
        closed by a line that says which ones they were and where to go on from."""
        offset, limit = args.get("offset"), args.get("limit")
        for said in (offset, limit):
            if said is not None and (not isinstance(said, int) or isinstance(said, bool) or said < 1):
                raise Refused("offset and limit are whole numbers from 1")
        first = offset or 1
        try:
            text = guard.read(args.get("path"))
        except TooLarge:
            # Past MAX_READ the file is never held whole (a drawing refused even with a
            # range): a ranged read streams it and keeps only its lines; a whole read is refused.
            if offset is None and limit is None:
                raise Refused("file too large to read whole; read it in parts with offset and limit "
                              "(e.g. offset=1, limit=500), then go on from where each part says") from None
            window, total = guard.read_lines(args.get("path"), first, limit, READ_PART_CHARS)
        else:
            if offset is None and limit is None and len(text) <= READ_PART_CHARS:
                return text
            lines = text.splitlines(keepends=True)
            window, total = lines[first - 1:], len(lines)
        if first > total:
            raise Refused(f"the file has {total} lines")
        taken, size = 0, 0
        while taken < len(window) and (limit is None or taken < limit):
            if size + len(window[taken]) > READ_PART_CHARS:
                break
            size += len(window[taken])
            taken += 1
        part, cut = "".join(window[:taken]), ""
        if not taken:                                  # this one line is longer than a whole answer
            part, taken = window[0][:READ_PART_CHARS], 1
            cut = f" Line {first} is longer than one answer; only its start is shown."
        last = first + taken - 1
        more = f" Continue with offset={last + 1}." if last < total else " That is the end of the file."
        return f"{part.rstrip(chr(13) + chr(10))}\n\n(lines {first}-{last} of {total}.{cut}{more})"

    @staticmethod
    def _edit(guard: Guard, args: dict) -> str:
        """Read, replace, write -- every step through the guard, so an edit is held to exactly what a
        read and a write are. A miss is a refusal the agent can read, never a guess at what it meant."""
        old, new = args.get("old_string"), args.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str):
            raise Refused("old_string and new_string must be text")
        if not old:
            raise Refused("old_string is empty; use write_file for a new file")
        if old == new:
            raise Refused("old_string and new_string are the same")
        text = guard.read(args.get("path"))
        found = text.count(old)
        if not found:
            raise Refused("old_string was not found in the file")
        if found > 1 and not args.get("replace_all"):
            raise Refused(f"old_string appears {found} times; give more of the text around it, "
                          "or set replace_all")
        guard.write(args.get("path"), text.replace(old, new) if args.get("replace_all")
                    else text.replace(old, new, 1))
        return f"edited: {found if args.get('replace_all') else 1} change(s)"

    @staticmethod
    def _search(guard: Guard, pattern: object, folder: object) -> str:
        """Walk with the guard's own listing and read with its own read: a search reaches nothing a
        read_file of the same name would not. A folder that is a link is never walked, because the
        listing does not mark one as a folder."""
        if not isinstance(pattern, str) or not pattern.strip():
            raise Refused("pattern is empty")
        start = str(folder or "").strip("/\\")
        needle, hits, seen, big = pattern.lower(), [], 0, []
        queue = [(start, 0)]
        while queue and len(hits) < SEARCH_HITS and seen < SEARCH_FILES:
            here, depth = queue.pop(0)
            for name in guard.list(here):
                rel = f"{here}/{name}" if here else name
                if name.endswith("/"):
                    if depth < SEARCH_DEPTH:
                        queue.append((rel.rstrip("/"), depth + 1))
                    continue
                seen += 1
                if seen > SEARCH_FILES:
                    break
                try:
                    text = guard.read(rel)
                except TooLarge:
                    big.append(rel)                 # said, not skipped in silence
                    continue
                except Refused:
                    continue                        # not text, or refused: not a hit
                for number, line in enumerate(text.splitlines(), 1):
                    if needle in line.lower():
                        hits.append(f"{rel}:{number}: {line.strip()[:200]}")
                        if len(hits) >= SEARCH_HITS:
                            break
                if len(hits) >= SEARCH_HITS:
                    break
        skipped = ("\n(not searched, too large to search whole -- read it in parts with read_file offset and "
                   "limit: " + ", ".join(big[:10]) + ")") if big else ""
        if not hits:
            return "(no matches)" + skipped
        more = "\n(more matches not shown; narrow the pattern or the folder)" if len(hits) >= SEARCH_HITS else ""
        return "\n".join(hits) + more + skipped

    def _skill(self, name: object) -> tuple[str, bool]:
        """One skill's own words. Only a name found at start: a made-up one is not looked for."""
        if not isinstance(name, str) or name not in self.skills:
            self._log("use_skill", str(name)[:64], False, "unknown skill")
            known = ", ".join(sorted(self.skills)) or "none"
            return f"refused: you have no skill called that. Yours: {known}", True
        try:
            text = self.guard.read(f"{SKILLS_DIR}/{name}/SKILL.md")
        except Refused as why:
            self._log("use_skill", name, False, str(why))
            return f"refused: {why}", True
        self._log("use_skill", name, True)
        return (f'Skill "{name}". Its folder is {SKILLS_DIR}/{name}/ in yours.\n\n'
                f"{text[:SKILL_TEXT]}"), False

    def _run_program(self, args: dict) -> tuple[str, bool]:
        """One program of one boxed skill. Refusals are sentences the agent can act on."""
        import box                                   # the box is part of this unit; loaded when used
        skill, program = args.get("skill"), args.get("program")
        one = self.boxed.get(skill) if isinstance(skill, str) else None
        if one is None:
            self._log("run_skill_program", str(skill)[:64], False, "unknown skill")
            known = ", ".join(sorted(self.boxed)) or "none"
            return f"refused: you have no skill with programs called that. Yours: {known}", True
        opened = bool(one.get("open"))
        runnable = list(one.get("runnable") or [])
        if not isinstance(program, str) or program not in (*runnable, *(one.get("other") or [])):
            self._log("run_skill_program", f"{skill}:{str(program)[:64]}", False, "unknown program")
            return f"refused: {skill} has no program called that. Its programs: {', '.join(runnable) or 'none'}", True
        if program not in runnable:
            self._log("run_skill_program", f"{skill}:{program}", False, "not python")
            return ("refused: that program is not in Python, and the box runs Python alone. The user can "
                    "choose to run this skill open, on their own responsibility, from the skill's page."), True
        argv = args.get("args") or []
        if (not isinstance(argv, list) or len(argv) > MOST_ARGS or not all(
                isinstance(a, str) and len(a) <= MOST_ARG and not any(ch in a for ch in "\x00\r\n") for a in argv)):
            return f"refused: args is a list of at most {MOST_ARGS} one-line strings", True
        inbox, refused = self._inbox(args.get("files") or [])
        if refused:
            self._log("run_skill_program", f"{skill}:{program}", False, refused)
            return f"refused: {refused}", True
        # The internet for this program, not for its whole skill.
        per = one.get("net_programs")
        net = program in per if isinstance(per, list) else bool(one.get("net"))
        try:
            if opened:
                got = box.run_open(self.box_state, self.identity, one.get("id", skill), Path(one["store"]),
                                   program, argv, inbox=inbox)
            else:
                site = (box.packages(self.box_state, one.get("id", skill), Path(self.box_wheels), one["pip"])
                        if one.get("pip") and self.box_wheels else None)
                got = box.run(self.box_state, self.identity, one.get("id", skill), Path(one["store"]), program,
                              argv, net=net, site=site, inbox=inbox)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as why:
            self._log("run_skill_program", f"{skill}:{program}", False, type(why).__name__)
            return "refused: the program could not be started", True
        saved, lost = self._bring_back(skill, got["room"], got["made"])
        self._log("run_skill_program", f"{skill}:{program}", got["returncode"] == 0,
                  "open" if opened else ("box+net" if net else "box"))
        return self._report(got, one, opened, saved, lost), got["returncode"] != 0

    def _inbox(self, files: object) -> tuple[dict[str, bytes], str]:
        """Files the agent hands a program: read through the main folder's guard, by their base name."""
        if not isinstance(files, list) or len(files) > MOST_FILES_IN or not all(isinstance(f, str) for f in files):
            return {}, f"files is a list of at most {MOST_FILES_IN} names in your folder"
        inbox: dict[str, bytes] = {}
        for rel in files:
            leaf = rel.replace("\\", "/").rsplit("/", 1)[-1]
            if leaf in inbox:
                return {}, "two files with the same name"
            try:
                inbox[leaf] = self.guard.read_bytes(rel, BOX_FILE_MOST)
            except Refused as why:
                return {}, f"{rel}: {why}"
        return inbox, ""

    def _bring_back(self, skill: str, room: Path, made: list[str]) -> tuple[list[str], list[str]]:
        """What the program wrote, into outputs/<skill>/ of the agent's folder. Read through a guard on
        the room -- a link the program left there is refused, never followed -- and written through the
        agent's own guard, so it lands where a write_file of the same name would, and nowhere else."""
        if not made:
            return [], []
        room_guard, saved, lost = Guard(room), [], []
        for rel in made[:MOST_MADE]:
            target = f"{OUTPUTS}/{skill}/{rel}"
            try:
                data = room_guard.read_bytes(rel, BOX_FILE_MOST)
                self.guard.make_folders(target.rsplit("/", 1)[0])
                self.guard.write_bytes(target, data)
                saved.append(target)
            except Refused:
                lost.append(rel)
        lost += made[MOST_MADE:]
        return saved, lost

    @staticmethod
    def _report(got: dict, one: dict, opened: bool, saved: list[str], lost: list[str]) -> str:
        out = [f"exit code {got['returncode']}" + (" (stopped: it ran too long)" if got.get("timed_out") else "")]
        if got["stdout"].strip():
            out.append("output:\n" + got["stdout"][:OUT_TEXT])
        if got["stderr"].strip():
            out.append("errors:\n" + got["stderr"][-ERR_TEXT:])
        if saved:
            out.append("files saved in your folder: " + ", ".join(saved))
        if lost:
            out.append("files it made that could not be brought back: " + ", ".join(lost[:10]))
        said = got["stdout"] + got["stderr"]
        if got["returncode"] and not opened:
            # One sentence on why, in the words the person will see -- and the way out, which is theirs.
            if not one.get("net") and re.search(r"NameResolution|getaddrinfo|ConnectionError|URLError|"
                                                r"Max retries|socket\.gaierror|WinError 10013", said):
                out.append("why: this program needs the internet, and this skill's box has none.")
            elif re.search(r"ModuleNotFoundError|No module named", said):
                out.append("why: this program needs a package the box does not have.")
            elif re.search(r"PermissionError|Access is denied|WinError 5", said):
                out.append("why: it tried to reach something outside its room.")
            else:
                return "\n\n".join(out)
            out.append("The user can choose to run this skill open, on their own responsibility, from the "
                       "skill's page. Tell them that in one sentence; do not try to work around the box.")
        return "\n\n".join(out)

    def _tasks(self, tasks: object) -> tuple[str, bool]:
        ok = isinstance(tasks, list) and len(tasks) <= 50 and all(
            isinstance(t, dict) and set(t) == {"content", "status"} and isinstance(t["content"], str)
            and t["content"].strip() and t["status"] in TASK_STATES for t in tasks)
        self._log("update_tasks", str(len(tasks) if isinstance(tasks, list) else ""), ok,
                  "" if ok else "bad task list")
        if not ok:
            return ("refused: tasks is a list of at most 50 {content, status}, status one of "
                    "pending, in_progress, completed"), True
        return "tasks shown to the user", False

    def handle(self, msg: dict) -> dict | None:
        method, mid = msg.get("method"), msg.get("id")
        if mid is None:
            return None                      # notifications need no answer
        if method == "initialize":
            version = (msg.get("params") or {}).get("protocolVersion") or "2025-06-18"
            result = {"protocolVersion": version, "capabilities": {"tools": {}},
                      "serverInfo": {"name": "vault-broker", "version": VERSION}}
        elif method == "tools/list":
            result = {"tools": self.tools}
        elif method == "tools/call":
            params = msg.get("params") or {}
            text, err = self.call(params.get("name"), params.get("arguments", {}))
            # A list is content already (view_image's picture); anything else is one text block.
            content = text if isinstance(text, list) else [{"type": "text", "text": text}]
            result = {"content": content, "isError": err}
        elif method == "ping":
            result = {}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def main(argv: list[str]) -> int:
    if "--version" in argv:
        # Answered before anything else is read: the version check must not need a policy, a
        # folder, or any of the state a real session has.
        print(f"vault-broker {VERSION}")
        return 0
    opts = dict(zip(argv[::2], argv[1::2]))
    if "--policy" not in opts or "--identity" not in opts:
        print("broker: --policy and --identity are required", file=sys.stderr)
        return 2
    try:
        broker = Broker(opts["--policy"], opts["--identity"], opts.get("--log"))
    except (OSError, ValueError, Refused) as e:
        print(f"broker: cannot start: {type(e).__name__}", file=sys.stderr)
        return 2
    stdin = sys.stdin.buffer
    for raw in stdin:
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        reply = broker.handle(msg) if isinstance(msg, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
