"""Where the menu and the notebook sit: only a layout the panel can draw is kept."""
import unittest
from unittest.mock import patch

import preferences


class LayoutPlaces(unittest.TestCase):
    def test_every_drawable_layout_is_kept(self):
        for menu in ("left", "right"):
            for book in ("left", "center", "right"):
                if menu != book:
                    self.assertEqual(preferences.layout_check({"menu": menu, "book": book}), {"menu": menu, "book": book})

    def test_what_cannot_be_drawn_is_refused(self):
        for bad in ({"menu": "center", "book": "right"}, {"menu": "left", "book": "left"},
                    {"menu": "left"}, {"menu": "left", "book": "right", "extra": 1}, ["left", "right"], None,
                    {"menu": "left", "book": "top"}):
            self.assertIsNone(preferences.layout_check(bad))

    def test_saving_a_bad_one_writes_nothing(self):
        with patch("settings.remember") as remember:
            with self.assertRaises(preferences.PreferenceError):
                preferences.layout_save({"menu": "center", "book": "left"})
        remember.assert_not_called()

    def test_saving_writes_ui_layout(self):
        with patch("settings.remember") as remember:
            preferences.layout_save({"menu": "right", "book": "center"})
        remember.assert_called_once_with("ui", "layout", {"menu": "right", "book": "center"})

    def test_nothing_saved_is_todays_layout(self):
        with patch("settings.section", return_value={}):
            self.assertEqual(preferences.layout_get(), {"menu": "left", "book": "right"})


if __name__ == "__main__":
    unittest.main()
