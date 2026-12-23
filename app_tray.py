r"""The panel's tray icon — a way to see it is running, and a way to close it.

Until now the panel had no off switch: it sat in the background until the
machine was shut down or Task Manager was opened, which is not something a
finished program asks of anyone.

The mark is the sphere, drawn here rather than shipped as a file, and its
colour is the state — the same language the panel itself speaks, so the corner
of the screen and the middle of it never say different things.
"""

from __future__ import annotations

import threading
import webbrowser
from typing import Callable

import pystray
from PIL import Image, ImageDraw

import i18n

BACKDROP = (11, 13, 16)

# The same four states the panel shows, in the same order of meaning.
STATES = {
    "idle": ((150, 158, 170), "server.tray.idle"),
    "listening": ((110, 168, 254), "server.tray.listening"),
    "thinking": ((245, 181, 68), "server.tray.thinking"),
    "speaking": ((62, 207, 142), "server.tray.speaking"),
}


def _icon_image(colour: tuple[int, int, int], size: int = 64) -> Image.Image:
    """Groo's eyes in the state's colour, the same drawing as assets/groo/groo-mark.svg (rings r 21 and
    stroke 9, pupils r 8 looking down and right, on a 100x60 box), drawn four times larger and brought
    down so the edges stay clean at 16 pixels."""
    big = size * 4
    image = Image.new("RGBA", (big, big), BACKDROP + (255,))
    draw = ImageDraw.Draw(image)
    k = big * 0.92 / 100
    ox, oy = big * 0.04, big / 2 - 30 * k
    for cx in (28, 72):
        x, y = ox + cx * k, oy + 30 * k
        outer, inner = (21 + 4.5) * k, (21 - 4.5) * k
        draw.ellipse([x - outer, y - outer, x + outer, y + outer], fill=colour + (255,))
        draw.ellipse([x - inner, y - inner, x + inner, y + inner], fill=BACKDROP + (255,))
        px, py, r = ox + (cx + 5) * k, oy + 35 * k, 8 * k
        draw.ellipse([px - r, py - r, px + r, py + r], fill=colour + (255,))
    return image.resize((size, size), Image.LANCZOS)


class Tray:
    def __init__(self, *, url: str, on_quit: Callable[[], None],
                 on_open: Callable[[str], object] = webbrowser.open,
                 on_restart: Callable[[], None] | None = None) -> None:
        self.url = url
        self._on_open = on_open
        self._state = "idle"
        self._minion = ""
        # Restart ():
        # the panel closes and starts again from the files on disk, so a change to its code is in.
        restart = [pystray.MenuItem(i18n.t("server.tray.restart"), lambda: on_restart())] if on_restart else []
        self.icon = pystray.Icon(
            "groo",
            _icon_image(STATES["idle"][0]),
            "groo",
            menu=pystray.Menu(
                pystray.MenuItem(lambda _: self._line(), None, enabled=False),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(i18n.t("server.tray.open"), self._open, default=True),
                *restart,
                pystray.MenuItem(i18n.t("server.tray.quit"), lambda: on_quit()),
            ),
        )

    def _line(self) -> str:
        label = i18n.t(STATES.get(self._state, STATES["idle"])[1])
        return f"{self._minion} — {label}" if self._minion else label

    def _open(self) -> None:
        self._on_open(self.url)

    # ---- state -----------------------------------------------------------

    def set_state(self, state: str, minion: str = "") -> None:
        """Colour is the state. Called from the event thread, so it must not
        do anything slow — repainting a 64px icon is not slow."""
        if state not in STATES:
            state = "idle"
        self._state = state
        self._minion = minion
        try:
            self.icon.icon = _icon_image(STATES[state][0])
            self.icon.update_menu()
        except Exception:      # noqa: BLE001 — a tray that fails must not take the app
            pass

    # ---- lifecycle -------------------------------------------------------

    def run(self) -> None:
        """Blocks on the main thread: Windows wants its tray there."""
        self.icon.run()

    def run_detached(self) -> threading.Thread:
        thread = threading.Thread(target=self.run, name="tray", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:      # noqa: BLE001
            pass
