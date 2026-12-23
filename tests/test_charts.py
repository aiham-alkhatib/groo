"""The board's charts (charts.py): the agent asks, the program computes every number.

What must hold: sums exact to the cent; a column's own cells decide its number format, and a column that
leaves it open is refused rather than guessed; dates group by period with the empty ones shown; nothing
outside the agent's folder is read; a skipped cell is counted and named by its row in the file.
"""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import charts


def _xlsx(path: Path, rows: list[list]) -> None:
    """A real workbook, the parts Excel writes: shared strings for text, numbers as they are."""
    strings: list[str] = []
    def cell(ref: str, v) -> str:
        if isinstance(v, str):
            if v not in strings:
                strings.append(v)
            return f'<c r="{ref}" t="s"><v>{strings.index(v)}</v></c>'
        return f'<c r="{ref}"><v>{v}</v></c>'
    body = "".join(f'<row r="{n}">' + "".join(cell(f"{chr(65 + i)}{n}", v) for i, v in enumerate(r)) + "</row>"
                   for n, r in enumerate(rows, start=1))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   '<sheets><sheet name="2025" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")


class Charts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cwd = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def put(self, name: str, text: str) -> None:
        (self.cwd / name).write_text(text, encoding="utf-8")

    def ask(self, **req) -> dict:
        self.put("charts.json", json.dumps({"charts": [{"id": "c", "title": "T", **req}]}))
        return charts.read(str(self.cwd))["charts"][0]

    def test_sums_are_exact(self):
        self.put("a.csv", "item,price\na,0.1\nb,0.2\nc,0.1\n")
        c = self.ask(file="a.csv", x="item", y=["price"], kind="bar")
        self.assertIsNone(c["error"])
        self.assertEqual(c["sums"][0]["total"], 0.4)
        self.assertEqual(c["sets"][0]["values"], [0.1, 0.2, 0.1])

    def test_the_column_decides_its_format(self):
        self.put("de.csv", "Monat;Betrag\nJan;1.234,50\nFeb;12,5\n")
        c = self.ask(file="de.csv", x="Monat", y=["Betrag"])
        self.assertEqual(c["sets"][0]["values"], [1234.5, 12.5])
        self.put("us.csv", 'm,amt\nJan,"1,234.50"\nFeb,"2,000"\n')
        self.assertEqual(self.ask(file="us.csv", x="m", y=["amt"])["sets"][0]["values"], [1234.5, 2000])

    def test_arabic_digits_are_numbers(self):
        self.put("ar.csv", "k,v\na,١٢٫٥\nb,٣\n")
        self.assertEqual(self.ask(file="ar.csv", x="k", y=["v"])["sets"][0]["values"], [12.5, 3])

    def test_an_open_format_is_refused_not_guessed(self):
        self.put("q.csv", 'm,amt\nJan,"1,234"\nFeb,"2,500"\n')
        c = self.ask(file="q.csv", x="m", y=["amt"])
        self.assertEqual(c["error"], "number-format")
        self.assertEqual(self.ask(file="q.csv", x="m", y=["amt"], decimal=",")["sets"][0]["values"], [1.234, 2.5])
        self.assertEqual(self.ask(file="q.csv", x="m", y=["amt"], decimal=".")["sets"][0]["values"], [1234, 2500])

    def test_dates_group_by_month_and_the_empty_month_shows(self):
        self.put("d.csv", "day,amt\n2026-01-05,10\n2026-01-20,5\n2026-03-02,7\n")
        c = self.ask(file="d.csv", x="day", by="month", y=["amt"], kind="line")
        self.assertEqual(c["labels"], ["2026-01", "2026-02", "2026-03"])
        self.assertEqual(c["sets"][0]["values"], [15, 0, 7])
        c = self.ask(file="d.csv", x="day", by="month", y=["amt"], agg="mean")
        self.assertEqual(c["sets"][0]["values"], [7.5, None, 7])

    def test_a_slashed_date_with_nothing_over_twelve_asks(self):
        self.put("s.csv", "day,amt\n03/04/2026,1\n05/06/2026,2\n")
        self.assertEqual(self.ask(file="s.csv", x="day", by="month", y=["amt"])["error"], "date-format")
        c = self.ask(file="s.csv", x="day", by="month", y=["amt"], date_order="mdy")
        self.assertEqual(c["labels"][0], "2026-03")
        self.put("t.csv", "day,amt\n25/04/2026,1\n05/06/2026,2\n")
        self.assertEqual(self.ask(file="t.csv", x="day", by="month", y=["amt"])["labels"][0], "2026-04")

    def test_nothing_outside_the_folder(self):
        outside = Path(self.dir.name).parent / "secret.csv"
        for name in ("../secret.csv", str(outside), "..\\secret.csv"):
            self.assertEqual(self.ask(file=name, y=[])["error"], "outside", name)
        self.put("x.exe", "MZ")
        self.assertEqual(self.ask(file="x.exe", y=[])["error"], "file-kind")

    def test_a_skipped_cell_is_counted_and_named_by_its_row(self):
        self.put("k.csv", "item,amt\n\na,5\nb,n/a\nc,7\n")
        c = self.ask(file="k.csv", x="item", y=["amt"])
        self.assertEqual(c["skipped"], 1)
        self.assertEqual(c["skipped_rows"][0], {"row": 4, "column": "amt", "value": "n/a"})
        self.assertEqual(c["sums"][0]["total"], 12)
        self.assertEqual(c["used"], 2)

    def test_count_where_and_a_letter_for_a_column(self):
        self.put("r.csv", "region,city\nNorth,A\nSouth,B\nNorth,C\nEast,D\n")
        c = self.ask(file="r.csv", x="region", kind="pie")
        self.assertEqual(dict(zip(c["labels"], c["sets"][0]["values"])), {"North": 2, "South": 1, "East": 1})
        c = self.ask(file="r.csv", x="A", where=[{"column": "region", "is": ["north", "East"]}])
        self.assertEqual(c["labels"], ["North", "East"])

    def test_a_pie_keeps_its_top_and_says_the_rest(self):
        self.put("p.csv", "k,v\n" + "".join(f"k{i},{i}\n" for i in range(1, 12)))
        c = self.ask(file="p.csv", x="k", y=["v"], kind="pie")
        self.assertEqual(len(c["labels"]), charts.PIE_SLICES)
        self.assertEqual(c["labels"][0], "k11")
        self.assertEqual(c["rest"], {"count": 3, "value": 6})
        self.put("n.csv", "k,v\na,3\nb,-1\n")
        self.assertEqual(self.ask(file="n.csv", x="k", y=["v"], kind="pie")["error"], "pie-negative")

    def test_a_workbook_its_numbers_and_its_dates(self):
        _xlsx(self.cwd / "w.xlsx", [["Date", "Revenue"], [46023, 100.5], [46024, 99.5], [46054, 10]])
        c = self.ask(file="w.xlsx", sheet="2025", x="Date", by="month", y=["Revenue"])
        self.assertIsNone(c["error"], c)
        self.assertEqual(c["labels"], ["2026-01", "2026-02"])
        self.assertEqual(c["sets"][0]["values"], [200, 10])
        self.assertEqual(c["sheets"], ["2025"])
        self.assertEqual(self.ask(file="w.xlsx", sheet="nope", y=[])["error"], "no-sheet")

    def test_json_rows(self):
        self.put("j.json", json.dumps([{"team": "a", "hours": 1.5}, {"team": "b", "hours": 2}, {"team": "a", "hours": 0.25}]))
        c = self.ask(file="j.json", x="team", y=["hours"])
        self.assertEqual(dict(zip(c["labels"], c["sets"][0]["values"])), {"a": 1.75, "b": 2})

    def test_a_missing_column_is_named(self):
        self.put("m.csv", "a,b\n1,2\n")
        c = self.ask(file="m.csv", x="a", y=["Revenue"])
        self.assertEqual((c["error"], c["detail"]), ("no-column", "Revenue"))
        self.assertEqual(c["columns"], ["a", "b"])

    def test_the_agent_gets_the_same_numbers(self):
        self.put("a.csv", "item,price\na,1\nb,2\n")
        self.ask(file="a.csv", x="item", y=["price"])
        self.assertTrue(charts.numbers_for_agent(str(self.cwd)))
        got = json.loads((self.cwd / charts.NUMBERS).read_text(encoding="utf-8"))
        self.assertEqual(got["charts"][0]["sums"][0]["total"], 3)
        self.assertEqual(got["charts"][0]["labels"], ["a", "b"])
        (self.cwd / "charts.json").unlink()
        self.assertFalse(charts.numbers_for_agent(str(self.cwd)))

    def test_a_broken_request_file_says_so(self):
        self.put("charts.json", "{not json")
        self.assertEqual(charts.read(str(self.cwd))["error"], "not-json")
        self.assertEqual(charts.read(str(self.cwd / "nowhere")), {"on": False, "charts": []})

    def test_an_entry_that_is_not_an_object_is_a_broken_chart_not_a_broken_board(self):
        self.put("a.csv", "k,v\na,1\n")
        self.put("charts.json", json.dumps({"charts": [5, {"id": "ok", "file": "a.csv", "x": "k", "y": ["v"]}]}))
        got = charts.read(str(self.cwd))["charts"]
        self.assertEqual([c["error"] for c in got], ["bad-request", None])


