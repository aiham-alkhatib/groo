"""Public eye routes are authenticated and carry no desktop action service."""
import http.client
import json
import unittest
from unittest import mock
from pathlib import Path
import routes_programmers
import routes_eye
import server
from hub import hub

class PublicEyeRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_server
        test_server.fixture_family(cls)
        cls.who = next(iter(hub.minions))
        cls.panel = server.Panel(port=8947, routes=routes_programmers.ROUTES)
        cls.panel.start()

    @classmethod
    def tearDownClass(cls):
        cls.panel.stop()

    def call(self, route, body, auth=True):
        conn = http.client.HTTPConnection('127.0.0.1', self.panel.port, timeout=10)
        headers = {'Content-Type': 'application/json', 'Origin': self.panel.origin}
        if auth: headers['X-Minion-Token'] = self.panel.token
        conn.request('POST', route, json.dumps({'minion': self.who, **body}), headers)
        response = conn.getresponse()
        status, raw = response.status, response.read()
        conn.close()
        return status, json.loads(raw)

    def test_text_reaches_the_eye_through_the_real_http_table(self):
        with mock.patch.object(hub, 'look', return_value=({'id': 'fictional-task'}, 'fictional-talk')) as look:
            status, data = self.call('/api/eye', {'text': 'fictional question'})
        self.assertEqual(status, 202)
        self.assertEqual(data['task']['id'], 'fictional-task')
        self.assertEqual(look.call_args.args[:2], (self.who, 'fictional question'))

    def test_bad_picture_never_reaches_the_engine(self):
        with mock.patch.object(hub, 'look') as look:
            status, _ = self.call('/api/eye', {'text': 'fictional question', 'picture': 'invalid'})
        self.assertEqual(status, 400)
        look.assert_not_called()

    def test_no_auth_does_not_start_a_turn(self):
        with mock.patch.object(hub, 'look') as look:
            status, _ = self.call('/api/eye', {'text': 'fictional question'}, auth=False)
        self.assertEqual(status, 401)
        look.assert_not_called()

    def test_desktop_work_commands_are_rejected(self):
        for act in ('work', 'offer', 'lead', 'click', 'type'):
            with self.subTest(act=act):
                status, data = self.call('/api/eye-talk', {'act': act})
                self.assertEqual(status, 409)
                self.assertFalse(data['ok'])

    def test_control_service_is_absent_from_the_export(self):
        root = Path(__file__).resolve().parent.parent
        for name in ('eye_control.py', 'eye_work.py', 'run_eye.py', 'desktop/eye-frame.js'):
            self.assertFalse((root/name).exists(), name)
