"""accounts: the login state each CLI reports, and its own login started on a press.

What this pins: only "logged in or not, how, and who" leaves the module -- the account's email, never an organisation or a line of the command's
output; a link is repeated only when it points at a provider's own sign-in host; and a
second press while a login runs starts nothing new. No process is started: `run` and `spawn` are fakes.
"""
import io
import json
import subprocess
import threading
import unittest
from unittest.mock import patch

import accounts

#: The status read an Accounts makes on its own -- after a login ends (_watch), on a look -- when a test
#: gave it no runner of its own. Without it the default ran the real CLI on PATH (measured).
QUIET = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "Not logged in\n")  # noqa: E731


class Reading(unittest.TestCase):
    def test_claude_says_who_and_the_page_keeps_how_and_the_email_only(self):
        out = json.dumps({"loggedIn": True, "authMethod": "claude.ai", "email": "someone@example.org",
                          "orgName": "Org", "orgId": "d1d6", "subscriptionType": "max"})
        got = accounts.read_status("claude", out, 0)
        self.assertEqual(got, {"logged_in": True, "how": "Claude · Max", "who": "someone@example.org"})

    def test_only_something_shaped_like_an_email_is_shown(self):
        self.assertEqual(accounts.email_of("a@b.c"), "a@b.c")
        for bad in ("", None, "no at sign", "two words@x.y", "a@b@c", "x" * 300 + "@y.z"):
            self.assertEqual(accounts.email_of(bad), "", bad)

    def test_both_rows_say_account_then_plan(self):
        # --
        # the two lines answered different questions. Now both: account · plan.
        self.assertEqual(accounts.account_line("Claude", accounts.plan_name("pro")), "Claude · Pro")
        self.assertEqual(accounts.account_line("ChatGPT", accounts.plan_name("plus")), "ChatGPT · Plus")
        self.assertEqual(accounts.account_line("ChatGPT", accounts.plan_name("")), "ChatGPT")
        self.assertEqual(accounts.account_name("claude", "api_key"), "API key")
        self.assertEqual(accounts.account_name("codex", "an API key"), "API key")

    def test_claude_logged_out(self):
        got = accounts.read_status("claude", '{"loggedIn": false, "authMethod": "none"}', 1)
        self.assertEqual(got, {"logged_in": False, "how": "", "who": ""})

    def test_claude_unreadable_is_unknown_not_logged_out(self):
        self.assertIsNone(accounts.read_status("claude", "boom", 1)["logged_in"])

    def test_codex(self):
        self.assertEqual(accounts.read_status("codex", "Logged in using ChatGPT\n", 0),
                         {"logged_in": True, "how": "ChatGPT", "who": ""})
        self.assertFalse(accounts.read_status("codex", "Not logged in\n", 1)["logged_in"])


class Links(unittest.TestCase):
    def test_a_providers_sign_in_page_is_kept(self):
        line = "If the browser did not open, visit: https://claude.ai/oauth/authorize?code=true&x=1"
        self.assertTrue(accounts.sign_in_link(line).startswith("https://claude.ai/oauth/authorize"))
        self.assertTrue(accounts.sign_in_link("go to https://auth.openai.com/oauth/authorize?a=b").startswith("https://auth.openai.com/"))

    def test_any_other_host_is_dropped(self):
        self.assertEqual(accounts.sign_in_link("see https://evil.example/claude.ai/login"), "")
        self.assertEqual(accounts.sign_in_link("see https://claude.ai.evil.example/x"), "")
        self.assertEqual(accounts.sign_in_link("no link here"), "")


class FakeProc:
    def __init__(self, lines, code=0):
        self.stdout = io.StringIO("".join(lines))
        self.code = code
        self.killed = False
        self.gate = threading.Event()

    def wait(self):
        self.gate.wait(5)
        return -9 if self.killed else self.code

    def kill(self):
        self.killed = True
        self.gate.set()


