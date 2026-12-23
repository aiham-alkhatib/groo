r"""A newer engine, offered to the user -- and installed only when the user presses for it.

WHY. The model list is only as new as the engine installed (model_list.py), so
new models need a new engine now and then. This program never updates anything on its own: it finds
that a newer version exists, says so, and the press on that notice is the permission to install that
version -- the exact one shown, from the official registry, and nothing else.

THE TWO ENGINES, as they are installed on this machine (measured):

  CLAUDE the Agent SDK package `claude-agent-sdk` in the program's own Python (it bundles the engine).
          Newest from PyPI's JSON API; installed with this interpreter's pip, pinned `==version`.
  CODEX the npm package `@openai/codex`, installed globally. Newest from the npm registry;
          installed with `npm install -g @openai/codex@version`.

Asking a registry sends nothing of the user's: a package name, over HTTPS, to the registry itself.

SAID PLAINLY
  - A newer engine can change what the panel depends on (Codex's feature names, the SDK's control
    requests). The guards that measure those (brokered_codex.unknown_features, the SDK command check)
    run on the next turn and refuse rather than run open -- an update can stop a minion, not unlock one.
  - Installing while a turn is running could pull files from under it, so an update waits for quiet.
  - ON ITS OWN, once agreed. One yes -- the
    `updates.auto` setting, asked on the first update notice and kept in the settings -- is the
    permission for every later version. Such a version installs by itself only AUTO_AFTER after this
    program first saw it (a poisoned release is usually found and pulled in that time), when no
    minion is working; the notice's own button still installs it at once (so the wait is a day, and only for what happens without a press).
  - AND BACK, if it does not run: after any install the engine is asked whether it still works
    (`healthy`); if not, the version that was there is installed again and the notice says so.
  - A user's copy may not be installed with pip or npm at all. There the install says it cannot,
    and why -- it never guesses another way in.
"""
from __future__ import annotations

import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import i18n
import proctree

#: What each engine is, where its newest version is read, and how it is installed.
ENGINES = {
    "claude": {"package": "claude-agent-sdk", "registry": "https://pypi.org/pypi/claude-agent-sdk/json"},
    "codex": {"package": "@openai/codex", "registry": "https://registry.npmjs.org/@openai%2Fcodex/latest"},
}
#: A version as the registries write it, and nothing that could be read as another argument.
VERSION = re.compile(r"\d+(?:\.\d+){1,3}(?:[-.]?[a-z]+\.?\d*)?")
TIMEOUT = 20
INSTALL_TIMEOUT = 600
#: How long a version waits, from the moment this program first saw it, before it installs by itself.
AUTO_AFTER = 24 * 3600


def _key(version: str) -> tuple:
    try:
        from packaging.version import Version
        return (0, Version(version))
    except Exception:                               # noqa: BLE001 -- a shape packaging refuses
        return (1, tuple(int(p) for p in re.findall(r"\d+", version)))


def newer(installed: str, latest: str) -> bool:
    if not installed or not latest or not VERSION.fullmatch(latest):
        return False
    try:
        return _key(latest) > _key(installed)
    except TypeError:
        return False


def installed(engine: str) -> str:
    """The version on this machine, or '' when it cannot be told."""
    try:
        if engine == "claude":
            return importlib.metadata.version(ENGINES["claude"]["package"])
        if engine == "codex":
            from drivers import codex
            out = subprocess.run([*codex.find(), "--version"], capture_output=True, text=True,
                                 timeout=TIMEOUT, **proctree.hidden())
            found = VERSION.search(out.stdout or "")
            return found.group(0) if found else ""
    except Exception:                               # noqa: BLE001 -- not installed is not an error
        return ""
    return ""


def latest(engine: str) -> str:
    """The newest version the official registry lists, or '' when it did not answer."""
    url = ENGINES[engine]["registry"]
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}),
                                    timeout=TIMEOUT) as answer:
            data = json.load(answer)
    except Exception:                               # noqa: BLE001 -- offline is not an error
        return ""
    version = (data.get("info") or {}).get("version") if engine == "claude" else data.get("version")
    if engine == "claude" and not has_wheel_here(data.get("urls") or []):
        return ""                                   # not for this machine: see WHEEL_HERE
    return version if isinstance(version, str) and VERSION.fullmatch(version) else ""


