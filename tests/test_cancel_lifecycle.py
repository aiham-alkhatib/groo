"""Cancellation boundaries, without launching a provider or reading user data."""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bridge
import server
from tests.test_bridge import a_minion
from tests import test_server as server_tests
from tests import test_task_store as task_tests
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic


class LaunchTests(unittest.TestCase):
    def test_cancelled_before_launch_never_starts_process(self):
        session = bridge.MinionSession(a_minion())
        cancel = threading.Event()
        cancel.set()
        with patch.object(session, '_take_warm') as warm, patch.object(bridge.subprocess, 'Popen') as start:
            self.assertEqual([], list(session.stream('fixture', cancel=cancel)))
        warm.assert_not_called()
        start.assert_not_called()

    def test_cancel_during_launch_terminates_registered_process(self):
        session = bridge.MinionSession(a_minion())
        cancel = threading.Event()
        process = Mock(stdout=[], returncode=0)
        process.stderr.read.return_value = ''
        process.poll.return_value = None
        def launch(*args, **kwargs):
            cancel.set()
            return process
        with patch.object(session, '_take_warm', return_value=None), patch.object(session, '_command', return_value=['fixture']), patch.object(bridge.subprocess, 'Popen', side_effect=launch), patch.object(bridge.proctree, 'end') as end:
            self.assertEqual([], list(session.stream('fixture', cancel=cancel)))
        end.assert_called_once_with(process)
        self.assertIsNone(session._process)


class PermissionTests(unittest.TestCase):
    setUp = task_tests.StoreTests.setUp
    tearDown = task_tests.StoreTests.tearDown
    make_hub = task_tests.WorkerTests.make_hub

    def prepared(self):
        hub = self.make_hub()
        task, _ = self.store.create('a', 'fixture')
        self.store.update(task['id'], state='waiting_permission')
        hub.pending = dict(task_id=task['id'], minion='a', tool='fixture')
        hub.ask = Mock()
        return hub, task

    def test_cancel_prevents_late_permission_from_restarting(self):
        hub, task = self.prepared()
        hub.cancel_task('a', task['id'])
        self.assertFalse(hub.decide('once')['ok'])
        hub.ask.assert_not_called()
        self.assertEqual({}, hub._grants)

    def test_permission_that_won_is_not_cancelled_as_a_different_task(self):
        hub, task = self.prepared()
        self.assertTrue(hub.decide('once')['ok'])
        self.assertEqual('continued', hub.cancel_task('a', task['id'])['state'])
        self.assertIsNone(hub.runs.of('a'))          # nothing of this minion's was stopped
        hub.ask.assert_called_once()


class CancelRouteTests(unittest.TestCase):
    # Share only server plumbing, not its complete test suite.
    setUpClass = classmethod(server_tests.PanelTest.setUpClass.__func__)
    tearDownClass = classmethod(server_tests.PanelTest.tearDownClass.__func__)
    call = server_tests.PanelTest.call
    sit = server_tests.PanelTest.sit
    seated = server_tests.PanelTest.seated
    writing = server_tests.PanelTest.writing

    def test_status_requires_auth_and_passes_selected_role(self):
        with patch.object(server.hub.tasks, 'status', return_value={'state': 'running'}) as status:
            self.assertEqual(401, self.call('GET', '/api/task-status?minion=fixture-a&task_id=fixture')[0])
            status.assert_not_called()
            self.assertEqual(200, self.call('GET', '/api/task-status?minion=fixture-a&task_id=fixture', headers=self.seated())[0])
        status.assert_called_once_with('fixture', 'fixture-a')

    def test_cancel_requires_origin_before_calling_hub(self):
        with patch.object(server.hub, 'cancel_task') as cancel:
            self.assertEqual(401, self.call('POST', '/api/task-cancel', body='{}', headers=self.seated())[0])
        cancel.assert_not_called()

    def test_cancel_passes_selected_role_and_reports_missing_task(self):
        with patch.object(server.hub, 'cancel_task', side_effect=ValueError('fixture missing')) as cancel:
            response = self.call('POST', '/api/task-cancel', body='{"minion":"fixture-a","task_id":"fixture"}', headers=self.writing())
        self.assertEqual(409, response[0])
        cancel.assert_called_once_with('fixture-a', 'fixture')


if __name__ == '__main__':
    unittest.main()
