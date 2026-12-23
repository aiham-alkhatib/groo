"""Each engine's models, asked of the engine (model_list.py).

The answers are cut from the first live read of both engines. Pure: no engine is started here, and
the file of models seen is a temporary one -- never the machine's.

Run with: python -m unittest tests.test_model_list
"""
from __future__ import annotations

import contextlib
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hub as hub_module  # noqa: E402
import model_list  # noqa: E402
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic

CLAUDE = {"models": [
    {"value": "default", "resolvedModel": "claude-opus-5-5", "displayName": "Default (recommended)",
     "description": "Opus 5.5 · Best for everyday, complex tasks", "supportedEffortLevels": ["low", "high"]},
    {"value": "opus", "resolvedModel": "claude-opus-5-5", "displayName": "Opus",
     "description": "Opus 5.5 · Best for everyday, complex tasks · ~2× usage vs Sonnet",
     "supportedEffortLevels": ["low", "medium", "high", "xhigh", "max"]},
    {"value": "claude-fable-5-1[1m]", "resolvedModel": "claude-fable-5-1", "displayName": "Fable",
     "description": "Fable 5.1 · Most capable · Requires usage credits"},
    {"value": "haiku", "resolvedModel": "claude-haiku-4-5-20251001", "displayName": "Haiku",
     "description": "Haiku 4.5 · Fastest for quick answers"},
]}
CODEX = {"data": [
    {"id": "gpt-6-astra", "model": "gpt-6-astra", "displayName": "GPT-6-Astra", "hidden": False,
     "supportedReasoningEfforts": [{"reasoningEffort": "low"}, {"reasoningEffort": "ultra"}]},
    {"id": "gpt-5.6-sol", "model": "gpt-5.6-sol", "displayName": "GPT-5.6-Sol", "hidden": False},
    {"id": "secret", "model": "secret", "displayName": "Hidden", "hidden": True},
    {"id": "gpt-5.5", "model": "gpt-5.5", "displayName": "GPT-5.5", "hidden": False, "upgrade": "gpt-5.6-sol",
     "upgradeInfo": {"model": "gpt-5.6-sol", "retirementAt": 1792004400}},
], "nextCursor": None}


class Rows(unittest.TestCase):
    def test_claude_names_each_alias_by_the_version_it_stands_for(self):
        rows = model_list.claude_models(CLAUDE)
        self.assertEqual([(r["value"], r["label"]) for r in rows],
                         [("opus", "Opus 5.5"), ("claude-fable-5-1[1m]", "Fable 5.1"), ("haiku", "Haiku 4.5")])
        self.assertEqual(rows[0]["efforts"], ["low", "medium", "high", "xhigh", "max"])

    def test_the_context_window_is_not_part_of_the_name(self):
        # The engine's real row, value opus[1m], "Opus 5.5 with 1M context · Best for...".
        row = {"value": "opus[1m]", "displayName": "Opus",
               "description": "Opus 5.5 with 1M context · Best for everyday, complex tasks"}
        [got] = model_list.claude_models({"models": [row]})
        self.assertEqual((got["value"], got["label"]), ("opus[1m]", "Opus 5.5"))
        # And a list saved before the fix is tidied on its way to the picker.
        saved = {"claude": [{"value": "opus[1m]", "label": "Opus 5.5 with 1M context"}]}
        self.assertEqual(model_list.with_locks(saved, {})["claude"][0]["label"], "Opus 5.5")
        self.assertEqual(model_list.tidy("GPT-6 Astra"), "GPT-6 Astra")

    def test_no_default_row(self):
        self.assertNotIn("default", [r["value"] for r in model_list.claude_models(CLAUDE)])

    def test_codex_hidden_models_stay_hidden_and_names_read_well(self):
        rows = model_list.codex_models(CODEX)
        self.assertEqual([r["label"] for r in rows], ["GPT-6 Astra", "GPT-5.6 Sol", "GPT-5.5"])
        self.assertEqual(rows[0]["efforts"], ["low", "ultra"])

    def test_a_retiring_model_carries_its_replacement_and_date(self):
        old = model_list.codex_models(CODEX)[-1]
        self.assertEqual((old["upgrade"], old["retires_at"]), ("gpt-5.6-sol", 1792004400.0))

    def test_a_shape_we_do_not_know_gives_no_rows_not_a_crash(self):
        self.assertEqual(model_list.claude_models({"models": "?"}), [])
        self.assertEqual(model_list.codex_models({"data": [None, 3, {"hidden": False}]}), [])