#: The SDK's wheel for this machine carries the engine itself (claude.exe on Windows). A release without
#: one is built from source by pip, comes without the engine, and the SDK then refuses to start at all.
#: Seen: 0.2.160 has wheels for macOS and Linux only; pressing Update stopped every Claude
#: minion on Windows until 0.2.159 was put back. So such a release is not offered, and pip is never
#: allowed to build (`--only-binary`).
WHEEL_HERE = {"win32": "win_amd64", "linux": "manylinux", "darwin": "macosx"}


def has_wheel_here(files: list) -> bool:
    mark = WHEEL_HERE.get(sys.platform)
    if not mark:
        return True                                 # a machine the table does not know: pip decides
    return any(isinstance(f, dict) and str(f.get("filename", "")).endswith(".whl") and mark in f["filename"]
               for f in files)


def offer(engine: str) -> dict | None:
    """{engine, installed, latest, source} when a newer version exists, else None."""
    have = installed(engine)
    if not have:
        return None
    new = latest(engine)
    if not newer(have, new):
        return None
    return {"engine": engine, "installed": have, "latest": new, "source": ENGINES[engine]["registry"].split("/")[2]}


def command(engine: str, version: str) -> list[str] | None:
    """How `version` of `engine` is installed here, pinned; None when this machine has no way to."""
    if not VERSION.fullmatch(version or ""):
        return None
    if engine == "claude":
        python = sys.executable
        if python.lower().endswith("pythonw.exe"):
            python = python[: -len("pythonw.exe")] + "python.exe"
        return [python, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary", ":all:",
                *(["--progress-bar", "raw"] if pip_says_bytes() else []),
                f"{ENGINES['claude']['package']}=={version}"]
    if engine == "codex":
        npm = shutil.which("npm")
        if not npm:
            return None
        head = ["cmd", "/c", npm] if npm.lower().endswith((".cmd", ".bat")) else [npm]
        return [*head, "install", "-g", f"{ENGINES['codex']['package']}@{version}"]
    return None


#: pip's `--progress-bar raw` line (pip 24.1 and later): bytes so far of the file being downloaded.
#: npm has nothing like it, so Codex's bytes are counted here instead (see npm_watch).
PROGRESS = re.compile(r"Progress (\d+) of (\d+)")

#: Codex's own program is a second package beside it (`npm:@openai/codex@<v>-win32-x64`: 163 MB packed,
#: 450 MB unpacked -- measured), and npm says nothing while it comes down.
#: So its bytes are counted here: the whole from the registry (a
#: one-byte range answer carries it; a HEAD does not), and how far by the gzip file growing in npm's own
#: cache (cacache writes a download to `_cacache/tmp` before it files it).
NPM_ARCH = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}
GZIP = b"\x1f\x8b"
WATCH_EVERY = 0.5
WHOLE_WHEN_GONE = 0.9


def codex_size(version: str) -> int:
    """The packed size of this machine's Codex program for `version`, or 0 when it cannot be told."""
    import platform
    arch = NPM_ARCH.get(platform.machine().lower(), "")
    if not arch or not VERSION.fullmatch(version or ""):
        return 0
    name = f"{version}-{sys.platform}-{arch}"
    try:
        with urllib.request.urlopen(f"https://registry.npmjs.org/@openai%2Fcodex/{name}", timeout=TIMEOUT) as answer:
            tarball = (json.load(answer).get("dist") or {}).get("tarball") or ""
        if not tarball.startswith("https://registry.npmjs.org/"):
            return 0
        ask = urllib.request.Request(tarball, headers={"Range": "bytes=0-0"})
        with urllib.request.urlopen(ask, timeout=TIMEOUT) as answer:
            whole = (answer.headers.get("Content-Range") or "").rpartition("/")[2]
        return int(whole) if whole.isdigit() else 0
    except Exception:                               # noqa: BLE001 -- no size: the bar moves without a share
        return 0