class Login(unittest.TestCase):
    def setUp(self):
        for name, fake in (("_cli", lambda engine: [engine]), ("_codex_account", lambda: {})):
            patcher = patch.object(accounts, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_one_press_one_login_and_the_link(self):
        started = []
        proc = FakeProc(["Opening browser...\n", "visit https://claude.ai/oauth/authorize?x=1\n"])
        def spawn(cmd, **kw):
            started.append(cmd)
            return proc
        acc = accounts.Accounts(spawn=spawn, run=lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, 0, json.dumps({"loggedIn": True, "email": "me@example.org"}), ""))
        acc.start("claude")
        acc.start("claude")                  # a second press while it runs
        self.assertEqual(started, [["claude", "auth", "login", "--claudeai"]])
        for _ in range(50):
            if acc.login_state("claude")["link"]:
                break
            threading.Event().wait(0.02)
        self.assertTrue(acc.login_state("claude")["link"].startswith("https://claude.ai/"))
        self.assertTrue(acc.login_state("claude")["running"])
        proc.gate.set()
        for _ in range(50):
            if not acc.login_state("claude")["running"]:
                break
            threading.Event().wait(0.02)
        self.assertEqual(acc.login_state("claude"), {"running": False, "ok": True,
                                                     "link": "https://claude.ai/oauth/authorize?x=1", "timed_out": False,
                                                     "private": False})
        # the new state was read before the row stopped waiting: the page's next look does not wait on a CLI
        self.assertEqual(acc.view()["claude"]["who"], "me@example.org")

    def test_a_login_that_ended_well_tells_the_hub_and_one_that_failed_does_not(self):
        for code, told in ((0, ["claude"]), (1, [])):
            changed = []
            proc = FakeProc([], code=code)
            acc = accounts.Accounts(spawn=lambda cmd, **kw: proc, on_change=changed.append,
                                    run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "{}", ""))
            acc.start("claude")
            proc.gate.set()
            for _ in range(50):
                if not acc.login_state("claude")["running"]:
                    break
                threading.Event().wait(0.02)
            self.assertEqual(changed, told, code)

    def test_cancel_stops_it(self):
        proc = FakeProc([])
        acc = accounts.Accounts(spawn=lambda cmd, **kw: proc, run=QUIET)
        acc.start("codex")
        acc.cancel("codex")
        self.assertTrue(proc.killed)

    def test_logout_runs_the_engines_own_logout_and_reads_the_new_state(self):
        ran = []
        out = {"said": "Logged in using ChatGPT\n"}
        def run(cmd, **kw):
            ran.append(cmd)
            if cmd[1:] == ["logout"]:
                out["said"] = "Not logged in\n"
            return subprocess.CompletedProcess(cmd, 0, "", out["said"] if cmd[1:] == ["login", "status"] else "")
        changed = []
        acc = accounts.Accounts(run=run, on_change=changed.append)
        acc.status("codex")
        self.assertEqual(acc.logout("codex"), {"ok": True})
        self.assertIn(["codex", "logout"], ran)
        self.assertEqual(changed, ["codex"])                              # the hub drops the old account
        # the answer does not wait on a second CLI --
        # it is shown logged out at once, and asked again behind it
        self.assertEqual(ran.count(["codex", "login", "status"]), 1)
        view = acc.view()
        self.assertFalse(view["codex"]["logged_in"])
        self.assertTrue(view["codex"].get("stale"))
        for _ in range(50):
            if ran.count(["codex", "login", "status"]) == 2:
                break
            threading.Event().wait(0.02)
        self.assertEqual(ran.count(["codex", "login", "status"]), 2)

    def test_a_logout_that_failed_changes_nothing(self):
        changed = []
        run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "")
        acc = accounts.Accounts(run=run, on_change=changed.append)
        self.assertIn("error", acc.logout("claude"))
        self.assertEqual(changed, [])
        self.assertIn("error", acc.logout("gemini"))

    def test_an_unknown_engine_starts_nothing(self):
        acc = accounts.Accounts(spawn=lambda *a, **k: self.fail("nothing should start"), run=QUIET)
        self.assertIn("error", acc.start("gemini"))

    def test_codex_says_it_on_stderr(self):
        # Measured `codex login status` prints its line on stderr; reading stdout alone
        # showed them logged out while the user was logged in.
        run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", "Logged in using ChatGPT\n")
        self.assertEqual(accounts.Accounts(run=run).status("codex"), {"logged_in": True, "how": "ChatGPT", "who": ""})

    def test_codex_row_carries_its_plan_and_email_read_once(self):
        run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", "Logged in using ChatGPT\n")
        asked = []
        acc = accounts.Accounts(run=run, account=lambda: asked.append(1) or {"plan": "plus", "email": "me@example.org"})
        got = acc.status("codex", fresh=True)
        self.assertEqual((got["how"], got["who"]), ("ChatGPT · Plus", "me@example.org"))
        acc.status("codex", fresh=True)
        self.assertEqual(len(asked), 1)                # the plan is kept; it starts the app server
        acc.logout("codex")
        acc.status("codex", fresh=True)
        self.assertEqual(len(asked), 2)                # a logout forgets it

    def test_a_known_answer_is_shown_at_once_and_asked_again_behind(self):
        #. The page must not wait on a CLI it has
        # already heard from.
        now = [0.0]
        calls = []
        gate = threading.Event()
        def run(cmd, **kw):
            calls.append(cmd[0])
            if len(calls) > 2:
                gate.wait(5)                  # the background ask is slow; the view must not wait on it
            return subprocess.CompletedProcess(cmd, 0, '{"loggedIn": true}' if cmd[0] == "claude" else "", "Logged in using ChatGPT\n")
        acc = accounts.Accounts(run=run, clock=lambda: now[0])
        first = acc.view()
        self.assertEqual(sorted(calls), ["claude", "codex"])
        self.assertNotIn("stale", first["claude"])
        now[0] = accounts.STATUS_KEEP + 1
        view = acc.view()                   # returns while the background ask is held at the gate
        self.assertTrue(view["claude"]["logged_in"])
        self.assertTrue(view["claude"].get("stale"))
        gate.set()

    def test_warm_asks_before_anyone_looks(self):
        asked = threading.Event()
        def run(cmd, **kw):
            asked.set()
            return subprocess.CompletedProcess(cmd, 0, "{}", "")
        accounts.Accounts(run=run).warm()
        self.assertTrue(asked.wait(2))

    def test_the_view_never_carries_the_commands_output(self):
        run = lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, 0, json.dumps({"loggedIn": True, "email": "someone@example.org", "orgName": "Secret Org",
                                "orgId": "d1d6f374", "subscriptionType": "pro"})
            if cmd[0] == "claude" else "Logged in using ChatGPT\n", "")
        view = accounts.Accounts(run=run).view()
        self.assertEqual(view["claude"]["who"], "someone@example.org")
        for never in ("Secret Org", "d1d6f374", "orgName", "subscriptionType"):
            self.assertNotIn(never, json.dumps(view))
        self.assertEqual(view["claude"]["how"], "Pro")
        self.assertTrue(view["codex"]["logged_in"])


    def test_codex_reads_its_account_beside_its_status_not_after(self):
        # 2.0-2.4 s a row, two ~1 s waits one after the other
        both = threading.Barrier(2, timeout=2)
        def run(cmd, **kw):
            both.wait()                       # passes only if the account read is waiting at the same time
            return subprocess.CompletedProcess(cmd, 0, "", "Logged in using ChatGPT\n")
        def account():
            both.wait()
            return {"plan": "plus", "email": "me@example.org"}
        got = accounts.Accounts(run=run, account=account).status("codex", fresh=True)
        self.assertEqual(got["who"], "me@example.org")

    def test_nothing_is_asked_while_a_login_runs(self):
        now = [0.0]
        ran = []
        def run(cmd, **kw):
            ran.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, '{"loggedIn": false}', "Not logged in\n")
        proc = FakeProc([])
        acc = accounts.Accounts(run=run, spawn=lambda cmd, **kw: proc, clock=lambda: now[0])
        acc.view()
        before = len(ran)
        acc.start("claude")
        for step in range(1, 6):              # five looks over a minute, the page asking every second
            now[0] = step * 12.0
            self.assertNotIn("stale", acc.view()["claude"])
        threading.Event().wait(0.1)
        self.assertEqual([c for c in ran[before:] if c[0] == "claude"], [])
        proc.kill()



