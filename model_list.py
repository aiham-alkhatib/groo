r"""Which models each engine offers, asked of the engine itself -- the picker's list.

WHY: lists written by hand in ui/app.js fall behind: Claude's had Opus 5 and Sonnet 5 while the
engine ran Opus 5.5 and offered Fable 5.1.

THE TWO ROADS, measured before this was written (no prompt, nothing spent):

  CLAUDE `get_server_info` through the Agent SDK (sdk_worker.py --models): every session gets the
          list when it opens. Rows: value (an alias like "opus", or an id), displayName, description
          ("Opus 5.5 · Best for everyday, complex tasks"), supportedEffortLevels.
  CODEX the app server's `model/list`: id, displayName, description, hidden, supportedReasoningEfforts,
          and -- for a model on its way out -- `upgrade` and `upgradeInfo.retirementAt`
          ("GPT-5.5 retires on October 14, 2026. Switch to GPT-5.6 Sol").

Every field is read as optional: a shape we do not know gives fewer rows, never a crash. What is kept
is the list and nothing else -- no account, no plan detail.

WHAT A RETIRING MODEL DOES: `due()` names every minion on
a model whose retirement time has passed and which the engine names a replacement for. The hub moves
it and says so. Before that time the picker only notes it.
"""
from __future__ import annotations

import json
import re
import tempfile
import time

import plan_usage

#: The panel's picker has no "default" row (ui/app.js): every choice is a model by name.
SKIPPED = {"default"}


def _efforts(rows) -> list[str]:
    out = []
    for row in rows or []:
        name = row.get("reasoningEffort") if isinstance(row, dict) else row
        if isinstance(name, str) and name:
            out.append(name)
    return out


#: " with 1M context" -- the engine names the variant it runs (opus[1m]); the user reads the model, not
#: its window. The value keeps [1m].
_WINDOW = re.compile(r"\s+with\s+\S+\s+context$", re.I)


def tidy(label: str) -> str:
    return _WINDOW.sub("", label).strip() or label


def _label(row: dict) -> str:
    """"Opus 5.5" out of "Opus 5.5 · Best for..." -- the version the alias stands for today, which is
    what the user wants to read; the display name ("Opus") when the description says nothing usable."""
    description = str(row.get("description") or "")
    for mark in ("·", "•", "—", " - "):
        if mark in description:
            head = tidy(description.split(mark, 1)[0].strip())
            if head and len(head) <= 32:
                return head
    return tidy(str(row.get("displayName") or row.get("value") or row.get("id") or ""))


def claude_models(answer: dict) -> list[dict]:
    rows = []
    for row in (answer or {}).get("models") or []:
        if not isinstance(row, dict) or not isinstance(row.get("value"), str):
            continue
        if row["value"] in SKIPPED:
            continue
        rows.append({"value": row["value"], "label": _label(row),
                     "description": str(row.get("description") or ""),
                     "efforts": _efforts(row.get("supportedEffortLevels")),
                     "resolved": row.get("resolvedModel") or "", "upgrade": "", "retires_at": None})
    return rows


def codex_models(result: dict) -> list[dict]:
    rows = []
    for row in (result or {}).get("data") or []:
        if not isinstance(row, dict) or row.get("hidden"):
            continue
        value = row.get("model") or row.get("id")
        if not isinstance(value, str) or not value:
            continue
        info = row.get("upgradeInfo") if isinstance(row.get("upgradeInfo"), dict) else {}
        retires = info.get("retirementAt")
        # "GPT-5.6-Sol" -> "GPT-5.6 Sol": the dash before a word is a space, the one before a number stays.
        rows.append({"value": value, "label": re.sub(r"-(?=[A-Za-z])", " ", str(row.get("displayName") or value)),
                     "description": str(row.get("description") or ""),
                     "efforts": _efforts(row.get("supportedReasoningEfforts")),
                     "resolved": value, "upgrade": str(row.get("upgrade") or info.get("model") or ""),
                     "retires_at": float(retires) if isinstance(retires, (int, float)) else None})
    return rows


def read_claude(worker: list[str]) -> list[dict] | None:
    def feed(proc):
        proc.stdin.close()
        line = proc.stdout.readline()
        return {"answer": json.loads(line)} if line.strip() else None

    with tempfile.TemporaryDirectory(prefix="models-claude-", ignore_cleanup_errors=True) as where:
        got = plan_usage._run([*worker, "--models"], feed, where)
    return mark_newest(claude_models(got["answer"])) if got else None