class Pinning(unittest.TestCase):
    """r3: a chart made for one answer is off the board until the user pins it; their pin changes only `pinned`, and
    only in the file the page read."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cwd = str(self.dir.name)
        (Path(self.cwd) / "a.csv").write_text("k,v\na,1\n", encoding="utf-8")
        self.write({"charts": [{"id": "board", "file": "a.csv", "x": "k", "y": ["v"]},
                               {"id": "said", "file": "a.csv", "x": "k", "y": ["v"], "pinned": False, "mine": "kept"}]})

    def tearDown(self):
        self.dir.cleanup()

    def write(self, data) -> None:
        (Path(self.cwd) / charts.FILE).write_text(json.dumps(data), encoding="utf-8")

    def test_on_the_board_unless_said_otherwise(self):
        view = charts.read(self.cwd)
        self.assertEqual([c["pinned"] for c in view["charts"]], [True, False])

    def test_their_pin_changes_only_pinned(self):
        seen = charts.read(self.cwd)["seen"]
        after = charts.set_pinned(self.cwd, "said", True, seen)
        self.assertEqual([c["pinned"] for c in after["charts"]], [True, True])
        raw = json.loads((Path(self.cwd) / charts.FILE).read_text(encoding="utf-8"))
        self.assertEqual(raw["charts"][1], {"id": "said", "file": "a.csv", "x": "k", "y": ["v"], "pinned": True, "mine": "kept"})
        self.assertNotEqual(after["seen"], seen)
        charts.set_pinned(self.cwd, "board", False, after["seen"])
        self.assertEqual([c["pinned"] for c in charts.read(self.cwd)["charts"]], [False, True])

    def test_a_list_the_agent_changed_since_is_refused(self):
        seen = charts.read(self.cwd)["seen"]
        self.write({"charts": [{"id": "said", "file": "a.csv", "pinned": False}]})
        with self.assertRaises(charts.Refused) as why:
            charts.set_pinned(self.cwd, "said", True, seen)
        self.assertEqual(why.exception.code, "changed")
        self.assertFalse(charts.read(self.cwd)["charts"][0]["pinned"])

    def test_a_chart_that_is_gone_is_named(self):
        seen = charts.read(self.cwd)["seen"]
        with self.assertRaises(charts.Refused) as why:
            charts.set_pinned(self.cwd, "nope", True, seen)
        self.assertEqual((why.exception.code, why.exception.detail), ("gone", "nope"))


class ChatLine(unittest.TestCase):
    """r3: the reply's [[chart: id]] line is cut out, never shown or spoken, and names the charts under it."""

    def test_the_line_is_cut_and_its_ids_returned(self):
        self.assertEqual(charts.split_charts("Here it is.\n[[chart: Sales-Month | costs]]"),
                         ("Here it is.", ["sales-month", "costs"]))

    def test_with_the_other_lines_in_any_order(self):
        import hub
        text = "Done.\n[[chart: a]]\n[[refine: shorter | warmer]]\n[[suggest: next]]"
        body, refine = hub.split_refinements(text)
        body, ids = charts.split_charts(body)
        body, suggestion = hub.split_suggestion(body)
        self.assertEqual((body, refine, ids, suggestion), ("Done.", ["shorter", "warmer"], ["a"], "next"))

    def test_at_most_four_and_none_twice(self):
        self.assertEqual(charts.split_charts("x [[chart: a|b|a|c|d|e]]")[1], ["a", "b", "c", "d"])

    def test_half_a_line_is_cut_and_never_reaches_the_voice(self):
        import hub
        self.assertEqual(charts.split_charts("Text.\n[[chart: a"), ("Text.", []))
        self.assertEqual(hub._before_suggestion("Text.\n[[cha"), "Text.\n")
        self.assertEqual(hub._before_suggestion("Text.\n[[chart: a]]"), "Text.\n")

    def test_no_line_leaves_the_reply_alone(self):
        self.assertEqual(charts.split_charts("a [[b]] c"), ("a [[b]] c", []))


