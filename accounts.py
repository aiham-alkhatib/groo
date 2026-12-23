r"""The Accounts page: is each engine logged in, and a button that starts its official login.

WHY NOW. Claude's saved login stopped refreshing on their machine ("OAuth session expired and could
not be refreshed", measured the same day), and the `setup-token` key that covered it is no
longer set. Every Claude turn that relies on the saved login -- the locked minion, the service calls,
the card tests -- fails until the user logs in again, and until now that meant a terminal.

THE RULE THIS KEEPS. The panel never sees a login. The button runs the engine's OWN login command
(`claude auth login`, `codex login`); that command opens the provider's page in their browser, the user signs
in there, and the command writes its own credentials where it always does. What this module reads
back is only what the page needs: logged in or not, how (subscription, ChatGPT), and WHO -- the
account's email. Never an organisation,
a token or a line of the command's output -- only a link, and only to the provider's own sign-in
hosts, for when the browser did not open by itself.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable

import i18n
import proctree

ENGINES = ("claude", "codex")
STATUS_TIMEOUT = 30
LOGIN_TIMEOUT = 10 * 60          # a login the user walked away from ends, and the button comes back
STATUS_FRESH = 3.0               # the page asks every two seconds while a login runs
#: How long a known answer is shown as it is. Older, it is still shown AT ONCE and asked again in
#: the background (two CLI checks, ~1.1 s
#: one after the other, measured, were run on every open of the section).
STATUS_KEEP = 10.0
#: The only links shown: each provider's own sign-in pages. A link from anywhere else in the
#: command's output is not repeated on the page.
SIGN_IN_HOSTS = ("claude.ai", "console.anthropic.com", "platform.claude.com", "auth.openai.com",
                 "chatgpt.com", "localhost", "127.0.0.1")
LINK = re.compile(r"https?://[^\s\"'<>]+")


def _cli(engine: str) -> list[str]:
    if engine == "claude":
        from drivers import claude_code
        return claude_code.cli()
    if engine == "codex":
        from drivers import codex
        return codex.find()
    raise ValueError(engine)


LOGIN_ARGS = {"claude": ("auth", "login", "--claudeai"), "codex": ("login",)}
STATUS_ARGS = {"claude": ("auth", "status", "--json"), "codex": ("login", "status")}
#: A press on "log out". The CLI removes its own stored login;
#: every turn of that engine needs a login again afterwards, which is why the page asks twice.
LOGOUT_ARGS = {"claude": ("auth", "logout"), "codex": ("logout",)}


#: How long a plan's name is kept. It changes when the user changes their subscription, not between looks, and
#: reading Codex's starts its app server; a login or logout forgets it at once.
PLAN_KEEP = 10 * 60


def account_name(engine: str, method: Any) -> str:
    """Which account the engine runs on, as the row names it: "Claude", "ChatGPT" or "API key"."""
    method = str(method or "").strip()
    if not method or method.lower() in ("none", "unknown"):
        return ""
    if "api" in method.lower() or "console" in method.lower():
        return "API key"
    if engine == "claude":
        return "Claude" if method == "claude.ai" else method
    return method


def plan_name(raw: Any) -> str:
    """"pro" -> "Pro". The CLIs say it in lower case; the row shows it as the provider writes it."""
    raw = str(raw or "").strip()
    return "" if raw.lower() in ("", "none", "unknown") else raw[:1].upper() + raw[1:]


def account_line(account: str, plan: str) -> str:
    """The quiet line under the name: account · plan. Both
    rows say the same two things."""
    return " · ".join(part for part in (account, plan) if part)


def email_of(raw: Any) -> str:
    """An email as the row shows it, or '' -- only something shaped like one, and never a long line."""
    raw = str(raw or "").strip()
    return raw if 3 <= len(raw) <= 254 and re.fullmatch(r"[^\s@]+@[^\s@]+", raw) else ""


def read_status(engine: str, out: str, rc: int) -> dict[str, Any]:
    """What the status command said, reduced to what the page shows."""
    if engine == "claude":
        try:
            said = json.loads(out)
        except ValueError:
            return {"logged_in": None, "how": "", "who": ""}
        how = account_line(account_name(engine, said.get("authMethod")), plan_name(said.get("subscriptionType")))
        logged_in = bool(said.get("loggedIn"))
        return {"logged_in": logged_in, "how": how, "who": email_of(said.get("email")) if logged_in else ""}
    text = out.strip()
    if rc == 0 and text.lower().startswith("logged in"):
        # Codex names the account only ("using ChatGPT"); its plan and email come from the app server.
        using = re.search(r"using (.+)$", text.splitlines()[0], flags=re.I)
        return {"logged_in": True, "how": account_name(engine, using.group(1)) if using else "", "who": ""}
    return {"logged_in": False, "how": "", "who": ""}


def _codex_account() -> dict[str, str]:
    """Codex's account from its app server's `account/read`: {"email", "plan"}, '' where it did not say.
    Measured on their machine: {"account": {"type", "email", "planType"},...} in 1.1 s --
    quicker than `account/rateLimits/read` (1.6 s), which is what this row read before, for the plan alone."""
    import plan_usage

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
                send({"jsonrpc": "2.0", "id": 2, "method": "account/read", "params": {}})
            elif msg.get("id") == 2:
                result = msg.get("result")
                return {"account": result.get("account")} if isinstance(result, dict) else None
        return None

    with tempfile.TemporaryDirectory(prefix="account-codex-", ignore_cleanup_errors=True) as where:
        got = plan_usage._run([*_cli("codex"), "app-server"], feed, where)
    account = (got or {}).get("account")
    account = account if isinstance(account, dict) else {}
    return {"email": email_of(account.get("email")), "plan": str(account.get("planType") or "")}


def sign_in_link(line: str) -> str:
    """The first link in `line` that points at a provider's own sign-in host, or ''."""
    for found in LINK.findall(line):
        host = found.split("/")[2].split(":")[0].lower()
        if any(host == allowed or host.endswith("." + allowed) for allowed in SIGN_IN_HOSTS):
            return found.rstrip(".,)")
    return ""