class Newest(unittest.TestCase):
    """Only the latest version of each model is offered."""

    def test_an_older_version_and_a_replaced_one_are_not_newest(self):
        rows = model_list.mark_newest(model_list.codex_models(CODEX) + [
            {"value": "claude-opus-5", "label": "Opus 5", "upgrade": ""},
            {"value": "opus", "label": "Opus 5.5", "upgrade": ""}])
        self.assertEqual([r["label"] for r in rows if r["newest"]], ["GPT-6 Astra", "GPT-5.6 Sol", "Opus 5.5"])

    def test_different_models_of_one_generation_are_all_newest(self):
        rows = model_list.mark_newest([{"value": v, "label": l, "upgrade": ""} for v, l in
                                       (("s", "GPT-5.6 Sol"), ("t", "GPT-5.6 Terra"), ("l", "GPT-5.6 Luna"))])
        self.assertTrue(all(r["newest"] for r in rows))

    def test_nothing_is_dropped_only_flagged(self):
        rows = model_list.codex_models(CODEX)
        self.assertEqual(len(model_list.mark_newest(rows)), len(rows))


class News(unittest.TestCase):
    def test_the_first_list_is_not_news(self):
        self.assertEqual(model_list.new_ones({}, {"codex": model_list.codex_models(CODEX)}), {})

    def test_a_model_not_seen_before_is_news(self):
        seen = {"codex": {"gpt-5.6-sol": {}, "gpt-5.5": {}}}
        self.assertEqual(model_list.new_ones(seen, {"codex": model_list.codex_models(CODEX)}),
                         {"codex": ["GPT-6 Astra"]})


class Retiring(unittest.TestCase):
    ROWS = model_list.codex_models(CODEX)

    def test_before_the_date_nothing_moves(self):
        self.assertEqual(model_list.due(self.ROWS, "gpt-5.5", now=1792004399), "")

    def test_after_the_date_the_replacement(self):
        self.assertEqual(model_list.due(self.ROWS, "gpt-5.5", now=1792004401), "gpt-5.6-sol")

    def test_a_model_with_no_replacement_stays(self):
        self.assertEqual(model_list.due(self.ROWS, "gpt-6-astra", now=9e9), "")


class Locked(unittest.TestCase):
    """Fable is locked until the account pays for it. Usage credits on, or a plan whose limits include it, opens it."""

    ROWS = model_list.claude_models(CLAUDE)

    def locks(self, plan):
        return {r["label"]: r["locked"] for r in model_list.with_locks({"claude": self.ROWS}, {"claude": plan})["claude"]}

    def test_on_pro_without_credits_only_fable_is_locked(self):
        self.assertEqual(self.locks({"plan": "pro", "extra_usage": False}),
                         {"Opus 5.5": False, "Fable 5.1": True, "Haiku 4.5": False})

    def test_credits_on_opens_it(self):
        self.assertFalse(self.locks({"plan": "pro", "extra_usage": True})["Fable 5.1"])

    def test_max_includes_it(self):
        self.assertFalse(self.locks({"plan": "max_5x", "extra_usage": False})["Fable 5.1"])

    def test_no_usage_read_yet_is_locked(self):
        self.assertTrue(self.locks(None)["Fable 5.1"])

    def test_by_name_when_the_description_says_nothing(self):
        row = {"value": "claude-fable-6", "label": "Fable 6", "description": "For your toughest challenges"}
        self.assertTrue(model_list.locked("claude", row, {"plan": "pro"}))

    def test_a_locked_row_points_to_the_official_page(self):
        row = model_list.with_locks({"claude": self.ROWS}, {"claude": {"plan": "pro"}})["claude"][1]
        self.assertEqual((row["help"], row["plan"]), (model_list.CREDITS_HELP, "pro"))
        self.assertTrue(row["help"].startswith("https://support.claude.com/"))

    def test_codex_is_never_locked_by_this(self):
        rows = model_list.with_locks({"codex": model_list.codex_models(CODEX)}, {})["codex"]
        self.assertFalse(any(r["locked"] for r in rows))

    def test_the_hub_refuses_a_locked_pick(self):
        minion = SimpleNamespace(model="opus", models={}, driver="claude")
        edits = []
        stub = SimpleNamespace(minions={"fixture-minion": minion}, model_lists={"claude": self.ROWS},
                               plan={"claude": {"plan": "pro", "extra_usage": False}},
                               _edit_registry=lambda mid, fn: edits.append(mid))
        stub.models_view = lambda: hub_module.Hub.models_view(stub)
        stub._locked_model = lambda d, m: hub_module.Hub._locked_model(stub, d, m)
        for asked in ("claude-fable-5-1[1m]", "claude-fable-5-1"):
            got = hub_module.Hub.set_model(stub, "fixture-minion", asked)
            self.assertEqual((got["ok"], got.get("locked")), (False, True))
        self.assertEqual((minion.model, edits), ("opus", []))
        self.assertTrue(hub_module.Hub.set_model(stub, "fixture-minion", "haiku")["ok"])