class Private(unittest.TestCase):
    """Another account without logging out on the provider's site."""

    def setUp(self):
        # Both, as Login has them: with `_cli` alone, the Codex row's account read ran the real
        # `codex app-server` found on PATH, from a thread (measured).
        for name, fake in (("_cli", lambda engine: [engine]), ("_codex_account", lambda: {})):
            patcher = patch.object(accounts, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def login(self, lines, browser=lambda: ["chrome.exe", "--incognito"], private=True):
        started = []
        proc = FakeProc(lines)
        def spawn(cmd, **kw):
            started.append(cmd)
            return proc if cmd[0] == "claude" else None
        acc = accounts.Accounts(spawn=spawn, browser=browser,
                                run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "{}", ""))
        acc.start("claude", private=private)
        for _ in range(50):
            if acc.login_state("claude")["link"]:
                break
            threading.Event().wait(0.02)
        threading.Event().wait(0.05)
        self.addCleanup(proc.kill)
        return acc, started

    def test_the_sign_in_page_opens_in_a_private_window_as_soon_as_it_is_known(self):
        acc, started = self.login(["visit https://claude.ai/oauth/authorize?x=1\n"])
        self.assertEqual(started[1], ["chrome.exe", "--incognito", "https://claude.ai/oauth/authorize?x=1"])
        self.assertTrue(acc.login_state("claude")["private"])

    def test_an_ordinary_login_opens_no_private_window(self):
        acc, started = self.login(["visit https://claude.ai/oauth/authorize?x=1\n"], private=False)
        self.assertEqual(len(started), 1)
        self.assertEqual(acc.open_private("claude")["running"], True)       # but the button still can
        self.assertEqual(started[1][-1], "https://claude.ai/oauth/authorize?x=1")

    def test_only_the_providers_own_page_and_never_the_local_callback(self):
        self.assertTrue(accounts.private_link("https://claude.ai/oauth/authorize?a=1"))
        self.assertTrue(accounts.private_link("https://auth.openai.com/oauth/authorize?a=1"))
        for bad in ("http://localhost:1455/callback", "https://127.0.0.1/x", "http://claude.ai/x",
                    "https://claude.ai.evil.example/x", "javascript:alert(1)", ""):
            self.assertFalse(accounts.private_link(bad), bad)
        acc, started = self.login(["open http://localhost:54545/callback\n"])
        self.assertEqual(len(started), 1)                                  # a localhost link: no window
        self.assertIn("error", acc.open_private("claude"))

    def test_no_browser_that_knows_a_private_window_says_so(self):
        acc, started = self.login(["visit https://claude.ai/oauth/authorize?x=1\n"], browser=lambda: None)
        self.assertEqual(len(started), 1)
        self.assertIn("error", acc.open_private("claude"))

    def test_nothing_opens_without_a_running_login(self):
        acc = accounts.Accounts(spawn=lambda *a, **k: self.fail("nothing should start"), run=QUIET)
        self.assertIn("error", acc.open_private("claude"))


if __name__ == "__main__":
    unittest.main()