def npm_tmp(head: list[str]) -> Path | None:
    """Where npm writes a download while it comes down (`<cache>/_cacache/tmp`), or None."""
    try:
        out = subprocess.run([*head, "config", "get", "cache"], capture_output=True, text=True,
                             timeout=TIMEOUT, **proctree.hidden())
        cache = (out.stdout or "").strip().splitlines()[-1:]
        return Path(cache[0]) / "_cacache" / "tmp" if cache and cache[0] else None
    except Exception:                               # noqa: BLE001
        return None


def coming_down(tmp: Path) -> int:
    """The biggest gzip file in npm's tmp folder: the package as far as it has come. Metadata (JSON) is
    there too, and is not the download."""
    best = 0
    try:
        for found in tmp.rglob("*"):
            try:
                if not found.is_file():
                    continue
                size = found.stat().st_size
                if size <= best:
                    continue
                with found.open("rb") as handle:
                    if handle.read(2) == GZIP:
                        best = size
            except OSError:
                continue                            # filed away by npm between the listing and the look
    except OSError:
        pass
    return best


def npm_watch(stop: threading.Event, on_step, size, where, every: float = WATCH_EVERY) -> None:
    """Say how far the download is until `stop`: `size()` the whole, `where()` the tmp folder (both asked
    here, off the install's way). Never backwards -- the file leaves tmp the moment it is whole."""
    total, tmp = size(), where()
    if not total or tmp is None:
        return
    done = 0
    while not stop.wait(every):
        seen = min(coming_down(tmp), total)
        # Gone from tmp near the end = whole: npm files it the moment the last bytes land, so the last look
        # mostly misses them (measured last seen 161.8 of 162.6 MB, then nothing). Near the end
        # only, since a small package before it leaves tmp too.
        filed = seen < done and done >= total * WHOLE_WHEN_GONE
        done = max(done, seen)
        if stop.is_set():
            return                                  # the install already said its next step
        if done >= total or filed:
            # npm prints nothing until the very end, and unpacking 450 MB takes a while: the bar would sit
            # on 100 % saying "downloading". Whole is the moment the install begins.
            on_step("install", 0, 0)
            return
        if done:
            on_step("download", done, total)


def pip_says_bytes() -> bool:
    """Whether this interpreter's pip has the raw progress lines; an older one would refuse the flag."""
    try:
        return _key(importlib.metadata.version("pip")) >= _key("24.1")
    except Exception:                               # noqa: BLE001 -- no pip here: the install says so
        return False


def _nothing(stage: str, done: int = 0, total: int = 0) -> None:
    pass


def install(engine: str, version: str, on_step=_nothing) -> dict:
    """Install exactly `version`, then read back what is installed. Only ever called on their press.
    `on_step(stage, done, total)` hears the way there: "download" (with bytes when pip counts them),
    then "install"."""
    cmd = command(engine, version)
    if cmd is None:
        return {"ok": False, "error": i18n.t("server.updates.error.no-way")}
    on_step("download", 0, 0)
    try:
        process = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding="utf-8", errors="replace", **proctree.hidden())
    except OSError as why:
        return {"ok": False, "error": i18n.t("server.updates.error.stopped", kind=type(why).__name__)}
    expired = threading.Event()

    def stop() -> None:
        expired.set()
        proctree.end(process)
    timer = threading.Timer(INSTALL_TIMEOUT, stop)
    timer.daemon = True
    timer.start()
    watching = threading.Event()
    if engine == "codex":
        head = cmd[: cmd.index("install")]
        threading.Thread(target=npm_watch, args=(watching, on_step, lambda: codex_size(version), lambda: npm_tmp(head)),
                         name="npm-bytes", daemon=True).start()
    last = ""
    try:
        for line in process.stdout:
            line = line.strip()
            got = PROGRESS.fullmatch(line)
            if got:
                on_step("download", int(got[1]), int(got[2]))
            elif line.startswith(("Installing collected packages", "added ", "changed ")):
                watching.set()
                on_step("install", 0, 0)
                last = line
            elif line:
                last = line
        process.wait()
    finally:
        watching.set()
        timer.cancel()
    if expired.is_set():
        return {"ok": False, "error": i18n.t("server.updates.error.stopped", kind="TimeoutExpired")}
    now = installed(engine)
    if process.returncode != 0 or now != version:
        return {"ok": False, "error": i18n.t("server.updates.error.failed", version=now or '?'), "detail": last[:200]}
    return {"ok": True, "engine": engine, "version": now}


