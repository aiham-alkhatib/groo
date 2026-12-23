"""The CLI's hook for connector calls -> the panel's gate (action_gate.py)..

    gate_hook.py <port> <minion> <session> <key> (stdin: the hook event, as the CLI sends it)

PreToolUse: asks /gate/check and answers allow or deny. Anything that goes wrong -- the panel is not
there, the answer is not readable -- is a deny: a gate that fails open is not a gate.
PostToolUse / PostToolUseFailure: tells /gate/done how the call ended (and, when it failed, the start of
what it said: a broker's rule is not a failure that counts on the day's cap). Prints nothing.

Standard library only: it runs once per connector call, under the CLI, with no venv of its own.
"""
from __future__ import annotations

import json
import sys
import urllib.request

WAIT = 590  # seconds; the CLI gives the hook 600 and the gate answers by 540


def _post(port: str, path: str, body: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        f"http://127.0.0.1:{int(port)}{path}", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as reply:   # noqa: S310 -- loopback, fixed scheme
        return json.loads(reply.read().decode("utf-8") or "{}")


def _failed(response) -> bool:
    if isinstance(response, dict):
        return bool(response.get("isError") or response.get("is_error"))
    return False


def _said(value) -> str:
    """The start of the tool's answer (or of the failure's error), so the gate can tell a broker's
    rule from a real failure (action_gate.BLOCKED). Never more than a line's worth."""
    if isinstance(value, dict):
        value = value.get("content", value.get("error", ""))
    if isinstance(value, list):
        value = "\n".join(b.get("text", "") for b in value if isinstance(b, dict) and isinstance(b.get("text"), str))
    return str(value or "")[:300]


def main(argv: list[str]) -> int:
    event: dict = {}
    try:
        port, minion, session, key = argv[1:5]
        event = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        who = {"minion": minion, "session": session, "key": key, "tool_use_id": event.get("tool_use_id", "")}
        if event.get("hook_event_name") == "PostToolUse":
            response = event.get("tool_response")
            ok = not _failed(response)
            _post(port, "/gate/done", {**who, "ok": ok, "said": "" if ok else _said(response)}, 30)
            return 0
        if event.get("hook_event_name") == "PostToolUseFailure":
            _post(port, "/gate/done", {**who, "ok": False, "said": _said(event.get("error"))}, 30)
            return 0
        answer = _post(port, "/gate/check", {**who, "tool_name": event.get("tool_name", ""),
                                              "tool_input": event.get("tool_input"),
                                              "cwd": event.get("cwd", "")}, WAIT)
        if answer.get("decision") == "pass":
            # No objection from the file claims -- and no grant either: the engine's own permission
            # check still decides (server /gate/check). An empty answer leaves it there.
            sys.stdout.write("{}")
            return 0
        decision = "allow" if answer.get("decision") == "allow" else "deny"
        reason = str(answer.get("reason") or "")
    except Exception as why:                 # noqa: BLE001 -- every failure is a no
        if event.get("hook_event_name") in ("PostToolUse", "PostToolUseFailure"):
            return 0
        decision, reason = "deny", f"بوابة الموافقات ما جاوبت ({type(why).__name__})، فانمنع."
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": decision,
        "permissionDecisionReason": reason}}))   # ASCII escapes: the console code page cannot break it
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
