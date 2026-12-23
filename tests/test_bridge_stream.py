"""Real local pipe pressure, no provider, credentials or network."""
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import bridge
from tests.test_bridge import a_minion


class PipeTests(unittest.TestCase):
    def run_fixture(self, code):
        session = bridge.MinionSession(a_minion())
        session.driver = SimpleNamespace(name='fixture', translate=lambda event, _: [event])
        result, errors = [], []
        def collect():
            try:
                result.extend(session.stream('fixture'))
            except Exception as exc:
                errors.append(exc)
        with patch.object(session, '_take_warm', return_value=None), patch.object(session, '_command', return_value=[sys.executable, '-u', '-c', code]):
            worker = threading.Thread(target=collect, daemon=True)
            worker.start()
            worker.join(3)
            finished = not worker.is_alive()
            if not finished:
                session.stop()
                worker.join(4)
            self.assertFalse(worker.is_alive(), 'Fixture worker did not clean up')
        self.assertTrue(finished, 'stderr pressure blocked the stdout stream')
        return result, errors

    def test_large_stderr_does_not_block_response(self):
        result, errors = self.run_fixture("import sys; sys.stderr.write('x'*262144); sys.stderr.flush(); print('{\"kind\":\"text\",\"text\":\"done\"}', flush=True)")
        self.assertEqual([], errors)
        self.assertEqual([{'kind': 'text', 'text': 'done'}], result)

    def test_failure_keeps_bounded_error_tail(self):
        result, errors = self.run_fixture("import sys; sys.stderr.write('x'*262144+'END_FIXTURE'); sys.stderr.flush(); sys.exit(2)")
        self.assertEqual([], result)
        self.assertEqual(1, len(errors))
        self.assertIsInstance(errors[0], bridge.BridgeError)
        self.assertTrue(str(errors[0]).endswith('END_FIXTURE'))
        self.assertLessEqual(len(str(errors[0])), 65536)


if __name__ == '__main__':
    unittest.main()
