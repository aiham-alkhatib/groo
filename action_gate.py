r"""The gate for external actions -- connector tools first.

A connector tool that sends, publishes, changes something off this machine or spends money runs only
after the user approved THAT call: this recipient, this content, this connector. Not "the tool", not
"always". How, measured on claude 2.1.207 with a fake connector (experiments/fake_connector):

    The driver adds a PreToolUse hook for every mcp__ tool (--settings). The hook sees the exact
    input the CLI is about to run, and its answer decides the call: deny -> the connector is never
    called; allow -> it runs once, with that same input. So the approval is bound to the input that
    executes; the model does not get to write the arguments again after the user said yes.

The steps, per call (tools/gate_hook.py <-> server /gate/* <-> this module):
    1. Who: minion and session come from a key the server derived (HMAC) when it built the flags,
       never from the tool's arguments.
    2. What kind: the server's own classification (settings.json "connector_tools"), never the
       tool's description of itself. read -> runs. action -> step 3. paid -> refused until its cost
       can be shown. Unknown, or a connector this minion was not given -> refused.
    3. An immutable record: action_id, the canonical input and its fingerprint, an expiry. The user
       sees it and answers for that fingerprint; a different one is a different action.
    4. One atomic step approved -> executing, only while unexpired and not cancelled. Used once: a
       second call with the same content is a new action and needs a new yes.
    5. executing -> succeeded | failed | blocked from the PostToolUse(Failure) hook; no answer by the next
       boot -> unknown. blocked = our broker's rule refused it before the service (not on the day's cap).
       Never retried by the gate.

Fail-closed by construction: a hook that crashes, times out or cannot reach the panel leaves the CLI's
own permission check, and connector tools are never in a minion's allowed tools (hub.decide refuses
to grant one), so the call is refused.

Honest limit: a minion with a shell on this machine can read the panel's address file and
talk to the panel as the panel. The approval path is guarded like every other panel write; it is not
out of a determined minion's reach until the sandbox exists. Written here so nobody claims otherwise.

THE BUTTON ONLY, AND A DAILY CAP CHECKED TWICE (after Anthropic's commerce-agents
blueprint). Theirs: "the preview button approves nothing, and an approval typed in the chat
does nothing"; limits are checked when the action is prepared and again when it runs, with the settings
in force at that moment. Here the only way to `approved` is `decide`, which the panel's approve sheet
calls with the fingerprint it was shown (server /api/actions): a "yes, send it" in a chat message -- or
in an email the minion read -- changes nothing. A capped tool (`daily_cap`, e.g. 15 Gmail drafts a day)
is refused at `check` once today's count is reached, and counted again at
`reserve`, so a cap lowered while the user looked at the sheet, or ten sheets approved at once, cannot pass it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import sys
import threading
import time
import uuid

import file_claims
import i18n
from pathlib import Path
from typing import Any, Callable, Iterable
import instance

ROOT = Path(__file__).resolve().parent
DB = instance.state_dir() / "actions.local.sqlite"
HOOK = ROOT / "tools" / "gate_hook.py"

TTL = 540            # seconds an action waits for the user; under the hook's own timeout, so we answer first
HOOK_TIMEOUT = 600   # what the CLI waits for the hook
MAX_INPUT = 64_000   # characters of canonical input kept and shown; more is refused, not cut

KINDS = {"read", "action", "paid"}
LIVE = ("pending", "approved")

# (minion id, full mcp tool name) -> (connector name, tool, kind) or None when unknown / not given.
Classify = Callable[[str, str], "tuple[str, str, str] | None"]
# (connector name, tool) -> how many may run in one day, or None for no cap. Asked at each check.
DailyCap = Callable[[str, str], "int | None"]
# What counts against the cap: let through, whatever came of it -- except a call our own broker refused
# by a rule before it reached the service ("blocked"): nothing was written,
# so a poisoned mail cannot use up the day's drafts by getting the agent to aim at addresses the rule stops.
SPENT = ("executing", "succeeded", "failed", "unknown")
# How a broker says a rule stopped the call (mail_broker.call: "blocked by the rule <name>:..."). Only an
# error answer counts: a call that ran and returned these words in its text is still spent.
BLOCKED = re.compile(r"^(?:error:\s*)?blocked by the rule [a-z_]+:", re.I)
# (minion, connector, tool, input) -> what the paper shows beside the input, read by the program and not
# said by the agent (a draft's attachments, each name and size -- mcp_runtime.facts), or None.
# Asked when the call is checked and each time the paper is drawn. Raises Unshown for a call the tool
# behind it would refuse by a rule anyway: no paper, no yes asked for, nothing counted on the day's cap.
Facts = Callable[[str, str, str, Any], "dict[str, Any] | None"]


class Unshown(Exception):
    """A call the paper will not offer: refused by the rule named, before the user is asked."""

    def __init__(self, rule: str, why: str) -> None:
        super().__init__(why)
        self.rule = rule


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class Gate:
    def __init__(self, path: Path | str = DB, classify: Classify | None = None,
                 publish: Callable[..., None] | None = None, clock: Callable[[], float] = time.time,
                 ttl: float = TTL, daily_cap: DailyCap | None = None, facts: Facts | None = None) -> None:
        self.classify = classify or (lambda minion, tool: None)
        self.daily_cap = daily_cap or (lambda connector, tool: None)
        self.facts = facts or (lambda minion, connector, tool, tool_input: None)
        self.publish = publish or (lambda kind, **data: None)
        self.clock = clock
        self.ttl = ttl
        self.port: int | None = None           # set by the server once it listens; no port, no connectors
        self._secret = secrets.token_bytes(32)  # per run: keys from an older run mean nothing
        self._lock = threading.RLock()       # re-entered: a locked step reads a row through _row
        self._changed = threading.Condition(self._lock)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""CREATE TABLE IF NOT EXISTS actions (
            id TEXT PRIMARY KEY, minion TEXT NOT NULL, session TEXT NOT NULL, task TEXT,
            connector TEXT NOT NULL, tool TEXT NOT NULL, tool_use_id TEXT, input TEXT NOT NULL,
            fingerprint TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL,
            decided REAL, finished REAL, note TEXT)""")

    # ---- who is asking ---------------------------------------------------------------------------

    def key(self, minion: str, session: str) -> str:
        return hmac.new(self._secret, f"{minion}\n{session}".encode(), hashlib.sha256).hexdigest()

    def verify(self, minion: str, session: str, key: str) -> bool:
        return bool(minion and session and key) and hmac.compare_digest(self.key(minion, session), str(key))

    def flags(self, minion: str, session: str) -> list[str]:
        """The --settings that put every mcp__ call of this session through the gate -- and, before
        it runs, every edit of a file, which the server hands to the file claims instead: another
        session editing the same file stops this one and asks the user."""
        if not self.port:
            return []
        hook = f'"{sys.executable}" "{HOOK}" {self.port} {minion} {session} {self.key(minion, session)}'
        one = [{"type": "command", "command": hook, "timeout": HOOK_TIMEOUT}]
        return ["--settings", canonical({"hooks": {"PreToolUse": [{"matcher": "mcp__.*", "hooks": one},
                                                                  {"matcher": file_claims.MATCHER, "hooks": one}],
                                                   "PostToolUse": [{"matcher": "mcp__.*", "hooks": one}],
                                                   # a tool answering with an error ends here, not
                                                   # above -- without it the row stays "executing"
                                                   # until a boot makes it unknown
                                                   "PostToolUseFailure": [{"matcher": "mcp__.*", "hooks": one}]}})]

    # ---- the call --------------------------------------------------------------------------------

    def check(self, minion: str, session: str, tool: str, tool_input: Any, tool_use_id: str = "",
              task: str | None = None, wait: bool = True) -> dict[str, str]:
        """Decide one call. Blocks while the user decides (up to the TTL) unless wait=False, which
        returns {"decision": "wait", "action": id} -- for tests and for callers that poll."""
        known = self.classify(minion, tool)
        if not known or known[2] not in KINDS:
            # These reasons go to the model, which says them to the user in its own words: English and
            # "the user", never a name (a minion can quote the refusal as it is).
            return self._no(f"The tool {tool} is not classified or not given to this minion, so it was "
                            "blocked. The user has to classify it first.", "not_classified")
        connector, short, kind = known
        if kind == "read":
            return {"decision": "allow", "reason": "read"}
        if kind == "paid":
            return self._no(f"{short}: a paid action whose cost is not known, so it is not offered for "
                            "approval.", "cost_unknown")

        over = self._over_cap(connector, short)
        if over is not None:
            return self._no(f"{short}: today's limit of {over} is reached, so nothing was prepared. It opens "
                            "again tomorrow, or the user can raise it in the settings.", "daily_cap")
        text = canonical(tool_input if tool_input is not None else {})
        if len(text) > MAX_INPUT:
            return self._no(f"{short}: the content is longer than can be shown to the user, so it was "
                            "blocked.", "too_long_to_show")
        try:
            self.facts(minion, connector, short, tool_input)
        except Unshown as why:
            return self._no(f"blocked by the rule {why.rule}: {why} -- so nothing was prepared.", why.rule)
        except Exception as why:                  # noqa: BLE001 -- facts that cannot be read are no paper
            print(f"[gate] facts for {short}: {type(why).__name__}: {why}", file=sys.stderr, flush=True)
            return self._no(f"{short}: what it would attach could not be read, so it was blocked.", "unreadable")
        now = self.clock()
        action = {"id": uuid.uuid4().hex, "minion": minion, "session": session, "task": task,
                  "connector": connector, "tool": short, "tool_use_id": tool_use_id or None,
                  "input": text, "created": now, "expires": now + self.ttl}
        action["fingerprint"] = hashlib.sha256(canonical(
            {k: action[k] for k in ("minion", "session", "connector", "tool", "input")}).encode()).hexdigest()
        with self._lock:
            self._db.execute(
                "INSERT INTO actions (id, minion, session, task, connector, tool, tool_use_id, input,"
                " fingerprint, state, created, expires) VALUES (?,?,?,?,?,?,?,?,?, 'pending', ?, ?)",
                (action["id"], minion, session, task, connector, short, action["tool_use_id"], text,
                 action["fingerprint"], now, action["expires"]))
        self.publish("action", **self.card(action["id"]))
        if not wait:
            return {"decision": "wait", "action": action["id"]}
        return self.wait(action["id"])

    def wait(self, action_id: str, timeout: float | None = None) -> dict[str, str]:
        """Until the user answers, the action expires or is cancelled; then the one atomic step."""
        with self._changed:
            while True:
                row = self._row(action_id)
                if row is None:
                    return self._no("There is no action with this id.", "no_such_action")
                if row["state"] != "pending":
                    break
                left = row["expires"] - self.clock()
                if timeout is not None:
                    left = min(left, timeout)
                if left <= 0:
                    self._db.execute("UPDATE actions SET state='expired', decided=? WHERE id=? AND state='pending'",
                                     (self.clock(), action_id))
                    break
                self._changed.wait(min(left, 1.0))
        return self.reserve(action_id)

    def reserve(self, action_id: str) -> dict[str, str]:
        """approved -> executing, once, while it is still valid. Everything else is a no."""
        with self._lock:
            # The cap again, as it is now: approved is not a pass past it.
            row = self._row(action_id)
            over = self._over_cap(row["connector"], row["tool"]) \
                if row is not None and row["state"] == "approved" else None
            if over is not None:
                self._db.execute("UPDATE actions SET state='over_cap', decided=? WHERE id=? AND state='approved'",
                                 (self.clock(), action_id))
        if over is not None:
            self.publish("action", **self.card(action_id))
            return self._no(f"{row['tool']}: today's limit of {over} was reached before it ran, so nothing was "
                            "sent. It opens again tomorrow.", "daily_cap")
        with self._lock:
            done = self._db.execute(
                "UPDATE actions SET state='executing' WHERE id=? AND state='approved' AND expires>?",
                (action_id, self.clock())).rowcount
            row = self._row(action_id)
        if done == 1:
            self.publish("action", **self.card(action_id))
            return {"decision": "allow", "reason": "The user approved this very action.", "action": action_id}
        state = row["state"] if row else "missing"
        if state == "approved":           # approved, but too late: expire it rather than run it
            with self._lock:
                self._db.execute("UPDATE actions SET state='expired' WHERE id=? AND state='approved'", (action_id,))
            self.publish("action", **self.card(action_id))
        why = {"denied": "The user declined this action.",
               "expired": "The time to approve ran out, and nothing was sent.",
               "cancelled": "The task was cancelled before it ran, and nothing was sent.",
               "approved": "The time to approve ran out, and nothing was sent."
               }.get(state, "This approval was already used or is not valid.")
        code = {"denied": "denied_by_user", "expired": "approval_expired", "approved": "approval_expired",
                "cancelled": "cancelled_before_sending"}.get(state, "approval_not_valid")
        return self._no(why, code)

    # ---- the user's answer -----------------------------------------------------------------------------

    def decide(self, action_id: str, fingerprint: str, approve: bool) -> dict[str, Any]:
        """Only for the fingerprint the user was shown, only while it waits."""
        with self._changed:
            row = self._row(action_id)
            if row is None:
                return {"ok": False, "error": i18n.t("server.gate.error.no-action")}
            if not hmac.compare_digest(str(fingerprint or ""), row["fingerprint"]):
                return {"ok": False, "error": i18n.t("server.gate.error.changed")}
            if row["state"] != "pending":
                return {"ok": False, "error": i18n.t("server.gate.error.not-waiting"), "state": row["state"]}
            if row["expires"] <= self.clock():
                self._db.execute("UPDATE actions SET state='expired', decided=? WHERE id=?", (self.clock(), action_id))
                self._changed.notify_all()
                return {"ok": False, "error": i18n.t("server.gate.error.expired"), "state": "expired"}
            state = "approved" if approve else "denied"
            self._db.execute("UPDATE actions SET state=?, decided=? WHERE id=? AND state='pending'",
                             (state, self.clock(), action_id))
            self._changed.notify_all()
        self.publish("action", **self.card(action_id))
        return {"ok": True, "state": state}

    def cancel(self, minion: str | None = None, task: str | None = None, spare: Iterable[str] = ()) -> int:
        """A cancelled task or a stopped turn: what has not been reserved never runs.

        `spare`: engine sessions left alone -- a minion's other seats, which share its id here (the
        id is the minion's own, for its permissions) and are stopped on their own."""
        where, args = ["state IN ('pending','approved')"], []
        if minion:
            where.append("minion=?"); args.append(minion)
        if task:
            where.append("task=?"); args.append(task)
        spare = [str(one) for one in spare if one]
        if spare:
            where.append(f"session NOT IN ({','.join('?' * len(spare))})"); args.extend(spare)
        with self._changed:
            ids = [r["id"] for r in self._db.execute(f"SELECT id FROM actions WHERE {' AND '.join(where)}", args)]
            for one in ids:
                self._db.execute("UPDATE actions SET state='cancelled', decided=? WHERE id=? AND state IN ('pending','approved')",
                                 (self.clock(), one))
            self._changed.notify_all()
        for one in ids:
            self.publish("action", **self.card(one))
        return len(ids)

    # ---- after the call ---------------------------------------------------------------------------

    def finish(self, minion: str, session: str, tool_use_id: str, ok: bool, said: str = "") -> bool:
        """The PostToolUse / PostToolUseFailure hook: what really happened to the call that was let
        through. `said` is the start of the tool's answer; a failure that a broker's rule made is "blocked"."""
        if not tool_use_id:
            return False
        state = "succeeded" if ok else "blocked" if BLOCKED.match(str(said or "").strip()) else "failed"
        with self._lock:
            done = self._db.execute(
                "UPDATE actions SET state=?, finished=? WHERE minion=? AND session=? AND tool_use_id=?"
                " AND state='executing'", (state, self.clock(), minion, session, tool_use_id)).rowcount
            row = self._db.execute("SELECT id FROM actions WHERE minion=? AND session=? AND tool_use_id=?",
                                   (minion, session, tool_use_id)).fetchone()
        if done and row:
            self.publish("action", **self.card(row["id"]))
        return bool(done)

    def recover(self) -> None:
        """At boot: nothing in flight survives a restart, and nothing is run again."""
        with self._changed:
            self._db.execute("UPDATE actions SET state='unknown', note='انقطع التشغيل قبل ما يوصل الجواب'"
                             " WHERE state='executing'")
            self._db.execute("UPDATE actions SET state='expired', note='انقطع التشغيل قبل القرار'"
                             " WHERE state IN ('pending','approved')")
            self._changed.notify_all()

    # ---- reading ----------------------------------------------------------------------------------

    def _day_start(self) -> float:
        """Local midnight of today, by the gate's clock."""
        now = self.clock()
        here = time.localtime(now)
        return now - (here.tm_hour * 3600 + here.tm_min * 60 + here.tm_sec)

    def used_today(self, connector: str, tool: str) -> int:
        """How many of this tool were let through since midnight -- for every minion: the cap protects
        one mailbox from being taken for spam, and every agent writes from the same one."""
        with self._lock:
            return self._db.execute(
                f"SELECT COUNT(*) FROM actions WHERE connector=? AND tool=? AND state IN ({','.join('?' * len(SPENT))})"
                " AND decided>=?", (connector, tool, *SPENT, self._day_start())).fetchone()[0]

    def _limit(self, connector: str, tool: str) -> int | None:
        try:
            limit = self.daily_cap(connector, tool)
            return None if limit is None else max(0, int(limit))
        except Exception as why:                    # noqa: BLE001 -- a broken setting is the safe cap: zero
            print(f"[gate] daily cap {connector}/{tool}: {why}", flush=True)
            return 0

    def _over_cap(self, connector: str, tool: str) -> int | None:
        """The limit when today's count has reached it, else None."""
        limit = self._limit(connector, tool)
        return limit if limit is not None and self.used_today(connector, tool) >= limit else None

    def _row(self, action_id: str) -> sqlite3.Row | None:
        with self._lock:     # one connection, many threads: every use of it holds the lock
            return self._db.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone()

    def card(self, action_id: str) -> dict[str, Any]:
        """What the user is shown: the real call, not a summary the minion wrote."""
        row = self._row(action_id)
        if row is None:
            return {}
        out = {"id": row["id"], "minion": row["minion"], "task_id": row["task"], "connector": row["connector"],
               "tool": row["tool"], "input": json.loads(row["input"]), "fingerprint": row["fingerprint"],
               "state": row["state"], "expires": row["expires"]}
        limit = self._limit(row["connector"], row["tool"])
        if limit is not None:
            out["today"] = {"used": self.used_today(row["connector"], row["tool"]), "limit": limit}
        if row["state"] == "pending":
            # Read again for each drawing: a file gone or changed since the check shows as it is now.
            try:
                out.update(self.facts(row["minion"], row["connector"], row["tool"], out["input"]) or {})
            except Exception as why:              # noqa: BLE001 -- the paper says it, and the broker refuses
                out["facts_error"] = str(why)[:200]
        return out

    def waiting(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute("SELECT id FROM actions WHERE state='pending' AND expires>? ORDER BY created",
                                    (self.clock(),)).fetchall()
        return [self.card(r["id"]) for r in rows]

    @staticmethod
    def _no(reason: str, code: str = "refused") -> dict[str, str]:
        """`reason` is the sentence the minion is shown. `code` is what the product passes on: a stable
        word the interface translates, with no name in it -- a model can quote a reason as it is."""
        return {"decision": "deny", "reason": reason, "code": code}
