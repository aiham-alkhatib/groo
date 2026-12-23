"""Plugins, words only: the check, the unpacking, and who gets what."""
import io
import json
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import i18n
import plugin_store
from tests.lang_fixture import in_arabic

setUpModule = in_arabic


def folder(files: dict) -> Path:
    root = Path(tempfile.mkdtemp())
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


MANIFEST = {".claude-plugin/plugin.json": json.dumps({"name": "p", "description": "d"})}


class CheckTest(unittest.TestCase):
    def test_words_only_pass_and_are_counted(self) -> None:
        got = plugin_store.check(folder({**MANIFEST, "skills/a/SKILL.md": "x", "skills/a/references/more.md": "m",
                                         "commands/b.md": "y", "agents/c.md": "z", "README.md": "r"}))
        self.assertEqual(got["why"], [])
        self.assertEqual(got["counts"], {"skills": 1, "commands": 1, "agents": 1})

    def test_what_runs_by_itself_is_refused(self) -> None:
        cases = {"hooks/hooks.json": "{}", ".mcp.json": "{}", "scripts/run.sh": "rm", "tool.py": "x",
                 "skills/a/helper.js": "x"}
        for rel, text in cases.items():
            with self.subTest(rel=rel):
                self.assertTrue(plugin_store.check(folder({**MANIFEST, rel: text}))["why"])

    def test_the_manifest_can_declare_hooks_too(self) -> None:
        got = plugin_store.check(folder({".claude-plugin/plugin.json": json.dumps({"hooks": {"x": 1}})}))
        self.assertIn(i18n.t(plugin_store.RUNS_BY_ITSELF["hooks"]), got["why"])

    def test_no_manifest_is_refused(self) -> None:
        self.assertTrue(plugin_store.check(folder({"README.md": "x"}))["why"])


def archive(members: list) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data, kind in members:
            info = tarfile.TarInfo(name)
            if kind == "sym":
                info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class UnpackTest(unittest.TestCase):
    def setUp(self) -> None:
        self.into = Path(tempfile.mkdtemp())

    def tearDown(self) -> None:
        shutil.rmtree(self.into, ignore_errors=True)

    def test_only_the_plugin_folder_is_taken(self) -> None:
        plugin_store._unpack(archive([("repo-sha/plugins/p/commands/a.md", b"a", "file"),
                                      ("repo-sha/other/secret.md", b"s", "file")]), "plugins/p", self.into)
        self.assertEqual(sorted(str(p.relative_to(self.into)).replace("\\", "/") for p in self.into.rglob("*") if p.is_file()),
                         ["commands/a.md"])

    def test_a_path_out_of_the_folder_is_skipped(self) -> None:
        plugin_store._unpack(archive([("repo-sha/ok.md", b"a", "file"), ("repo-sha/../../evil.md", b"x", "file")]),
                             "", self.into)
        self.assertFalse((self.into.parent / "evil.md").exists())

    def test_a_link_stops_everything(self) -> None:
        with self.assertRaises(plugin_store.PluginError):
            plugin_store._unpack(archive([("repo-sha/link", b"", "sym")]), "", self.into)

    def test_too_many_files_stop_everything(self) -> None:
        many = [(f"repo-sha/f{i}.md", b"x", "file") for i in range(plugin_store.MAX_FILES + 1)]
        with self.assertRaises(plugin_store.PluginError):
            plugin_store._unpack(archive(many), "", self.into)

    def test_only_github_at_a_pinned_commit(self) -> None:
        for url, sha in (("https://evil.example/a/b.git", "a" * 40), ("https://github.com/a/b.git", "main")):
            with self.subTest(url=url, sha=sha), self.assertRaises(plugin_store.PluginError):
                plugin_store._download(url, sha)


class GiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Path(tempfile.mkdtemp())
        self.saved: dict = {}
        (self.store / "anthropic__p").mkdir()
        (self.store / "anthropic__p" / "a.md").write_text("x", encoding="utf-8")
        digest = plugin_store._digest(self.store / "anthropic__p")
        (self.store / "anthropic__p.json").write_text(json.dumps({"id": "anthropic:p", "digest": digest}), encoding="utf-8")
        self.patches = [mock.patch.object(plugin_store, "STORE", self.store),
                        mock.patch.object(plugin_store.app_settings, "section", lambda name: dict(self.saved)),
                        mock.patch.object(plugin_store.app_settings, "remember",
                                          lambda name, key, value: self.saved.__setitem__(key, value))]
        for p in self.patches:
            p.start()
        self.family = {m: SimpleNamespace(id=m, name=m) for m in ("beta", "gamma")}

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.store, ignore_errors=True)

    def test_given_and_loaded_for_that_minion_only(self) -> None:
        self.assertTrue(plugin_store.give("anthropic:p", ["beta"], self.family)["ok"])
        self.assertEqual(plugin_store.flags_for("beta"), ["--plugin-dir", str(self.store / "anthropic__p")])
        self.assertEqual(plugin_store.flags_for("gamma"), [])

    def test_a_plugin_changed_on_disk_is_not_loaded(self) -> None:
        plugin_store.give("anthropic:p", ["beta"], self.family)
        (self.store / "anthropic__p" / "a.md").write_text("changed", encoding="utf-8")
        self.assertEqual(plugin_store.flags_for("beta"), [])

    def test_not_downloaded_cannot_be_given(self) -> None:
        self.assertIn("error", plugin_store.give("anthropic:nothing", ["beta"], self.family))


if __name__ == "__main__":
    unittest.main()
