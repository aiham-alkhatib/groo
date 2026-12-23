"""No path reaches the page through an error: nothing on screen shows how the machine is laid out.
A branch that catches an OSError must not send its text as it is -- an OSError's text is the full
path of the file, the user's folder name included."""
import ast
import re
import unittest
from pathlib import Path

import uploads

ROOT = Path(__file__).resolve().parent.parent
OS_ERRORS = {"OSError", "IOError", "FileNotFoundError", "PermissionError", "FileExistsError",
             "IsADirectoryError", "NotADirectoryError"}


def _names(node):
    if node is None:
        return set()
    if isinstance(node, ast.Tuple):
        return set().union(*(_names(e) for e in node.elts))
    if isinstance(node, ast.Attribute):
        return {node.attr}
    return {node.id} if isinstance(node, ast.Name) else set()


def _raw_uses(handler: ast.ExceptHandler) -> list[int]:
    """Lines where the caught error's own text is put into a string: f"{why}" or str(why)."""
    name, found = handler.name, []
    body = ast.Module(body=handler.body, type_ignores=[])
    # Whatever sits inside a print() goes to the local console, not the page -- however many lines
    # the call spans.
    printed = {id(d) for n in ast.walk(body)
               if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"
               for d in ast.walk(n)}
    for node in ast.walk(body):
        if id(node) in printed:
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "str" \
                and any(isinstance(a, ast.Name) and a.id == name for a in node.args):
            found.append(node.lineno)
        if isinstance(node, ast.FormattedValue) and isinstance(node.value, ast.Name) and node.value.id == name:
            found.append(node.lineno)
    return found


# Modules whose records are written to files and never drawn in the panel (none at present).
INTERNAL: set[str] = set()


def _modules():
    for path in sorted(list(ROOT.glob("*.py")) + list((ROOT / "drivers").glob("*.py"))):
        if path.name not in INTERNAL:
            yield path


class NoPathInErrors(unittest.TestCase):
    def test_no_os_error_text_goes_to_the_page_raw(self):
        for path in _modules():
            file = path.name
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for handler in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)):
                if not handler.name or not (_names(handler.type) & OS_ERRORS):
                    continue
                raw = _raw_uses(handler)
                # One way through is allowed: the text is used only when the error is NOT an OSError,
                # which the branch has to say in so many words.
                source = ast.get_source_segment(path.read_text(encoding="utf-8"), handler) or ""
                if f"isinstance({handler.name}, OSError)" in source:
                    continue
                self.assertEqual(raw, [], f"{file}:{handler.lineno} sends an OSError's text -- use uploads.plain")

    def test_the_skills_page_says_it_in_words(self):
        import urllib.error
        import skills
        offline = skills._error_said(urllib.error.URLError("getaddrinfo failed"), "ما قدرت أنزّلها")
        self.assertTrue(offline.startswith("ما قدرت أنزّلها: "))
        self.assertNotIn("getaddrinfo", offline)
        local = skills._error_said(PermissionError(13, "Denied", r"C:\Users\Someone\x\SKILL.md"), "ما قدرت أحفظها")
        self.assertNotIn("Someone", local)
        self.assertEqual(skills._error_said(ValueError("الملف مش JSON"), "ما قدرت أقراها"), "ما قدرت أقراها: الملف مش JSON")

    def test_plain_says_it_without_the_path(self):
        self._plain_cases()

    def _plain_cases(self):
        for why in (FileNotFoundError(2, "No such file", r"C:\Users\Someone\secret.md"),
                    PermissionError(13, "Denied", r"C:\Users\Someone\secret.md"),
                    OSError(28, "No space", r"C:\Users\Someone\secret.md")):
            said = uploads.plain(why, "ما قدرت أقرا")
            self.assertNotIn("Someone", said)
            self.assertNotIn(":\\", said)


class NoSystemFileInThePagesWords(unittest.TestCase):
    """The page's own sentences name no file of the program. Only sentences a person reads:
    Arabic ones."""

    LITERAL = re.compile(r"'([^'\n]*)'|`([^`]*)`|\"([^\"\n]*)\"")
    FILE = re.compile(r"\b[\w-]+\.(json|jsonl|md|py|sqlite|exe|log)\b|[A-Za-z]:\\")

    def test_no_arabic_sentence_names_a_file(self):
        found = []
        for path in sorted((ROOT / "ui").glob("*.js")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if line.strip().startswith(("//", "*", "/*")):
                    continue
                for match in self.LITERAL.finditer(line):
                    said = next(g for g in match.groups() if g is not None)
                    if re.search(r"[؀-ۿ]", said) and self.FILE.search(said):
                        found.append(f"{path.name}:{number}: {said[:80]}")
        self.assertEqual(found, [])


class NoPathInActivityLines(unittest.TestCase):
    """The notebook's line, for both engines: a step's `path` must not show whole, nor may a
    command's text carry every path it touched."""

    def test_paths_in_a_line_are_cut_to_their_last_part(self):
        import tool_views
        cases = {
            r'cd "C:\Users\Some One\dev" && python run.py': 'cd "dev" && python run.py',
            r"type C:\Users\someone\notes\a.md": "type a.md",
            "ls -la /c/Users/someone/dev": "ls -la dev",
            "cat /home/someone/x.txt | head": "cat x.txt | head",
            r"dir \\server\share\folder": "dir folder",
        }
        for said, expected in cases.items():
            with self.subTest(said=said):
                self.assertEqual(tool_views.bare_paths(said), expected)

    def test_what_is_not_a_machine_path_is_left_alone(self):
        import tool_views
        for said in ("curl https://example.com/api/v1/items", "git diff src/app.js",
                     "python -m unittest tests.test_x", "npm run build", "echo 3/4"):
            with self.subTest(said=said):
                self.assertEqual(tool_views.bare_paths(said), said)

    def test_codex_says_a_file_by_its_name_and_a_command_without_paths(self):
        from drivers import codex
        self.assertEqual(codex.describe({"path": r"C:\Users\someone\vault\plan.md"}), "plan.md")
        self.assertEqual(codex.describe({"command": r'rg -n x "C:\Users\a b\vault"'}), 'rg -n x "vault"')
        self.assertEqual(codex.describe({"url": "https://example.com/a/b"}), "https://example.com/a/b")

    def test_claude_says_a_command_without_paths(self):
        from drivers import claude_code
        said = claude_code.describe("Bash", {"command": r"type C:\Users\someone\secret.md"})
        self.assertEqual(said, "type secret.md")


if __name__ == "__main__":
    unittest.main()
