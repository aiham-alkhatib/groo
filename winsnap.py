r"""The eye's marks on the thing itself, not near it.

The minion marks a place from the picture by eye: 0..1 of it, roughly. Windows knows where every button really is (UI Automation). So
before a mark is drawn, the place it points at is asked about, and when what is there is a control of
the same window, of a sensible size, the mark is drawn on that control's own bounds.

 * **Only the window the minion looked at:** a point covered by another window -- the bubble, a
   dialogue, anything -- is not asked further; that mark is drawn as the minion gave it. Measured
   answers for the topmost window, whatever is beneath.
 * **Never a thing that is everything:** a pane, a page, a list that fills the window is no place to
   point at. A mark that finds nothing better stays as it was -- never moved "somewhere near".
 * **Numbers only:** a control's kind and its four numbers. No name, no text, no value is read.
 * **Bounded:** a few points per mark, a few levels up, and one time budget for the whole answer. A
   program that does not answer leaves the marks as they were.
 * Windows only; everywhere else the marks come back as they went.

Measured: Electron programs answer with their real controls (a button
28x27, a toolbar 865x28, a list item 833x46).
"""
from __future__ import annotations

import math
import sys
import threading

#: UI Automation control types (UIA_ControlTypeIds) one points at: button, check box, combo box, edit,
#: link, list item, menu item, radio button, tab item, tree item, data item, split button, header item.
CONTROLS = frozenset({50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50019, 50024, 50029, 50031, 50035})
#:... and the ones that hold others: window, pane, document, group, custom, toolbar, list, menu, menu
#: bar, tab, tree, table, data grid. Taken for a box only when the box is that very thing.
CONTAINERS = frozenset({50032, 50033, 50030, 50026, 50025, 50021, 50008, 50009, 50010, 50018, 50023, 50036, 50028})

LEAST_PX = 6          # smaller than this is not a thing to point at
MOST_SHARE = 0.2      # of the window's area: more is the window's body, not a control in it
POINT_MOST = (320, 120)  # a point goes to the middle of no bigger a thing (its long side, its short side)
NEAR_PX = 16         # a box's centre may be this far outside the minion's box (its box was rough)
SAME_IOU = 0.5        # a container is taken for a box only when they overlap this much
UP = 3                # levels above what is under the point
BUDGET = 1.5          # seconds for one answer's marks, all of them
MOST_MARKS = 12


def _area(r: dict) -> float:
    return max(0.0, r["w"]) * max(0.0, r["h"])


def _iou(a: dict, b: dict) -> float:
    x1, y1 = max(a["x"], b["x"]), max(a["y"], b["y"])
    x2, y2 = min(a["x"] + a["w"], b["x"] + b["w"]), min(a["y"] + a["h"], b["y"] + b["h"])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = _area(a) + _area(b) - inter
    return inter / union if union > 0 else 0.0


def _sensible(c: dict, window: dict) -> bool:
    return (c["w"] >= LEAST_PX and c["h"] >= LEAST_PX
            and _area(c) <= MOST_SHARE * max(1.0, _area(window)))


def probes(mark: dict) -> list[tuple[int, int]]:
    """Where to ask for one mark: a point, then around it; a box's centre, then its quarters."""
    if mark["type"] == "box":
        x, y, w, h = mark["x"], mark["y"], mark["w"], mark["h"]
        return [(round(x + w * fx), round(y + h * fy)) for fx, fy in
                ((0.5, 0.5), (0.3, 0.5), (0.7, 0.5), (0.5, 0.3), (0.5, 0.7))]
    x, y = mark["x"], mark["y"]
    return [(round(x + dx), round(y + dy)) for dx, dy in
            ((0, 0), (-8, 0), (8, 0), (0, -8), (0, 8))]


def choose(mark: dict, found: list[dict], window: dict) -> dict | None:
    """The mark on a real control, or None to leave it as it was.

    `found`: what was under the mark's probes, each {x, y, w, h, kind} in the same pixels as the mark,
    the thing under the point first and then its parents. A point goes to the centre of the first
    control under it (else the first thing of a sensible size that is not a container); a box to the
    sensible thing that overlaps it most, whose centre is in the box or just by it."""
    things = [c for c in found if _sensible(c, window)]
    if mark["type"] != "box":
        # A point moves only onto something button-sized: the middle of a long row or a tall panel is
        # further from what it meant than where it was (measured a list's middle, 294 px off).
        things = [c for c in things if max(c["w"], c["h"]) <= POINT_MOST[0] and min(c["w"], c["h"]) <= POINT_MOST[1]]
        best = next((c for c in things if c["kind"] in CONTROLS), None) \
            or next((c for c in things if c["kind"] not in CONTAINERS), None)
        if best is None:
            return None
        return {"type": "point", "x": best["x"] + best["w"] / 2, "y": best["y"] + best["h"] / 2}
    box = mark
    near = max(NEAR_PX, 0.25 * min(box["w"], box["h"]))
    scored = []
    for c in things:
        cx, cy = c["x"] + c["w"] / 2, c["y"] + c["h"] / 2
        if not (box["x"] - near <= cx <= box["x"] + box["w"] + near
                and box["y"] - near <= cy <= box["y"] + box["h"] + near):
            continue
        if _area(c) > 3 * _area(box) or _area(c) * 12 < _area(box):
            continue
        overlap = _iou(c, box)
        if c["kind"] in CONTAINERS and overlap < SAME_IOU:
            continue
        scored.append((overlap, c["kind"] in CONTROLS, c))
    if not scored:
        return None
    _, _, best = max(scored, key=lambda s: (round(s[0], 2), s[1]))
    return {"type": "box", "x": best["x"], "y": best["y"], "w": best["w"], "h": best["h"]}


