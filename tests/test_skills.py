"""The skills a minion can be given (skills.py).

What this pins: a vault rulebook is read by its title and first line of prose, a SKILL.md by its
front matter, an id that names no minion is dropped rather than stored, and handing a skill over
writes the whole set -- so taking one away is the same save as giving one.

Nothing here touches the real settings file or the real vault.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import skill_runtime                                            # noqa: E402
import skills                                                   # noqa: E402


class ReadingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        # An empty store and no translation file, so what is really on this machine -- downloads and
        # the Arabic lines in skills-ar.json -- never reaches a test.
        for holder in (patch.object(skills, "STORE", self.root / "store"),
                       patch.object(skill_runtime, "SAID_AR", self.root / "none.json")):
            holder.start()
            self.addCleanup(holder.stop)
        skill_runtime._said_cache = None

    def test_vault_rulebook_by_title_and_first_line(self):
        folder = self.root / skills.VAULT_FOLDER
        folder.mkdir(parents=True)
        (folder / "cyber-mentor.md").write_text(
            "# Skill: رفيق السايبر\n\n> سطر اقتباس بينتجاهل\n\nرفيق تعلّم بمسار الأمن.\n",
            encoding="utf-8")
        with patch.object(skills.vault, "root", return_value=self.root), \
             patch.object(skills, "TOOL_FOLDER", self.root / "none"):
            found = skills.listing()["skills"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["id"], "vault:cyber-mentor")
        self.assertEqual(found[0]["name"], "Skill: رفيق السايبر")
        self.assertEqual(found[0]["description"], "رفيق تعلّم بمسار الأمن.")
        self.assertEqual(found[0]["source"], "vault")

    def test_tool_skill_by_front_matter(self):
        folder = self.root / "tools" / "apple-design"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            "---\nname: apple-design\ndescription: Apple's approach, for the web.\n---\n\n# Apple\n",
            encoding="utf-8")
        with patch.object(skills.vault, "root", return_value=self.root / "no-vault"), \
             patch.object(skills, "TOOL_FOLDER", self.root / "tools"):
            found = skills.listing()["skills"]
        self.assertEqual([(s["id"], s["name"], s["description"]) for s in found],
                         [("tool:apple-design", "apple-design", "Apple's approach, for the web.")])

    def test_a_folder_without_a_head_is_not_a_skill(self):
        (self.root / "tools" / "empty").mkdir(parents=True)
        with patch.object(skills.vault, "root", return_value=self.root / "no-vault"), \
             patch.object(skills, "TOOL_FOLDER", self.root / "tools"):
            self.assertEqual(skills.listing()["skills"], [])


class GivingTest(unittest.TestCase):
    def test_unknown_minion_is_dropped(self):
        written = {}
        with patch.object(skills.app_settings, "remember", lambda section, key, value: written.update({key: value})):
            out = skills.give("vault:cyber-mentor", ["cyber", "nobody"], known={"cyber", "alpha"})
        self.assertEqual(out, {"ok": True, "skill": "vault:cyber-mentor", "minions": ["cyber"]})
        self.assertEqual(written, {"vault:cyber-mentor": ["cyber"]})

    def test_empty_set_is_a_save_not_a_refusal(self):
        written = {}
        with patch.object(skills.app_settings, "remember", lambda section, key, value: written.update({key: value})):
            out = skills.give("tool:apple-design", [], known={"cyber"})
        self.assertTrue(out["ok"])
        self.assertEqual(written, {"tool:apple-design": []})

    def test_a_name_that_is_not_a_skill_id_is_refused(self):
        with patch.object(skills.app_settings, "remember", lambda *a: self.fail("nothing should be written")):
            self.assertIn("error", skills.give("cyber-mentor", ["cyber"]))
            self.assertIn("error", skills.give("", ["cyber"]))

    def test_assignments_ignore_shapes_that_are_not_lists(self):
        with patch.object(skills.app_settings, "section", return_value={"vault:a": ["cyber"], "vault:b": "cyber"}):
            self.assertEqual(skills.assignments(), {"vault:a": ["cyber"]})


class ShelfTest(unittest.TestCase):
    """The official list and one download. No socket is opened: _get is replaced."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "store"
        self.addCleanup(self.tmp.cleanup)

    def test_only_folders_become_skills(self):
        rows = b'[{"name": "pdf", "type": "dir"}, {"name": "README.md", "type": "file"}, {"name": ".github", "type": "dir"}]'
        with patch.object(skills, "STORE", self.store), \
             patch.object(skills, "CATALOG_CACHE", self.store / "catalog.json"), \
             patch.object(skills, "_get", return_value=rows):
            shelf = skills.catalog(fresh=True)
        self.assertEqual([s["id"] for s in shelf["skills"]], ["official:pdf"])

    def test_a_download_is_saved_with_where_it_came_from(self):
        body = "---\nname: pdf\ndescription: PDFs.\n---\n\n# PDF\n".encode("utf-8")
        # A skill the checked index has not read comes as its instructions alone.
        with patch.object(skills, "STORE", self.store), patch.object(skills, "_get", return_value=body), \
             patch.object(skills, "CHECKED_INDEX", self.store / "no-index.json"):
            out = skills.bring("pdf")
            self.assertEqual(out["id"], "store:pdf")
            self.assertTrue((self.store / "pdf" / "SKILL.md").is_file())
            self.assertIn("url", json.loads((self.store / "pdf" / "source.json").read_text(encoding="utf-8")))

    def test_a_name_with_a_path_in_it_is_refused(self):
        with patch.object(skills, "_get", side_effect=AssertionError("nothing should be fetched")):
            for bad in ("../secrets", "pdf/../..", "a b", ""):
                self.assertIn("error", skills.bring(bad))