#: Another account without logging out on the provider's site first. The login page opened in the browser the user
#: uses carries the account already signed in there. A private window carries none, so the page asks
#: who. The flag each browser takes for one, by its program's name (their default: Chrome, read
#: from their https choice).
PRIVATE_FLAG = {"chrome.exe": "--incognito", "msedge.exe": "--inprivate", "brave.exe": "--incognito",
                "firefox.exe": "-private-window"}
#: A private window only for the provider's own page -- the local callback is no use in one.
PRIVATE_HOSTS = tuple(h for h in SIGN_IN_HOSTS if h not in ("localhost", "127.0.0.1"))


def private_browser() -> list[str] | None:
    """The default browser and its private-window flag, or None (not Windows, not known, not found)."""
    try:
        import winreg
    except ImportError:
        return None
    try:
        choice = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, choice) as key:
            prog = str(winreg.QueryValueEx(key, "ProgId")[0])
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog + r"\shell\open\command") as key:
            command = str(winreg.QueryValueEx(key, "")[0]).strip()
    except OSError:
        return None
    exe = command.split('"')[1] if command.startswith('"') else command.split(" ")[0]
    flag = PRIVATE_FLAG.get(os.path.basename(exe).lower())
    return [exe, flag] if flag and os.path.isfile(exe) else None


def private_link(link: str) -> bool:
    try:
        host = link.split("/")[2].split(":")[0].lower()
    except IndexError:
        return False
    return link.startswith("https://") and any(host == h or host.endswith("." + h) for h in PRIVATE_HOSTS)