def read_codex(codex: list[str]) -> list[dict] | None:
    def feed(proc):
        def send(msg):
            proc.stdin.write((json.dumps(msg) + "\n").encode())
            proc.stdin.flush()

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"clientInfo": {"name": "minion_panel", "title": "Minion panel", "version": "1"}}})
        pages, cursor = [], None
        for raw in proc.stdout:
            msg = json.loads(raw) if raw.strip() else {}
            if msg.get("id") == 1:
                send({"jsonrpc": "2.0", "method": "initialized"})
                send({"jsonrpc": "2.0", "id": 2, "method": "model/list", "params": {}})
            elif isinstance(msg.get("id"), int) and msg["id"] >= 2:
                result = msg.get("result") if isinstance(msg.get("result"), dict) else {}
                pages.extend(result.get("data") or [])
                cursor = result.get("nextCursor")
                if not cursor or msg["id"] >= 6:       # a few pages at most, never a loop
                    return {"result": {"data": pages}}
                send({"jsonrpc": "2.0", "id": msg["id"] + 1, "method": "model/list",
                      "params": {"cursor": cursor}})
        return {"result": {"data": pages}} if pages else None

    with tempfile.TemporaryDirectory(prefix="models-codex-", ignore_cleanup_errors=True) as where:
        got = plan_usage._run([*codex, "app-server"], feed, where)
    return mark_newest(codex_models(got["result"])) if got else None


#: Models a plan pays for from usage credits, not from its limits -- by family, the name without its
#: version, so the next Fable is locked the day it is listed. Anthropic's help centre
#: ("Claude Fable models on your plan", support.claude.com/en/articles/15424964): Fable runs on usage
#: credits on Pro, standard Team and Enterprise seats and the API, and inside the limits on Max and
#: premium seats. The engine's own list does not say it (its description, measured the same day, is
#: "For your toughest challenges"), so it is written here.
CREDIT_FAMILIES = {"claude": {"fable"}}
#: Plans whose limits include those models. "max" and anything named after it ("max_5x").
INCLUDED_ON = ("max",)
#: The official page the lock's explanation points to: why, and how credits are bought.
CREDITS_HELP = "https://support.claude.com/en/articles/15424964-claude-fable-models-on-your-plan"


def needs_credits(engine: str, row: dict) -> bool:
    """By family, or when the engine's description says so -- the first live read (the fixture in
    tests/test_model_list.py) carried "Requires usage credits"; a later read did not."""
    if "usage credits" in str(row.get("description") or "").lower():
        return True
    return _family(row.get("label") or row.get("value") or "")[0] in CREDIT_FAMILIES.get(engine, set())


def locked(engine: str, row: dict, plan: dict | None) -> bool:
    """Whether `row` may not be picked.

    Open only when the engine's own usage answer (plan_usage.py) shows it would be paid for: usage
    credits switched on, or a plan whose limits include it. Unknown -- no answer yet -- is locked: a
    pick that fails on its first turn is worse than a lock that opens a few minutes late."""
    if not needs_credits(engine, row):
        return False
    if not plan:
        return True
    return not (plan.get("extra_usage") or str(plan.get("plan") or "").lower().startswith(INCLUDED_ON))


def with_locks(lists: dict, plans: dict) -> dict:
    """The lists as the picker gets them: every row with `locked`, the plan it was judged on, and
    the page the lock points to."""
    out = {}
    for engine, rows in (lists or {}).items():
        plan = (plans or {}).get(engine) or {}
        out[engine] = []
        for row in rows or []:
            shut = locked(engine, row, plan)
            extra = {"help": CREDITS_HELP, "plan": plan.get("plan") or ""} if shut else {}
            # tidy() here too: a list saved still carries "with 1M context".
            out[engine].append({**row, "label": tidy(str(row.get("label") or "")) or row.get("value"),
                                "locked": shut, **extra})
    return out


def new_ones(seen: dict, lists: dict) -> dict:
    """{engine: [labels]} of models never seen before. An engine seen for the first time announces
    nothing -- the first list is where "new" is measured from, not news."""
    out = {}
    for engine, rows in lists.items():
        if engine not in seen:
            continue
        fresh = [r["label"] for r in rows if r["value"] not in set(seen[engine])]
        if fresh:
            out[engine] = fresh
    return out


def due(rows: list[dict], model: str, now: float | None = None) -> str:
    """The replacement for `model` when its retirement time has passed, or ''."""
    now = time.time() if now is None else now
    for row in rows:
        if row["value"] == model and row.get("upgrade") and row.get("retires_at") and row["retires_at"] <= now:
            return row["upgrade"]
    return ""


def _family(label: str) -> tuple[str, tuple]:
    """("gpt astra", (6)) out of "GPT-6 Astra": the name without its version, and the version."""
    words = re.findall(r"[A-Za-z]+", label.lower())
    version = tuple(int(n) for n in re.findall(r"\d+", label))
    return " ".join(words), version


def mark_newest(rows: list[dict]) -> list[dict]:
    """Each row with `newest`: only the latest version of each model is offered.

    Two things make a row old: the engine names a replacement for it (`upgrade`), or another row of
    the same model -- the same name without its version -- has a higher version. Kept in the list,
    only flagged: a minion still on an old one must see what it is on, and retirement needs the row."""
    best: dict[str, tuple] = {}
    for row in rows:
        name, version = _family(row.get("label") or row["value"])
        if version > best.get(name, ()):
            best[name] = version
    for row in rows:
        name, version = _family(row.get("label") or row["value"])
        row["newest"] = not row.get("upgrade") and version >= best.get(name, ())
    return rows
