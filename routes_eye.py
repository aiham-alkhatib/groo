"""Groo eye routes: pictures and conversation only, no desktop action endpoints."""
import eye, eye_contract, i18n, presses, winapp, winrect, winsnap
from hub import hub
from server import Ask, Route
PRESS_WATCH = presses.Watch()
def _api_eye(self, ask: Ask) -> None:
    """The user's words and one picture from the eye (eye.py). The picture is checked here and
    handed on in memory; nothing about it is written, and a refusal says why in plain words."""
    text = (ask.body.get("text") or "").strip()
    if not text:
        return self._json({"error": "empty"}, 400)
    talk = ask.body.get("talk")
    try:
        # The first question carries the picture; later ones none, until the minion asks.
        sent = ask.body.get("picture")
        picture = eye.from_base64(sent) if sent is not None else None
        # A picture comes with what the shell took (eye_contract): refused here, not in the turn.
        seen = (eye_contract.observe(picture, ask.body.get("observed"), minion=ask.seat, task="", seq=1)
                if picture is not None else None)
        task, talk = hub.look(ask.seat, text, picture, request_id=ask.body.get("request_id"),
                              talk=talk if isinstance(talk, str) else None, observation=seen,
                              level=str(ask.body.get("level") or ""), live=ask.body.get("live") is True,
                              switched=ask.body.get("switched") is True)
    except eye.Refused as exc:
        return self._json({"error": i18n.t(str(exc))}, 400)
    except ValueError as exc:
        return self._json({"error": str(exc)}, 400)
    if task is None:
        return self._json({"error": "unknown minion"}, 404)
    # The picture's id (eye_contract), so the shell draws this answer's marks over it -- the part
    # of the screen the user cut with the snip key.
    return self._json({"ok": True, "task": task, "talk": talk,
                       "observation": seen["id"] if seen else None}, 202)


def _api_eye_picture(self, ask: Ask) -> None:
    """The one picture the minion asked for (LOOK), into the turn that waits for it."""
    try:
        picture = eye.from_base64(ask.body.get("picture"))
        # Which program the window is: its own name and version -- never the title.
        app = winapp.label(ask.body.get("window"))
        seen = hub.eye_picture(ask.seat, str(ask.body.get("task") or ""), picture, ask.body.get("observed"),
                               app=app, window=ask.body.get("window"))
    except eye.Refused as exc:
        return self._json({"error": i18n.t(str(exc))}, 400)
    if not seen:
        return self._json({"error": "not waiting"}, 409)
    return self._json({"ok": True, "observation": seen}, 202)


def _api_eye_remind(self, ask: Ask) -> None:
    """The user has not chosen what to show for a look the minion asked for: the minion says so (hub.eye_remind)."""
    try:
        said = hub.eye_remind(ask.seat, str(ask.body.get("talk") or ""))
    except ValueError as exc:
        return self._json({"ok": False, "error": str(exc)}, 409)
    return self._json({"ok": True, "said": said})


def _api_eye_listen(self, ask: Ask) -> None:
    """The eye's microphone: `on` opens it; `send` closes it and hands
    back what was said, as text -- the shell sends that like typed words; `drop` closes it and
    keeps nothing. In the live conversation (`live`, with its `talk`), is not sent: the
    last answer is said again (hub.eye_again), and `again` is the task to wait on."""
    act = str(ask.body.get("act") or "")
    try:
        if act == "on":
            hub.eye_listen(ask.seat)
            return self._json({"ok": True})
        if act in ("send", "drop"):
            text = hub.eye_listened(ask.seat, keep=act == "send")
            talk = str(ask.body.get("talk") or "")
            again = hub.eye_again(ask.seat, talk, text) if text and talk and ask.body.get("live") is True else None
            if again:
                return self._json({"ok": True, "text": "", "again": again})
            return self._json({"ok": True, "text": text})
    except ValueError as exc:
        return self._json({"ok": False, "error": str(exc)}, 409)
    return self._json({"ok": False, "error": i18n.t("server.error.unknown-request")}, 409)


def _api_eye_talks(self, ask: Ask) -> None:
    """The eye's conversations with one minion, or one of them by id,
    or the open one (`open=1`, the bubble). Words only -- never a session or a picture."""
    wanted = (ask.query.get("id") or [""])[0]
    owner = ask.who
    if wanted:
        convo = hub.eye_talks.get(owner, wanted)
        if not convo:
            return self._json({"error": "not found"}, 404)
        return self._json({"talk": hub.eye_talks.view(convo)})
    if (ask.query.get("open") or [""])[0]:
        return self._json({"talk": hub.eye_open(ask.seat)})
    return self._json({"talks": hub.eye_talks.listing(owner)})


def _api_eye_voice(self, ask: Ask) -> None:
    """The eye's own voice switch: it speaks in a voice conversation by
    itself, and this turns that off or on. Without `on`, says where it stands."""
    if "on" in ask.body:
        hub.set_eye_voice(ask.body.get("on") is True)
    return self._json({"ok": True, "on": hub.eye_voice_on})

def _api_eye_talk(self, ask: Ask) -> None:
    act = str(ask.body.get("act") or "")
    if act == "cancel": return self._json({"ok": hub.eye_cancel(ask.seat, ask.body.get("task"))})
    if act == "where": return self._json({"ok": True, "rect": winrect.rect(ask.body.get("window"))})
    if act == "snap":
        return self._json({"ok": True, "marks": winsnap.snap(ask.body.get("window"), ask.body.get("marks"), ask.body.get("area"))})
    if act == "marks": return self._json({"ok": hub.note_marks(ask.body.get("line"))})
    if act == "watch-press": return self._json({"ok": PRESS_WATCH.start(lambda: hub.publish("eye-pressed", minion=ask.seat))})
    if act == "unwatch-press":
        PRESS_WATCH.stop()
        return self._json({"ok": True})
    if act == "warm": return self._json({"ok": hub.eye_warm(ask.seat, str(ask.body.get("level") or ""))})
    if act == "new": return self._json({"ok": True, "talk": hub.eye_new(ask.seat)})
    if act == "close":
        hub.eye_close(ask.seat, str(ask.body.get("id") or "") or None)
        return self._json({"ok": True})
    return self._json({"ok": False, "error": i18n.t("server.error.unknown-request")}, 409)

ROUTES = {
 "GET": {"/api/eye-talks": Route(_api_eye_talks, minion=True)},
 "POST": {"/api/eye": Route(_api_eye, minion=True),
          "/api/eye-picture": Route(_api_eye_picture, minion=True),
          "/api/eye-remind": Route(_api_eye_remind, minion=True),
          "/api/eye-listen": Route(_api_eye_listen, minion=True),
          "/api/eye-voice": Route(_api_eye_voice),
          "/api/eye-talk": Route(_api_eye_talk, minion=True)}
}