def bundled_engine(folder: Path) -> Path | None:
    """The engine file the SDK ships in `folder` (its `_bundled`), or None. A file with something in
    it: a folder named claude.exe must not pass as an engine."""
    try:
        for p in folder.iterdir():
            if p.name.startswith("claude") and p.suffix in ("", ".exe") and p.is_file() and p.stat().st_size:
                return p
    except OSError:
        pass
    return None


def starts(engine_file: Path) -> bool:
    """Whether the engine starts at all: `--version`, no model, no account, a tenth of a second."""
    try:
        done = subprocess.run([str(engine_file), "--version"], capture_output=True, text=True,
                              timeout=60, **proctree.hidden())
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0 and bool((done.stdout or "").strip())


def healthy(engine: str, version: str) -> bool:
    """Whether the engine just installed still runs the way the panel needs: it is `version`, the
    engine inside the SDK starts (Claude), and the CLI answers with every feature the lock turns off
    (Codex -- a renamed feature would be switched off on nothing, brokered_codex.unknown_features)."""
    if installed(engine) != version:
        return False
    try:
        if engine == "claude":
            python = sys.executable
            if python.lower().endswith("pythonw.exe"):
                python = python[: -len("pythonw.exe")] + "python.exe"
            # Importing is not enough: 0.2.160 imported fine and could not start. The engine
            # the SDK runs must be in the package, where the SDK looks for it first -- and must start.
            probe = ("import pathlib, claude_agent_sdk as s; "
                     "print(pathlib.Path(s.__file__).parent / '_bundled')")
            done = subprocess.run([python, "-c", probe], capture_output=True, text=True, timeout=60,
                                  **proctree.hidden())
            found = bundled_engine(Path(done.stdout.strip())) if done.returncode == 0 else None
            return found is not None and starts(found)
        if engine == "codex":
            import brokered_codex
            known = brokered_codex.installed_features()
            return bool(known) and not brokered_codex.unknown_features(known)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return False


def install_or_back(engine: str, version: str, before: str, on_step=_nothing) -> dict:
    """install(), then healthy(); an engine that does not run is put back to `before`. The answer
    says `back` (the version it went back to) and `stayed` (whether going back worked) -- the page
    words it, nothing here does.

    A failed install is not a clean one: pip or npm may have changed files before they
    stopped. So it goes back too, unless `before` is still there and still runs. And going back
    counts only when what came back runs -- a put-back engine that does not start is `stayed: False`,
    which the page says as broken, never as done. `on_step` hears install()'s steps, then "check",
    and "back" (with its own bytes) while the old version goes back on."""
    out = install(engine, version, on_step)
    if out.get("ok"):
        on_step("check", 0, 0)
    if out.get("ok") and healthy(engine, version):
        return out
    failed = {"ok": False, "engine": engine, "version": version,
              **{k: v for k, v in out.items() if k in ("error", "detail")}}
    if not before or not VERSION.fullmatch(before):
        return failed if not out.get("ok") else {**failed, "back": "", "stayed": False}
    if not out.get("ok") and healthy(engine, before):
        return failed                        # stopped before it touched anything that runs
    again = install(engine, before, lambda stage, done=0, total=0: on_step("back", done, total))
    return {**failed, "back": before, "stayed": bool(again.get("ok")) and healthy(engine, before)}
