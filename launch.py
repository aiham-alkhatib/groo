r"""A panel's life, from the lock to the last window.

Kept apart from run.py, so the entry only chooses the instance and hands it in.

IMPORT THIS ONLY AFTER instance.use(). It imports the hub and the server, and they build their paths
from the chosen instance the moment they load. An entry chooses first, then imports this.

What an entry hands in, and nothing else decides it here:
    inst its lock, ports, address file and state (instance.py)
    entry its own file, so a restart starts the same program again
    routes the program's own routes (the stores' and making a minion's)
"""
from __future__ import annotations

import audio_lib
import queue
import socket
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable

import app_window
import i18n
import instance
import proctree
from app_tray import Tray
from hub import hub
from server import ACCOUNTS, Panel
from timing import boot
from tts import engine as tts_engine


def claim_lock(inst: instance.Instance) -> socket.socket | None:
    """Hold a loopback port for the life of the process. Windows frees it
    however the process dies, so a crash cannot leave a stale lock the way a
    lock file would."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # No SO_REUSEADDR on purpose: on Windows it would let a second process bind
    # the same port, which is the thing being guarded against.
    try:
        sock.bind(("127.0.0.1", inst.lock_port))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        return None


def main(inst: instance.Instance, entry: Path, *, routes: dict[str, dict[str, Any]] | None = None) -> int:
    if inst is not instance.current():
        # The modules already loaded hold the chosen instance's paths; serving another one's ports
        # on them would be two instances on one state.
        raise RuntimeError(f"{inst.edition} was not chosen for this process ({instance.current().edition} was)")
    address_file = instance.address_file(inst)
    lock = claim_lock(inst)
    if lock is None:
        # Already running: show the window that exists rather than a second one.
        if address_file.exists():
            url = address_file.read_text(encoding="utf-8").strip()
            if url.startswith("http"):
                print(i18n.t("server.launch.already", url=url))
                if "--no-open" not in sys.argv:
                    app_window.open_panel(url, inst)   # an open window only comes forward
                return 0
        print(i18n.t("server.launch.lost"))
        return 1

    hub.tasks.recover()
    hub.go_live()               # Antigravity's deny rules and the family watch, before any session can start
    # Both were done on import -- so every test that imported the hub or the server
    # ran the engines' account programs and asked Google for a token. Here they run for a
    # panel that holds its lock, and not for a second start that only finds the first.
    ACCOUNTS.warm()             # the first look at the Accounts section finds the answer waiting
    tts_engine.warm_credentials()   # the voice's token, minted while the window is still opening
    hub.watch_plan()            # each subscription's usage, read from the engines (plan_usage)
    hub.watch_models()          # each engine's models, from the engine itself (model_list)
    hub.watch_updates()         # a newer engine, offered -- installed only on their press
    hub.gate.recover()          # a connector call in flight at the last exit is "unknown", never re-run
    panel = Panel(port=inst.panel_port, routes=routes)
    url = panel.start()
    audio_lib.warm()            # the sound library, now that the panel serves
    address_file.parent.mkdir(parents=True, exist_ok=True)
    address_file.write_text(url + chr(10), encoding="utf-8")
    boot.mark("serving")

    print(f"Groo · {url}")

    # The windows this panel opened close with it: a window left over after
    # would sit on "Waiting for the panel" for a panel that is gone.
    windows = []

    def show(address: str) -> None:
        window = app_window.open_panel(address, inst)
        if window is not None:
            windows.append(window)

    if "--no-open" not in sys.argv:
        show(url)
        boot.mark("opened")

    stopping = threading.Event()
    restarting = threading.Event()

    def restart() -> None:
        restarting.set()
        stopping.set()


    tray = Tray(url=url, on_quit=stopping.set, on_open=show, on_restart=restart)

    # The tray colour follows the panel: the corner of the screen and the
    # middle of it should never say different things.
    def mirror() -> None:
        events = hub.subscribe()
        while not stopping.is_set():
            try:
                event = events.get(timeout=0.5)
            except queue.Empty:
                continue
            if event.get("type") == "state":
                minion = hub.seat(event.get("minion") or "")      # a second session names its minion too
                tray.set_state(event.get("state", "idle"), minion.name if minion else "")

    threading.Thread(target=mirror, name="tray-mirror", daemon=True).start()
    threading.Thread(target=_wait_and_stop, args=(stopping, tray),
                     name="quit-watch", daemon=True).start()

    try:
        tray.run()          # blocks on the main thread until Quit is chosen
    except KeyboardInterrupt:
        pass
    finally:
        stopping.set()
        each(hub.stop_turn,     # do not leave a minion talking to an empty room
             panel.stop,
             lambda: address_file.unlink(missing_ok=True),   # a dead address helps nobody
             # a hand-over launch has already exited; end() skips it
             *(lambda window=window: proctree.end(window) for window in windows),
             lock.close)
        # After everything above let go -- the lock port, the panel's port, the windows -- or the
        # new one would find this one still holding them and only bring its window forward.
        if restarting.is_set():
            relaunch(entry)
    print(chr(10) + i18n.t("server.launch.bye"))
    return 0


def each(*steps: Callable[[], object]) -> None:
    """Run every step of the way out, whatever an earlier one raised. An address file
    held open by another program raises at its unlink, and without this the windows after it are never
    closed: the eye keeps the old window alive, and the next start only brings the eye forward. A failure goes
    to stderr (the error log, run.py), never swallowed."""
    import traceback
    for step in steps:
        try:
            step()
        except Exception:  # noqa: BLE001 -- the next step still runs; the trace is kept
            traceback.print_exc()


def relaunch_command(entry: Path) -> list[str]:
    """The same program, the same entry, the same switches: what was started is started again."""
    return [sys.executable, str(entry), *sys.argv[1:]]


def relaunch(entry: Path) -> None:
    """Start the panel again, as a process of its own that outlives this one. No console for it:
    launched with pythonw there is none anyway, and with python.exe a hidden one."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(relaunch_command(entry), cwd=str(entry.parent), creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _wait_and_stop(stopping: threading.Event, tray: Tray) -> None:
    """Quit from the menu sets the flag; the tray loop has to be told to end."""
    stopping.wait()
    tray.stop()