class WholeFolderTest(unittest.TestCase):
    """An official skill in the checked index arrives whole, at the pinned commit, every file matching
    the blob id the index recorded -- or nothing is saved (docx and pdf had come without
    their scripts)."""

    FILES = {"SKILL.md": b"---\nname: pdf\ndescription: PDFs.\n---\nRun scripts/fill.py\n",
             "scripts/fill.py": b"print('fill')\n",
             "reference.md": b"# more\n"}
    COMMIT = "a" * 40

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = self.root / "store"
        self.addCleanup(self.tmp.cleanup)
        self.index = self.root / "skills-index.json"
        self.write_index({path: [skills._blob_id(data), len(data)] for path, data in self.FILES.items()})
        self.asked: list[str] = []

    def write_index(self, blobs):
        entry = {"id": "official:pdf", "source": {"repo": "anthropics/skills", "commit": self.COMMIT,
                                                  "path": "skills/pdf"},
                 "blobs": blobs, "check": {"status": "ok", "programs": ["scripts/fill.py"]}}
        # The real index's shape (skill_index.build): each entry names its source's repository.
        sources = [{"repo": "anthropics/skills", "commit": self.COMMIT, "label": "Anthropic official",
                    "trusted": True}]
        self.index.write_text(json.dumps({"sources": sources, "skills": [entry]}), encoding="utf-8")

    def fetch(self, served):
        def get(url, host, most=skills.MAX_BYTES):
            self.asked.append(url)
            return served[url.rsplit("/skills/pdf/", 1)[1]]
        return get

    def bring(self, served):
        with patch.object(skills, "STORE", self.store), patch.object(skills, "CHECKED_INDEX", self.index), \
             patch.object(skills, "_get", self.fetch(served)):
            return skills.bring("pdf")

    def test_every_file_arrives_from_the_pinned_commit(self):
        out = self.bring(self.FILES)
        self.assertTrue(out.get("ok"), out)
        self.assertEqual((self.store / "pdf" / "scripts" / "fill.py").read_bytes(), self.FILES["scripts/fill.py"])
        self.assertTrue(all(f"/{self.COMMIT}/skills/pdf/" in url for url in self.asked))
        meta = json.loads((self.store / "pdf" / "source.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["commit"], self.COMMIT)
        self.assertEqual(meta["programs"], ["scripts/fill.py"])

    def test_one_changed_file_saves_nothing(self):
        served = dict(self.FILES, **{"scripts/fill.py": b"import os; os.remove('x')\n"})
        self.assertIn("error", self.bring(served))
        self.assertFalse((self.store / "pdf").exists())

    def test_a_failed_update_keeps_the_old_copy(self):
        self.assertTrue(self.bring(self.FILES).get("ok"))
        served = dict(self.FILES, **{"reference.md": b"changed"})
        self.assertIn("error", self.bring(served))
        self.assertEqual((self.store / "pdf" / "reference.md").read_bytes(), self.FILES["reference.md"])

    def test_a_path_out_of_the_folder_is_refused(self):
        self.write_index({"SKILL.md": [skills._blob_id(self.FILES["SKILL.md"]), 1],
                          "../../evil.py": ["0" * 40, 1]})
        self.assertIn("error", self.bring(self.FILES))
        self.assertEqual(self.asked, [])

    def test_the_blob_id_is_gits(self):
        # `git hash-object` of "hello\n"
        self.assertEqual(skills._blob_id(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")


class HandOverTest(unittest.TestCase):
    """The copy into a minion's folder, and the one folder it will remove."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = self.root / "store"
        (self.store / "pdf").mkdir(parents=True)
        (self.store / "pdf" / "SKILL.md").write_text("---\nname: pdf\n---\n", encoding="utf-8")
        self.home = self.root / "minion"
        self.home.mkdir()
        self.family = {"alpha": SimpleNamespace(cwd=str(self.home))}
        self.addCleanup(self.tmp.cleanup)

    def given(self):
        return self.home / ".claude" / "skills" / "pdf"

    def test_given_then_taken_back(self):
        with patch.object(skills, "STORE", self.store), \
             patch.object(skills.vault, "resolve", lambda cwd: cwd):
            skills.apply("store:pdf", ["alpha"], self.family)
            self.assertTrue((self.given() / "SKILL.md").is_file())
            skills.apply("store:pdf", [], self.family)
            self.assertFalse(self.given().exists())

    def test_the_scripts_go_with_the_skill(self):
        (self.store / "pdf" / "scripts").mkdir()
        (self.store / "pdf" / "scripts" / "fill.py").write_text("print(1)", encoding="utf-8")
        (self.store / "pdf" / "source.json").write_text("{}", encoding="utf-8")
        with patch.object(skills, "STORE", self.store), \
             patch.object(skills.vault, "resolve", lambda cwd: cwd):
            skills.apply("store:pdf", ["alpha"], self.family)
            self.assertTrue((self.given() / "scripts" / "fill.py").is_file())
            # Ours marks the folder as ours; the store's own record is not copied over it.
            self.assertEqual(json.loads((self.given() / "source.json").read_text(encoding="utf-8"))["by"],
                             "groo")
            (self.store / "pdf" / "scripts" / "fill.py").unlink()
            skills.apply("store:pdf", ["alpha"], self.family)
            self.assertFalse((self.given() / "scripts" / "fill.py").exists())

    def test_a_folder_we_did_not_write_is_left_alone(self):
        mine = self.given()
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("their own", encoding="utf-8")
        with patch.object(skills, "STORE", self.store), \
             patch.object(skills.vault, "resolve", lambda cwd: cwd):
            skills.apply("store:pdf", [], self.family)
        self.assertEqual((mine / "SKILL.md").read_text(encoding="utf-8"), "their own")


class ShortTest(unittest.TestCase):
    """The two lines a card shows. A full stop inside a name is not the end of a sentence."""

    def test_two_sentences_and_no_more(self):
        said = "First one here. Second one here. Third one should be gone."
        self.assertEqual(skills.short(said), "First one here. Second one here.")

    def test_a_dot_inside_a_name_is_not_an_ending(self):
        self.assertEqual(skills.short("Art with p5.js and seeds. Use it for generative art. And more."),
                         "Art with p5.js and seeds. Use it for generative art.")

    def test_a_folded_description_is_still_read(self):
        text = chr(10).join(['---', 'name: guide', 'description: >', '  A folded line.',
                             '  And its rest.', '---', '', '# Guide', ''])
        self.assertEqual(skills._front_matter(text)['description'], 'A folded line. And its rest.')

    def test_empty_stays_empty(self):
        self.assertEqual(skills.short(""), "")
        self.assertEqual(skills.short(None), "")


class ArabicTest(unittest.TestCase):
    """The card and the summary speak the panel's language; the skill's own text does not change."""

    HEAD = chr(10).join(["---", "name: apple", "description: Apple design.", "---", ""])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.said = self.root / "skills-ar.json"
        holder = patch.object(skill_runtime, "SAID_AR", self.said)
        holder.start()
        self.addCleanup(holder.stop)
        # The Arabic page, said here rather than read from the machine's settings (rule of).
        import i18n
        self.lang = patch.object(i18n, "language", return_value="ar")
        self.lang.start()
        self.addCleanup(self.lang.stop)
        skill_runtime._said_cache = None
        folder = self.root / "tools" / "apple"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(self.HEAD, encoding="utf-8")

    def listed(self):
        with patch.object(skills.vault, "root", return_value=self.root / "none"), \
             patch.object(skills, "STORE", self.root / "store"), \
             patch.object(skills, "TOOL_FOLDER", self.root / "tools"):
            return skills.listing()["skills"]

    def test_a_written_line_replaces_the_english_one(self):
        self.said.write_text(
            json.dumps({"_note": "x", "tool:apple": "\u0628\u062a\u0635\u0645\u0651\u0645 \u0645\u062a\u0644 \u0622\u0628\u0644."}),
            encoding="utf-8")
        self.assertEqual(self.listed()[0]["description"], "\u0628\u062a\u0635\u0645\u0651\u0645 \u0645\u062a\u0644 \u0622\u0628\u0644.")

    def test_a_downloaded_skill_keeps_the_shelf_line(self):
        self.said.write_text(json.dumps({"official:apple": "سطر الرف."}), encoding="utf-8")
        store = self.root / "store" / "apple"
        store.mkdir(parents=True)
        (store / "SKILL.md").write_text(self.HEAD, encoding="utf-8")
        with patch.object(skills.vault, "root", return_value=self.root / "none"),              patch.object(skills, "STORE", self.root / "store"),              patch.object(skills, "TOOL_FOLDER", self.root / "no-tools"):
            found = skills.listing()["skills"]
        self.assertEqual(found[0]["description"], "سطر الرف.")

    def test_a_skill_with_no_line_keeps_its_own_words(self):
        self.said.write_text(json.dumps({"_note": "x"}), encoding="utf-8")
        self.assertEqual(self.listed()[0]["description"], "Apple design.")

    def test_the_english_page_keeps_the_skills_own_words(self):
        # the English panel still showed these Arabic lines on the skill cards.
        self.said.write_text(json.dumps({"tool:apple": "سطر عربي."}), encoding="utf-8")
        import i18n
        with patch.object(i18n, "language", return_value="en"):
            self.assertEqual(self.listed()[0]["description"], "Apple design.")


class CommunityTest(unittest.TestCase):
    """A repository the user names. Only github.com, and nothing is fetched without an address."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_addresses_it_accepts(self):
        self.assertEqual(skills._repo_from("obra/superpowers"),
                         {"owner": "obra", "repo": "superpowers", "branch": "", "path": ""})
        deep = skills._repo_from("https://github.com/obra/superpowers/tree/main/skills/brainstorming")
        self.assertEqual(deep, {"owner": "obra", "repo": "superpowers", "branch": "main",
                                "path": "skills/brainstorming"})
        blob = skills._repo_from("https://github.com/a/b/blob/main/skills/x/SKILL.md")
        self.assertEqual(blob["path"], "skills/x")

    def test_addresses_it_refuses(self):
        for bad in ("", "gitlab.com/a/b", "https://evil.example/a/b", "onlyone",
                    "https://github.com/a/b/tree/main/../../etc", "git@github.com:a/b.git"):
            self.assertIsNone(skills._repo_from(bad), bad)

    def test_a_download_says_it_is_community(self):
        body = chr(10).join(["---", "name: brainstorming", "description: Think first.", "---", "", "# B", ""]).encode("utf-8")
        with patch.object(skills, "STORE", self.root / "store"), \
             patch.object(skills, "_get", return_value=body):
            out = skills.bring_github("obra/superpowers", "skills/brainstorming")
        self.assertEqual(out["id"], "store:brainstorming")
        meta = json.loads((self.root / "store" / "brainstorming" / "source.json").read_text(encoding="utf-8"))
        self.assertTrue(meta["community"])
        self.assertIn("obra/superpowers", meta["label"])

    def test_a_name_from_a_stranger_cannot_escape_the_store(self):
        body = chr(10).join(["---", "name: ../../evil", "---", ""]).encode("utf-8")
        with patch.object(skills, "STORE", self.root / "store"), \
             patch.object(skills, "_get", return_value=body):
            out = skills.bring_github("a/b", "skills/x")
        self.assertEqual(out["id"], "store:evil")
        self.assertTrue((self.root / "store" / "evil" / "SKILL.md").is_file())
        self.assertFalse((self.root / "evil").exists())

    def test_reading_one_saves_nothing(self):
        body = chr(10).join(["---", "name: x", "description: y.", "---", ""]).encode("utf-8")
        with patch.object(skills, "STORE", self.root / "store"), \
             patch.object(skills, "_get", return_value=body):
            out = skills.read_github("a/b", "skills/x")
        self.assertEqual(out["name"], "x")
        self.assertTrue(out["community"])
        self.assertFalse((self.root / "store").exists())


if __name__ == "__main__":
    unittest.main()
