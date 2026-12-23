"""An.xlsx becomes text a locked minion can read: every filled cell, its value and its formula.

Why: quantity sheets are a real user's files, and a locked minion reads text
only. A number with no formula beside it cannot be checked. The
workbook here is written by hand, the smallest one Excel itself would open, so the test needs no
library and nothing from the machine.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import extract  # noqa: E402

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def workbook(path: Path, rows: str) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {NS} {RNS}><sheets>'
                   '<sheet name="BOQ" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst {NS}><si><t>Concrete C30</t></si><si><t>m3</t></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {NS}><sheetData>{rows}</sheetData></worksheet>")
    return path


class Sheet(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sheet-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_values_and_formulas_reach_the_text(self):
        path = workbook(self.tmp / "boq.xlsx",
                        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
                        '<c r="C1"><v>12.5</v></c><c r="D1"><v>85</v></c>'
                        '<c r="E1"><f>C1*D1</f><v>1062.5</v></c>'
                        '<c r="F1" t="inlineStr"><is><t>checked</t></is></c><c r="G1"/></row>')
        self.assertTrue(extract.readable(path))
        text, sheets = extract.read(path)
        self.assertEqual(sheets, 1)
        self.assertIn("## BOQ", text)
        for line in ("A1: Concrete C30", "B1: m3", "C1: 12.5", "E1: 1062.5   [=C1*D1]", "F1: checked"):
            self.assertIn(line, text)
        self.assertNotIn("G1", text)                   # an empty cell is not a line

    def test_a_broken_workbook_says_so(self):
        bad = self.tmp / "bad.xlsx"
        bad.write_bytes(b"not a zip")
        with self.assertRaises(extract.Cannot):
            extract.read(bad)


if __name__ == "__main__":
    unittest.main()
