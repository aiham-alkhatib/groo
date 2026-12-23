"""A minion's log on the calendar is an opt-in setting, off by default."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import calendar_source as cal
import today

CARD = "# ألفا\n- 2026-09-19 بنيت الأسئلة\n## خطة\n- 2026-09-20 القوائم المرنة\n"
DIARY_SECTION = "# ملاحظات\n- 2026-09-21 موعد الدائرة\n## 📈 سجلّ تطوّري\n- 2026-09-19 صرت مستشار\n"


class LogsTest(unittest.TestCase):
    def setUp(self) -> None:
        # The scan asks today.today(), which asks a server for the date once a run (the vault's rule
        # about the terminal's clock). A test does not reach out: the machine's own date is enough to
        # sort these lines (measured -- this was the suite's one call to the internet).
        offline = patch.object(today, "_from_server", lambda: None)
        offline.start()
        self.addCleanup(offline.stop)
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "ألفا — مينيون بناء المواقع.md").write_text(CARD, encoding="utf-8")
        (self.dir / "plan.md").write_text(DIARY_SECTION, encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def titles(self, show):
        conf = {**cal.DEFAULTS, "show_logs": show}
        out = []
        for path in sorted(self.dir.iterdir()):
            out += [e["title"] for e in cal._scan(path, "plan", conf, who="alpha", rel=path.name)[0]]
        return sorted(out)

    def test_the_product_shows_plans_only(self) -> None:
        self.assertEqual(self.titles(False), ["موعد الدائرة"])

    def test_their_setting_shows_the_logs_too(self) -> None:
        self.assertEqual(self.titles(True), sorted(["بنيت الأسئلة", "القوائم المرنة", "موعد الدائرة", "صرت مستشار"]))

    def test_off_is_the_default(self) -> None:
        self.assertFalse(cal.DEFAULTS["show_logs"])


if __name__ == "__main__":
    unittest.main()