class TheHub(unittest.TestCase):
    """What the hub does with a list: remember it, announce what is new, move who must move."""

    def stub(self, seen_file, minions, rows):
        published, moved = [], []
        stub = SimpleNamespace(
            MODELS_SEEN=seen_file, model_lists={}, _models_lock=threading.Lock(), minions=minions,
            publish=lambda kind, **k: published.append((kind, k)),
            _models_reader=lambda engine: (lambda: rows),
            _driver_of=lambda mid: "codex",
            set_model=lambda mid, model: (moved.append((mid, model)), {"ok": True})[1])
        stub._models_seen_path = lambda: seen_file
        stub._models_last_path = lambda: seen_file.with_name("last.json")
        stub.PLAN_ENGINES = hub_module.Hub.PLAN_ENGINES
        stub._engine_held = lambda engine: contextlib.nullcontext(True)   # no install here (test_engine_updates)
        stub._models_seen = lambda: hub_module.Hub._models_seen(stub)
        stub._retire = lambda engine, remembered: hub_module.Hub._retire(stub, engine, remembered)
        stub.models_view = lambda: hub_module.Hub.models_view(stub)
        return stub, published, moved

    def test_a_new_model_is_announced_once(self):
        with tempfile.TemporaryDirectory() as where:
            seen = Path(where) / "seen.json"
            seen.write_text(json.dumps({"codex": {"gpt-5.6-sol": {}, "gpt-5.5": {}}}), encoding="utf-8")
            stub, published, _ = self.stub(seen, {}, model_list.codex_models(CODEX))
            hub_module.Hub._read_models(stub, "codex")
            hub_module.Hub._read_models(stub, "codex")
        notes = [k["message"] for kind, k in published if kind == "note"]
        self.assertEqual(notes, ["نزل نموذج جديد على كوديكس: GPT-6 Astra"])

    def test_a_restart_opens_on_the_last_list_not_the_hand_written_one(self):
        
        rows = model_list.codex_models(CODEX)
        with tempfile.TemporaryDirectory() as where:
            seen = Path(where) / "seen.json"
            stub, _, _ = self.stub(seen, {}, rows)
            hub_module.Hub._read_models(stub, "codex")                         # this run: read and kept
            after, _, _ = self.stub(seen, {}, rows)                            # the next run, before any read
            hub_module.Hub._load_models_last(after)
            self.assertEqual([r["value"] for r in after.model_lists["codex"]], [r["value"] for r in rows])
            fresh = [{"value": "gpt-7", "label": "GPT-7"}]
            after.model_lists["codex"] = fresh                                 # an engine read first wins
            hub_module.Hub._load_models_last(after)
            self.assertIs(after.model_lists["codex"], fresh)

    def test_no_list_kept_is_no_list_not_a_crash(self):
        with tempfile.TemporaryDirectory() as where:
            stub, _, _ = self.stub(Path(where) / "seen.json", {}, [])
            hub_module.Hub._load_models_last(stub)
            stub._models_last_path().write_text("[1, 2]", encoding="utf-8")
            hub_module.Hub._load_models_last(stub)
        self.assertEqual(stub.model_lists, {})

    def test_a_minion_on_a_retired_model_moves_even_after_the_engine_drops_it(self):
        rows = model_list.codex_models(CODEX)
        with tempfile.TemporaryDirectory() as where:
            seen = Path(where) / "seen.json"
            minion = SimpleNamespace(model="gpt-5.5", name="ألفا")
            stub, published, moved = self.stub(seen, {"fixture-minion": minion}, rows)
            real = model_list.due
            model_list.due = lambda remembered, model, now=None: real(remembered, model, now=1792004401)
            try:
                hub_module.Hub._read_models(stub, "codex")                     # the engine still lists it
                stub._models_reader = lambda engine: (lambda: [r for r in rows if r["value"] != "gpt-5.5"])
                hub_module.Hub._read_models(stub, "codex")                     # and then it does not
            finally:
                model_list.due = real
        self.assertEqual(moved, [("fixture-minion", "gpt-5.6-sol")] * 2)
        self.assertIn("GPT-5.5 وقف، فـألفا انتقل لحاله لـGPT-5.6 Sol",
                      [k["message"] for kind, k in published if kind == "note"])


if __name__ == "__main__":
    unittest.main()
