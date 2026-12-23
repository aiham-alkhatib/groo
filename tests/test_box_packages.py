"""Which wheel a pin takes: pure first, and never a free-threaded build (numpy was pinned as
cp314t, which this interpreter does not load)."""
import sys
import unittest

import box_packages


class BestWheel(unittest.TestCase):
    tag = f"cp{sys.version_info.major}{sys.version_info.minor}"

    def test_free_threaded_build_is_never_taken(self):
        files = [{"filename": f"numpy-2.5.3-{self.tag}-{self.tag}t-win_amd64.whl"},
                 {"filename": f"numpy-2.5.3-{self.tag}-{self.tag}-win_amd64.whl"}]
        self.assertEqual(box_packages._best_wheel(files)["filename"], files[1]["filename"])
        self.assertIsNone(box_packages._best_wheel(files[:1]))

    def test_pure_wheel_first(self):
        files = [{"filename": f"x-1-{self.tag}-{self.tag}-win_amd64.whl"}, {"filename": "x-1-py3-none-any.whl"}]
        self.assertEqual(box_packages._best_wheel(files)["filename"], "x-1-py3-none-any.whl")


if __name__ == "__main__":
    unittest.main()