class TheTurn(unittest.TestCase):
    """The hub's note: how to ask for a chart to an agent that can write the request, a plain no to one that
    cannot, and the program's numbers written beside the request before the turn."""

    def note(self, cwd: str, tools: list[str]) -> str:
        from types import SimpleNamespace
        from unittest.mock import patch
        import hub as hub_module
        import rail
        minion = SimpleNamespace(id="g", cwd=cwd, card="", note="", allowed_tools=tools, name="G", rail=[])
        hub = SimpleNamespace(minions={"g": minion}, voice_on=False, sessions={})
        with patch.object(hub_module.broker_policy, "server_for", return_value=None), \
                patch.object(rail, "developer", return_value=False):
            return hub_module.Hub._note_for(hub, "g")

    def test_who_can_write_is_told_how_and_who_cannot_is_told_no(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertIn(charts.NOTE_ALWAYS, self.note(home, ["Read", "Write"]))
            self.assertIn(charts.NOTE_CHAT, self.note(home, ["Read", "Write"]))
            told = self.note(home, ["Read"])
            self.assertNotIn(charts.NOTE_CHAT, told)
            self.assertIn(charts.NOTE_CANNOT, told)
            self.assertNotIn(charts.NOTE_ALWAYS, told)
            self.assertNotIn(charts.NOTE, told)

    def test_the_numbers_are_fresh_before_the_turn(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "a.csv").write_text("k,v\na,2\nb,3\n", encoding="utf-8")
            (Path(home) / "charts.json").write_text(json.dumps({"charts": [{"file": "a.csv", "x": "k", "y": ["v"]}]}),
                                                    encoding="utf-8")
            self.assertIn(charts.NOTE, self.note(home, ["Write"]))
            got = json.loads((Path(home) / charts.NUMBERS).read_text(encoding="utf-8"))
            self.assertEqual(got["charts"][0]["sums"][0]["total"], 5)


if __name__ == "__main__":
    unittest.main()
