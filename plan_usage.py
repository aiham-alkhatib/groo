r"""How much of each subscription is used, read from the engines themselves -- no turn spent.

WHY.
A meter read from Claude's rate-limit events has nothing to draw most of the time, because the engine
sends them only when a window CHANGES state, and Codex sends nothing of the kind in
`exec --json`. Both engines can say it on request.

THE TWO ROADS, found in the installed tools and measured before a
line of this was written:

  CLAUDE the control request `get_usage` with `skip_behaviors`, through the Agent SDK (the
          sanctioned road). The engine's own schema calls it "structured /usage data...
          plan rate-limit utilization", and names the flag "for callers that need only the plan
          rate limits, such as a usage meter". EXPERIMENTAL in the engine's words: the shape may
          change, so every field here is read as optional and a shape we do not know is "unknown",
          never a zero. Measured: 2.9 s, cost 0, no prompt sent.
  CODEX the app server's `account/rateLimits/read` -- the JSON-RPC interface its own editor
          extensions use. No thread is started. Measured: about 2 s.

Both run in a HIDDEN child that is ended with its whole tree (proctree): Codex comes through an npm
`cmd /c` shim, and a killed shim leaves the real process holding our pipe -- which is exactly how
the first probe hung.

WHAT IS KEPT: percentages, window lengths, reset times, the plan's name, whether extra usage pays
on. Never an account id, a token, or anything else the answers carry.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time
from datetime import datetime

import proctree

#: How long one read may take before it is given up on. Both measured at about 3 s.
TIMEOUT = 30

#: The windows a meter shows, in the panel's words.
WINDOW_WORDS = {"five_hour": "٥ ساعات", "seven_day": "الأسبوع"}


def _epoch(value) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) / 1000 if value > 1e12 else float(value)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _percent(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def claude_view(answer: dict, now: float) -> dict:
    """The `get_usage` answer as the panel keeps it."""
    limits = (answer or {}).get("rate_limits") or {}
    windows = []
    for key in ("five_hour", "seven_day"):
        row = limits.get(key)
        if isinstance(row, dict) and _percent(row.get("utilization")) is not None:
            windows.append({"key": key, "percent": _percent(row["utilization"]),
                            "resets_at": _epoch(row.get("resets_at"))})
    extra = limits.get("extra_usage") if isinstance(limits.get("extra_usage"), dict) else {}
    return {"engine": "claude", "plan": answer.get("subscription_type"), "windows": windows,
            "extra_usage": bool(extra.get("is_enabled")), "at": now,
            "known": bool(answer.get("rate_limits_available")) and bool(windows)}


def codex_view(result: dict, now: float) -> dict:
    """The app server's `account/rateLimits/read` result as the panel keeps it."""
    limits = (result or {}).get("rateLimits") or {}
    windows = []
    for slot in ("primary", "secondary"):
        row = limits.get(slot)
        if not isinstance(row, dict) or _percent(row.get("usedPercent")) is None:
            continue
        minutes = row.get("windowDurationMins")
        key = "five_hour" if minutes == 300 else "seven_day" if minutes == 10080 else f"{minutes}m"
        windows.append({"key": key, "percent": _percent(row["usedPercent"]),
                        "resets_at": _epoch(row.get("resetsAt"))})
    credits = limits.get("credits") if isinstance(limits.get("credits"), dict) else {}
    return {"engine": "codex", "plan": limits.get("planType"), "windows": windows,
            "extra_usage": bool(credits.get("hasCredits") or credits.get("unlimited")), "at": now,
            "known": bool(windows)}


def spent(view: dict | None, now: float) -> dict | None:
    """The window that stops this engine, as {window, resets_at}, or None. 100% used, nothing paying
    on, and its reset time not passed yet."""
    if not view or view.get("extra_usage"):
        return None
    worst = None
    for window in view.get("windows") or []:
        if (window.get("percent") or 0) < 100:
            continue
        resets = window.get("resets_at")
        if resets is not None and resets <= now:
            continue
        if worst is None or (resets or float("inf")) > (worst["resets_at"] or 0):
            worst = {"window": window["key"], "resets_at": resets}
    return worst


#: Logins that can run a turn but cannot read the plan's usage. `claude setup-token` makes a key
#: for inference only: with it in the environment, `get_usage` answers `rate_limits_available:
#: false` and no window (measured -- the panel inherits it from Windows' user variables,
#: set when the saved login had expired). With `without_key` the read goes without it,
#: so the engine uses the saved login. Turns keep the key either way.

#: A DEVICE SETTING, NOT A PRODUCT DEFAULT (`plan_usage.meter_on_saved_login`, off unless set):
#: the key says to no one which account it is for, so reading the saved login instead is right only
#: where someone has said both are the same account. On another machine they may not be,
#: and the meter would show another account's numbers under the user's name. There "—" is the honest answer.
USAGE_BLIND = ("CLAUDE_CODE_OAUTH_TOKEN",)


def _run(cmd: list[str], feed, cwd: str, env: dict | None = None) -> dict | None:
    """Start `cmd` hidden, let `feed(proc)` talk to it, and end the whole tree whatever happens."""
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, cwd=cwd, env=env, **proctree.hidden())
    answer: dict = {}
    reader = threading.Thread(target=lambda: answer.update(feed(proc) or {}), daemon=True)
    reader.start()
    reader.join(TIMEOUT)
    proctree.end(proc)
    return answer or None


def read_claude(worker: list[str], now: float | None = None, without_key: bool = False) -> dict | None:
    """Claude's plan usage through the SDK worker's `--usage`, or None when it did not answer.
    `without_key`: read through the saved login rather than a `setup-token` key (USAGE_BLIND)."""
    def feed(proc):
        proc.stdin.close()
        line = proc.stdout.readline()
        return {"answer": json.loads(line)} if line.strip() else None

    env = {k: v for k, v in os.environ.items() if k.upper() not in USAGE_BLIND} if without_key else None
    with tempfile.TemporaryDirectory(prefix="plan-claude-", ignore_cleanup_errors=True) as where:
        got = _run([*worker, "--usage"], feed, where, env)
    return claude_view(got["answer"], now or time.time()) if got else None


def read_codex(codex: list[str], now: float | None = None) -> dict | None:
    """Codex's plan usage through its app server, or None when it did not answer."""
    def feed(proc):
        def send(msg):
            proc.stdin.write((json.dumps(msg) + "\n").encode())
            proc.stdin.flush()

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"clientInfo": {"name": "minion_panel", "title": "Minion panel", "version": "1"}}})
        for raw in proc.stdout:
            msg = json.loads(raw) if raw.strip() else {}
            if msg.get("id") == 1:
                send({"jsonrpc": "2.0", "method": "initialized"})
                send({"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read"})
            elif msg.get("id") == 2:
                return {"result": msg.get("result")} if isinstance(msg.get("result"), dict) else None
        return None

    with tempfile.TemporaryDirectory(prefix="plan-codex-", ignore_cleanup_errors=True) as where:
        got = _run([*codex, "app-server"], feed, where)
    return codex_view(got["result"], now or time.time()) if got else None