def snap(handle: object, marks: object, window: object = None, not_pid: object = None) -> list:
    """The marks (physical screen pixels: {type, x, y[, w, h]}), each on its real control where one is
    found -- else as it came. `handle`: the window the picture was of; or None with `not_pid`, the
    shell's own process, for a picture of a screen or a part of it. `window`: that picture's place
    ({x, y, w, h}), for what counts as the whole of it."""
    clean = _clean(marks)
    if clean is None:
        return marks if isinstance(marks, list) else []
    area = _rect(window) or {"x": 0, "y": 0, "w": 1, "h": 1}
    owner = _number(handle)
    other = _number(not_pid)
    if sys.platform != "win32" or not clean or (owner is None and other is None):
        return clean
    out: list = [None] * len(clean)

    def work() -> None:
        try:
            _snap_all(clean, area, owner, other, out)
        except Exception:                           # noqa: BLE001 -- a mark not snapped is drawn as it came
            import traceback
            traceback.print_exc()

    # One asking at a time: the budget does not end a thread stuck in a program that
    # does not answer, and a new one for every picture piled them up. While one is still stuck, the
    # marks are drawn as they came.
    global _asking
    with _asking_lock:
        stuck = _asking is not None and _asking.is_alive()
        if not stuck:
            worker = _asking = threading.Thread(target=work, name="eye-snap", daemon=True)
            worker.start()
    if stuck:
        # Said, not silent: until that program answers, no mark goes onto its button.
        try:
            import problem_report
            problem_report.record("eye-snap", "a program did not answer about its buttons; marks are "
                                              "drawn where the minion put them until it does")
        except Exception:                           # noqa: BLE001 -- the marks are drawn either way
            import traceback
            traceback.print_exc()
        return clean
    worker.join(BUDGET)
    return [o if o is not None else m for o, m in zip(list(out), clean)]


_asking: threading.Thread | None = None
_asking_lock = threading.Lock()


def _number(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2 ** 48 else None


def _rect(r: object) -> dict | None:
    if not isinstance(r, dict):
        return None
    try:
        out = {k: float(r[k]) for k in ("x", "y", "w", "h")}
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in out.values()):    # NaN and Infinity are not a place
        return None
    return out if out["w"] > 0 and out["h"] > 0 else None


def _clean(marks: object) -> list | None:
    if not isinstance(marks, list) or len(marks) > MOST_MARKS:
        return None
    out = []
    for m in marks:
        if not isinstance(m, dict) or m.get("type") not in ("point", "box"):
            return None
        try:
            one = {"type": m["type"], "x": float(m["x"]), "y": float(m["y"])}
            if m["type"] == "box":
                one.update(w=float(m["w"]), h=float(m["h"]))
                if one["w"] <= 0 or one["h"] <= 0:
                    return None
        except (KeyError, TypeError, ValueError):
            return None
        if not all(math.isfinite(v) for k, v in one.items() if k != "type"):
            return None
        out.append(one)
    return out


def _snap_all(marks: list, area: dict, owner: int | None, other: int | None, out: list) -> None:
    """On a thread of its own: per-monitor aware (physical pixels, like winrect.py), COM for UIA."""
    import ctypes
    from ctypes import wintypes

    import comtypes
    import comtypes.client

    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    comtypes.CoInitializeEx(comtypes.COINIT_APARTMENTTHREADED)
    try:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia_mod
        uia = comtypes.client.CreateObject(uia_mod.CUIAutomation, interface=uia_mod.IUIAutomation)
        walker = uia.ControlViewWalker

        def ours(x: int, y: int) -> bool:
            hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
            root = user32.GetAncestor(hwnd, 2) if hwnd else None       # GA_ROOT
            if not root:
                return False
            if owner is not None:
                return int(root) == owner
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
            return pid.value != other

        def chain(x: int, y: int) -> list[dict]:
            got = []
            el = uia.ElementFromPoint(uia_mod.tagPOINT(x, y))
            for _ in range(UP + 1):
                if not el:
                    break
                r = el.CurrentBoundingRectangle
                got.append({"x": r.left, "y": r.top, "w": r.right - r.left, "h": r.bottom - r.top,
                            "kind": int(el.CurrentControlType)})
                try:
                    el = walker.GetParentElement(el)
                except comtypes.COMError:
                    break
            return got

        for i, mark in enumerate(marks):
            found: list[dict] = []
            for x, y in probes(mark):
                if ours(x, y):
                    got = chain(x, y)
                    # Asked again after the reading: a window that came over the point
                    # between the two is not the one the picture was of.
                    if got and ours(x, y):
                        found.extend(got)
                if mark["type"] != "box" and found and any(c["kind"] in CONTROLS for c in found):
                    break                       # a point: the first control under it is the answer
            if found:
                out[i] = choose(mark, found, area)
    finally:
        comtypes.CoUninitialize()
