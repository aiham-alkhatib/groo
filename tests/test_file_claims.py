"""The file claims -- which seat is editing which file in the turn it runs."""
import os
import tempfile
import threading
import time
import unittest

import file_claims
from file_claims import Claims


class Keys(unittest.TestCase):
    def test_a_relative_path_is_the_same_file_as_its_absolute_one(self):
        home = tempfile.mkdtemp()
        self.assertEqual(file_claims.key(os.path.join(home, "plan.md")), file_claims.key("plan.md", home))

    @unittest.skipUnless(os.name == "nt", "case is folded only where the file system ignores it")
    def test_case_does_not_make_two_files_on_windows(self):
        home = tempfile.mkdtemp()
        self.assertEqual(file_claims.key("Plan.md", home), file_claims.key("plan.md", home))

    def test_a_card_gets_the_name_and_never_the_folder(self):
        self.assertEqual("plan.md", file_claims.name(r"C:\Users\someone\vault\plan.md"))
        self.assertEqual("plan.md", file_claims.name("/home/someone/vault/plan.md"))


class Claiming(unittest.TestCase):
    def setUp(self):
        self.claims = Claims()
        self.f = file_claims.key("plan.md", tempfile.mkdtemp())

    def test_a_free_file_is_taken(self):
        self.assertIsNone(self.claims.claim("a", self.f))
        self.assertEqual([self.f], self.claims.held("a"))

    def test_a_seat_editing_its_own_file_again_is_no_conflict(self):
        self.claims.claim("a", self.f)
        self.assertIsNone(self.claims.claim("a", self.f))

    def test_a_file_another_seat_holds_says_who_and_is_not_taken(self):
        self.claims.claim("a", self.f)
        self.assertEqual("a", self.claims.claim("a@2", self.f))
        self.assertEqual([], self.claims.held("a@2"))

    def test_between_two_minions_too(self):
        self.claims.claim("a", self.f)
        self.assertEqual("a", self.claims.claim("b", self.f))

    def test_another_file_passes(self):
        self.claims.claim("a", self.f)
        self.assertIsNone(self.claims.claim("a@2", self.f + "x"))

    def test_its_turn_ending_frees_the_file(self):
        self.claims.claim("a", self.f)
        self.assertEqual([self.f], self.claims.release("a"))
        self.assertIsNone(self.claims.claim("a@2", self.f))

    def test_continue_holds_it_beside_the_other(self):
        self.claims.claim("a", self.f)
        self.claims.take("b", self.f)
        self.assertEqual("a", self.claims.holder("c", self.f), "the first to claim it is the one named")
        self.claims.release("a")
        self.assertEqual("b", self.claims.holder("c", self.f))

    def test_two_asking_at_once_are_never_both_told_it_is_free(self):
        for _ in range(50):
            claims, go, got = Claims(), threading.Barrier(2), []

            def ask(seat):
                go.wait()
                got.append(claims.claim(seat, self.f))
            threads = [threading.Thread(target=ask, args=(s,)) for s in ("a", "b")]
            [t.start() for t in threads]
            [t.join() for t in threads]
            self.assertEqual(1, got.count(None))


class Waiting(unittest.TestCase):
    def setUp(self):
        self.claims = Claims()
        self.f = file_claims.key("plan.md", tempfile.mkdtemp())

    def test_wait_takes_it_once_the_other_turn_ends(self):
        self.claims.claim("a", self.f)
        threading.Timer(0.1, self.claims.release, args=("a",)).start()
        start = time.monotonic()
        self.assertTrue(self.claims.wait_free("b", self.f, 5))
        self.assertLess(time.monotonic() - start, 2, "woken by the release, not by the timeout")
        self.assertEqual([self.f], self.claims.held("b"))

    def test_the_time_running_out_takes_nothing(self):
        self.claims.claim("a", self.f)
        self.assertFalse(self.claims.wait_free("b", self.f, 0.05))
        self.assertEqual([], self.claims.held("b"))

    def test_a_free_file_is_no_wait(self):
        self.assertTrue(self.claims.wait_free("b", self.f, 0))


if __name__ == "__main__":
    unittest.main()
