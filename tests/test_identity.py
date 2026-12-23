"""Nothing of the machine and the people this program grew up with reaches the open edition.

It was written by one person for their own use before it was opened: their name stood under the ball,
in nine hundred comments and in the test data, and the minions of their own vault were named in the
code as if every user had them. This keeps them out of what is carried.

Two lists of words, and neither is written here. A guard that named the names would be the leak, so
each word is kept as the first sixteen hex digits of the SHA-256 of its lower-cased letters, and
every word of every carried file is hashed and looked up:

  OWNER never, anywhere. A hit fails with the file and the line, not the word.
  FAMILY the names of one vault's minions. Several are also ordinary words or model names, so
           this one is a ratchet, per file: no file may hold more of them than
           tests/identity-baseline.json says, and the baseline comes down as they are cleaned.

.venv/Scripts/python tests/test_identity.py --write the baseline, from what is there now
.venv/Scripts/python tests/test_identity.py --hash WORD a word's entry for a list

What is carried: in the checkout the edition is extracted from, what tools/open_allowlist.py lists
(the closed half is still beside it there, and is not this test's business). In the edition's own
repository that tool is gone, and it is every text file in the tree.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path(__file__).with_name("identity-baseline.json")
TEXT = {".py", ".js", ".mjs", ".cjs", ".html", ".css", ".json", ".md", ".txt", ".toml", ".yml", ".yaml", ".svg"}
SKIP = {".git", "node_modules", ".venv", "__pycache__", "logs"}
WORD = re.compile(r"[^\W_]+")

OWNER = frozenset((
    "0493a08de7eb5925", "26f135752027f3d9", "2a46b26a3c92e16e", "42457258504e14c7", "5652ce7d4c5b07f4",
    "5773cc892dd650c8", "670e62a942a3e958", "672e699200cd19e1", "77f566d8b35dba89", "a452e4189e914fbd",
    "c672b1260a1ca0ca", "f6ef42e953a738ef", "fbe039feccb4575b",
))
FAMILY = frozenset((
    "09a117312cfc44ee", "09d9efe69c623fbd", "10ada428354b21cc", "11c17dd11848931d", "136c67657614311f",
    "1784b80a676f7d8c", "1895f2b1264c89c3", "1f3d26d178563595", "2429a8c877f5f28c", "2dbd218072117713",
    "3a0d393399e685f4", "448bcc447b7d8e5e", "569d8732a30e2cf6", "693b286515bd1dd0", "6c44af9293bb553e",
    "6e98df59f14c0782", "6f228151ab363563", "7c8ccc86c11654af", "8b833fa04a139d8a", "8db59feb4d217f26",
    "9233d36b8d5d9253", "93773ff35b227b58", "a8b1fc83cb92ad90", "ae60c9f2c692f51a", "b493d48364afe44d",
    "bb73ba37f668a90b", "dad02ad0f474cd59", "df6b07176a9b17cc", "ffedd43b74f97d33",
))


def entry(word: str) -> str:
    return hashlib.sha256(word.lower().encode("utf-8")).hexdigest()[:16]


def carried(root: Path = ROOT) -> list[Path]:
    """The files this guards, by the rule in the module's note."""
    # Named in pieces and loaded at run time, on purpose: the tool stays behind and this file goes
    # without it, so the tool's own reading must not count it as something this test needs.
    tool = root.joinpath("tools", "open_allowlist" + ".py")
    if tool.is_file():
        sys.path.insert(0, str(tool.parent))
        try:
            open_allowlist = importlib.import_module(tool.stem)
        finally:
            sys.path.pop(0)
        data = open_allowlist.build(root)
        names = [*data["files"], *open_allowlist.TEST_TOOLS]
        found = [name if name.endswith(".py") else name.replace(".", "/") + ".py" for name in names]
        for key in ("web_files", "tests", "web_tests", "carried"):
            found += data[key]
        paths = {root / rel for rel in found}
    else:
        paths = {p for p in root.rglob("*") if not SKIP & set(p.relative_to(root).parts)}
    return sorted(p for p in paths if p.is_file() and p.suffix in TEXT and p != BASELINE)


_SEEN: dict[str, str] = {}


def _entry(word: str) -> str:
    if word not in _SEEN:
        _SEEN[word] = entry(word)
    return _SEEN[word]


def read(root: Path = ROOT) -> tuple[list[str], dict[str, int]]:
    """Where an owner's word stands (), and how many family words each file holds."""
    owner, family = [], {}
    for path in carried(root):
        rel = path.relative_to(root).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").split("\n"), start=1):
            for word in WORD.findall(line):
                found = _entry(word.lower())
                if found in OWNER:
                    owner.append(f"{rel}:{number}")
                elif found in FAMILY:
                    family[rel] = family.get(rel, 0) + 1
    return owner, family


class Identity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.owner, cls.family = read()
        cls.allowed = json.loads(BASELINE.read_text(encoding="utf-8"))

    def test_the_owner_is_named_nowhere(self) -> None:
        self.assertFalse(self.owner, "a word of the first owner's (their name, their vault) stands at: "
                                     + ", ".join(self.owner[:20]))

    def test_no_file_gains_a_name_of_one_vaults_minions(self) -> None:
        grew = {f: (self.allowed.get(f, 0), n) for f, n in self.family.items() if n > self.allowed.get(f, 0)}
        self.assertFalse(grew, "a minion of one vault named in what everybody gets (file: allowed -> now). "
                               f"Say «a minion», or use a made-up id in a test: {grew}")

    def test_the_baseline_comes_down_with_the_names(self) -> None:
        slack = {f: (n, self.family.get(f, 0)) for f, n in self.allowed.items() if self.family.get(f, 0) < n}
        self.assertFalse(slack, "names were cleaned out -- lower the baseline so they cannot come back "
                                f"(tests/test_identity.py --write): {slack}")

    def test_the_lists_hold_no_word(self) -> None:
        """Entries only: sixteen hex digits each, so a name pasted into a list fails here."""
        for found in OWNER | FAMILY:
            self.assertRegex(found, r"^[0-9a-f]{16}$")

    def test_a_word_is_found_whatever_its_case(self) -> None:
        self.assertEqual(entry("Word"), entry("wORD"))

    def test_it_bites(self) -> None:
        """A made-up word on the owner's list, written into a tree with no allow-list tool: found, by
        file and line, in a comment as in a string."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "tests").mkdir()
            (root / "a.py").write_text("x = 1\n# Zzqword's call\n", encoding="utf-8")
            (root / "tests" / "b.mjs").write_text("const who = 'zzqword'\n", encoding="utf-8")
            (root / "logs").mkdir()
            (root / "logs" / "c.txt").write_text("zzqword\n", encoding="utf-8")
            with mock.patch.object(sys.modules[__name__], "OWNER", frozenset({entry("zzqword")})):
                owner, _ = read(root)
        self.assertEqual(owner, ["a.py:2", "tests/b.mjs:1"])


if __name__ == "__main__":
    if "--write" in sys.argv:
        _, numbers = read()
        BASELINE.write_text(json.dumps(numbers, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                            encoding="utf-8")
        print(f"{sum(numbers.values())} family words in {len(numbers)} files")
    elif "--hash" in sys.argv:
        print(entry(sys.argv[sys.argv.index("--hash") + 1]))
    else:
        unittest.main()