class Accounts:
    """One per panel. `run` and `spawn` are seams for the tests; the real ones start processes.
    `on_change(engine)`: a login ended well or a logout went through -- the hub drops what still holds
    the old account (hub.account_changed)."""

    def __init__(self, run: Callable[..., subprocess.CompletedProcess] | None = None,
                 spawn: Callable[..., Any] | None = None, clock: Callable[[], float] = time.monotonic,
                 account: Callable[[], dict[str, str]] | None = None,
                 on_change: Callable[[str], None] | None = None,
                 browser: Callable[[], list[str] | None] | None = None):
        self._run = run or subprocess.run
        self._spawn = spawn or subprocess.Popen
        self._clock = clock
        self._account_reader = account
        self._on_change = on_change
        self._browser = browser or private_browser
        self._plans: dict[str, tuple[float, dict[str, str]]] = {}
        self._lock = threading.Lock()
        self._logins: dict[str, dict[str, Any]] = {}
        self._status: dict[str, tuple[float, dict[str, Any]]] = {}
        self._asking: set[str] = set()

    # ---------------------------------------------------------------- status

    def status(self, engine: str, fresh: bool = False) -> dict[str, Any]:
        held = self._status.get(engine)
        if not fresh and held and self._clock() - held[0] < STATUS_FRESH:
            return held[1]
        # Codex's account (plan + email) is read beside its status, not after it: two waits of ~1 s
        # one after the other were most of the 2.0-2.4 s the row took (measured).
        beside: dict[str, dict[str, str]] = {}
        reader = None
        if engine == "codex":
            reader = threading.Thread(target=lambda: beside.update(account=self._codex_account()),
                                      daemon=True, name="account-codex-read")
            reader.start()
        try:
            done = self._run([*_cli(engine), *STATUS_ARGS[engine]], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=STATUS_TIMEOUT,
                             stdin=subprocess.DEVNULL, **proctree.hidden())
            # Codex says "Logged in using ChatGPT" on stderr, not stdout (measured the first
            # version read stdout alone and showed them logged out while the user was logged in).
            said = (done.stdout or "") if engine == "claude" else (done.stdout or "") + (done.stderr or "")
            got = read_status(engine, said, done.returncode)
            if reader and got["logged_in"] and got["how"] == "ChatGPT":
                reader.join(STATUS_TIMEOUT)
                account = beside.get("account") or {}
                got["how"] = account_line(got["how"], plan_name(account.get("plan")))
                got["who"] = account.get("email") or ""
        except FileNotFoundError:
            got = {"logged_in": None, "how": "", "who": "", "missing": True}
        except Exception:                          # noqa: BLE001 -- the page shows "unknown", not a crash
            got = {"logged_in": None, "how": "", "who": ""}
        self._status[engine] = (self._clock(), got)
        return got

    def _codex_account(self) -> dict[str, str]:
        held = self._plans.get("codex")
        if held and self._clock() - held[0] < PLAN_KEEP:
            return held[1]
        try:
            account = (self._account_reader or _codex_account)()
        except Exception:                          # noqa: BLE001 -- the row shows the account alone
            account = {}
        self._plans["codex"] = (self._clock(), account)
        return account

    def _forget(self, engine: str) -> None:
        """A login or logout: the next look asks again, plan included."""
        self._status.pop(engine, None)
        self._plans.pop(engine, None)

    # ---------------------------------------------------------------- login

    def start(self, engine: str, private: bool = False) -> dict[str, Any]:
        """Start the engine's own login, once. A second press while it runs changes nothing.
        `private`: the sign-in page also opens in a private window as soon as its link is known, so
        another account can be picked (PRIVATE_FLAG). The engine opens its own tab as well -- neither
        CLI has a way to stop that (read `claude auth login --help`, `codex login --help`)."""
        if engine not in ENGINES:
            return {"error": "unknown engine"}
        with self._lock:
            held = self._logins.get(engine)
            if held and held["running"]:
                return self.login_state(engine)
            try:
                proc = self._spawn([*_cli(engine), *LOGIN_ARGS[engine]], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                   encoding="utf-8", errors="replace", env=dict(os.environ),
                                   **proctree.hidden())
            except (OSError, ValueError) as why:
                return {"error": i18n.t("server.accounts.error.login-command", kind=type(why).__name__)}
            held = {"proc": proc, "running": True, "ok": None, "link": "", "started": self._clock(),
                    "private": private, "opened_private": False}
            self._logins[engine] = held
        threading.Thread(target=self._watch, args=(engine, held), daemon=True,
                         name=f"login-{engine}").start()
        timer = threading.Timer(LOGIN_TIMEOUT, self._give_up, args=(engine, held))
        timer.daemon = True
        timer.start()
        return self.login_state(engine)

    def _watch(self, engine: str, held: dict[str, Any]) -> None:
        proc = held["proc"]
        for line in proc.stdout or []:
            if not held["link"]:
                held["link"] = sign_in_link(line)
                if held["link"] and held["private"]:
                    self.open_private(engine)
        code = proc.wait()
        self._forget(engine)
        # The new state is read HERE, before the row stops waiting: before, the login's end emptied the status, and the page's next look then waited
        # on a fresh status of its own -- up to two seconds of polling plus the CLI's own second or two.
        try:
            self.status(engine, fresh=True)
        except Exception:                          # noqa: BLE001 -- the next look asks again
            self._status.pop(engine, None)
        held["ok"] = code == 0
        held["running"] = False
        if code == 0:
            self._changed(engine)

    def _changed(self, engine: str) -> None:
        if self._on_change:
            try:
                self._on_change(engine)
            except Exception:                      # noqa: BLE001 -- the page's state is right either way
                pass

    def open_private(self, engine: str) -> dict[str, Any]:
        """The running login's sign-in page, in a private window of their default browser."""
        held = self._logins.get(engine)
        if not (held and held["running"]):
            return {"error": i18n.t("server.accounts.error.no-login")}
        link = held["link"]
        if not (link and private_link(link)):
            return {"error": i18n.t("server.accounts.error.page-not-yet")}
        browser = self._browser()
        if not browser:
            return {"error": i18n.t("server.accounts.error.no-private-browser")}
        try:
            # a window of its own, not a console: CREATE_NO_WINDOW touches consoles only (lesson 10)
            self._spawn([*browser, link], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, **proctree.hidden())
        except (OSError, ValueError) as why:
            return {"error": i18n.t("server.accounts.error.private-window", kind=type(why).__name__)}
        held["opened_private"] = True
        return self.login_state(engine)

    def _give_up(self, engine: str, held: dict[str, Any]) -> None:
        if held["running"]:
            try:
                held["proc"].kill()
            except OSError:
                pass
            held["timed_out"] = True

    def login_state(self, engine: str) -> dict[str, Any]:
        held = self._logins.get(engine)
        if not held:
            return {"running": False}
        return {"running": held["running"], "ok": held["ok"], "link": held["link"],
                "timed_out": bool(held.get("timed_out")), "private": bool(held.get("opened_private"))}

    def cancel(self, engine: str) -> dict[str, Any]:
        held = self._logins.get(engine)
        if held and held["running"]:
            try:
                held["proc"].kill()
            except OSError:
                pass
        return self.login_state(engine)

    def logout(self, engine: str) -> dict[str, Any]:
        """The engine's own logout. A login still running is stopped first."""
        if engine not in ENGINES:
            return {"error": "unknown engine"}
        self.cancel(engine)
        try:
            done = self._run([*_cli(engine), *LOGOUT_ARGS[engine]], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=STATUS_TIMEOUT,
                             stdin=subprocess.DEVNULL, **proctree.hidden())
            ok = done.returncode == 0
        except Exception:                          # noqa: BLE001 -- said as "did not log out", not a crash
            ok = False
        self._forget(engine)
        if ok:
            # Shown at once as logged out, and read again behind it: the answer no longer waits on a second CLI after the logout's own. An old
            # answer (older than STATUS_KEEP) is what makes the next look ask again, in the background.
            self._status[engine] = (self._clock() - STATUS_KEEP, {"logged_in": False, "how": "", "who": ""})
            self._changed(engine)
        return {"ok": ok} if ok else {"error": i18n.t("server.accounts.error.logout")}

    # ---------------------------------------------------------------- the page

    def _age_limit(self, engine: str) -> float:
        # While a login runs nothing is asked: the state changes when the login ends, and _watch reads it
        # then. Before, every look during a login started a status command beside the login's own.
        return float("inf") if self.login_state(engine).get("running") else STATUS_KEEP

    def _ask_in_background(self, engine: str) -> None:
        with self._lock:
            if engine in self._asking:
                return
            self._asking.add(engine)

        def ask() -> None:
            try:
                self.status(engine, fresh=True)      # the old answer stays shown until this one lands
            finally:
                self._asking.discard(engine)
        threading.Thread(target=ask, daemon=True, name=f"account-{engine}").start()

    def view(self) -> dict[str, Any]:
        """Every engine's state, without making the page wait for a CLI it has already heard from.

        Never asked yet: both are asked at once, side by side (the only wait, and it happens once --
        `warm` does it when the panel starts). Known: shown at once; `stale` when older than its age
        limit, and asked again in the background, so the page reads again a moment later."""
        unknown = [engine for engine in ENGINES if engine not in self._status]
        threads = [threading.Thread(target=self.status, args=(engine,), daemon=True) for engine in unknown]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(STATUS_TIMEOUT)
        out = {}
        for engine in ENGINES:
            held = self._status.get(engine)
            stale = bool(held) and self._clock() - held[0] >= self._age_limit(engine)
            if stale:
                self._ask_in_background(engine)
            got = held[1] if held else {"logged_in": None, "how": "", "who": ""}
            out[engine] = {**got, "login": self.login_state(engine), **({"stale": True} if stale else {})}
        return out

    def warm(self) -> None:
        """Ask both engines once, so the first look at the section finds the answer waiting."""
        threading.Thread(target=self.view, daemon=True, name="accounts-warm").start()
