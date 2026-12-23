"""The code wall's PreToolUse hook -- layer 3 of code_wall.py.

    wall_hook.py <minion_id> [--constitution-only | --writes-constitution] (stdin: the event)

Reads the event, asks code_wall.refuses(), and prints the allow/deny decision. Fails CLOSED: if
anything at all goes wrong, the call is denied, because a hook that errors open is not a wall.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import code_wall  # noqa: E402


def main() -> int:
    minion_id = sys.argv[1] if len(sys.argv) > 1 else ""
    # What the panel said on the command line (code_wall.hook_entry). Anything else is no flag: both
    # checks, the closed answer.
    flags = set(sys.argv[2:])
    only_constitution = code_wall.ONLY_CONSTITUTION in flags
    writes = code_wall.WRITES_CONSTITUTION in flags and not only_constitution
    # Nobody is a keeper in here. A keeper's session gets this hook only with
    # --constitution-only (code_wall.settings), and this process does not know who started it, so it
    # does not ask the settings: a path that must fail stays closed without asking anyone.
    code_wall.close_keepers()
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        if not isinstance(event, dict):
            raise ValueError("not an event")
        # Only file tools are routed here (code_wall.hook_entry), so a PreToolUse it cannot read is
        # still a file call, and refused; any other kind of event is none of the wall's business.
        answer = {} if event.get("hook_event_name") not in (None, "PreToolUse") \
            else code_wall.judge_event(event, minion_id, writes_constitution=writes,
                                       code=not only_constitution)
    except Exception:
        # A wall that cannot decide -- or cannot read what it is asked -- refuses.
        answer = code_wall.refusal()
    sys.stdout.write(json.dumps(answer, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
