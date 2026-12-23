"""Only the minion on screen is spoken; a reply the user was away for is read back on request."""
import ast
import queue
import threading
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic

ROOT = Path(__file__).resolve().parents[1]


def hub_with(player):
    tree = ast.parse((ROOT / 'hub.py').read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Hub')
    wanted = {'_deliver', '_on_screen', 'watch', 'read_aloud', 'publish', 'note_down', 'set_state',
              'known', 'seat',
              'set_flags', 'flags_of', 'one_word', 'page'}
    cls.body = [n for n in cls.body
                if (isinstance(n, ast.FunctionDef) and n.name in wanted) or isinstance(n, ast.Assign)]
    scope = dict(Any=Any, threading=threading, queue=queue, time=time, uuid=uuid, player=player, i18n=__import__('i18n'),
                 seat_of=__import__('conversations').seat_of,
                 SPEAKING='speaking', THINKING='thinking', IDLE='idle', LISTENING='listening',
                 runs=__import__('runs'), allowance=__import__('allowance'), plan_usage=__import__('plan_usage'))
    # The seat helpers are module functions the methods call, taken from hub.py as they are.
    seats = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {'seat_known', 'seat_minion'}]
    exec(compile(ast.fix_missing_locations(ast.Module(body=seats + [cls], type_ignores=[])), 'hub-under-test', 'exec'), scope)
    hub = scope['Hub']()
    hub.minions = {'a': SimpleNamespace(name='A'), 'b': SimpleNamespace(name='B')}
    hub.convos = __import__('conversations').Conversations(__import__('pathlib').Path(__import__('tempfile').mkdtemp()))
    hub._driver_of = lambda _: 'claude'
    hub._lock, hub._seq, hub._subscribers = threading.Lock(), 0, []
    hub.tasks = None
    hub.runs = __import__('runs').Runs()
    hub.flags = {}
    hub.voice_on = False
    hub.watching = None
    hub._voice_for = None
    hub._reading = False
    hub._read_cancel = threading.Event()
    hub.events = []
    hub.publish = lambda kind, **data: hub.events.append((kind, data))
    return hub


class DeliverTests(unittest.TestCase):
    def test_reply_for_a_minion_off_screen_is_not_voiced_or_waited_on(self):
        hub = hub_with(Mock())
        hub.watching = 'b'
        started = time.monotonic()
        hub._deliver('جواب طويل ' * 20, hub.minions['a'], 'a')
        self.assertLess(time.monotonic() - started, 0.2)
        self.assertEqual([], hub.events)

    def test_minion_on_screen_still_gets_its_reading_pause(self):
        hub = hub_with(Mock())
        hub.watching = 'a'
        hub.set_state('thinking', 'a')                 # the turn is running
        hub._deliver('قصير', hub.minions['a'], 'a')
        # Speaking is added to working, not put in its place.
        self.assertTrue(hub.events[1][1]['speaking'])
        self.assertTrue(hub.events[1][1]['working'])
        # and the speaking stops after it, while the turn goes on working
        self.assertFalse(hub.events[-1][1]['speaking'])
        self.assertTrue(hub.events[-1][1]['working'])


class WatchTests(unittest.TestCase):
    def test_leaving_the_speaking_minion_stops_its_voice(self):
        player = Mock()
        hub = hub_with(player)
        hub._voice_for = 'a'
        hub.watch('b')
        player.stop.assert_called_once()
        self.assertEqual('b', hub.watching)

    def test_staying_on_the_speaking_minion_keeps_it(self):
        player = Mock()
        hub = hub_with(player)
        hub._voice_for = 'a'
        hub.watch('a')
        player.stop.assert_not_called()

    def test_unknown_minion_is_refused(self):
        with self.assertRaises(ValueError):
            hub_with(Mock()).watch('nobody')


class ReadAloudTests(unittest.TestCase):
    def setUp(self):
        self.hub = hub_with(Mock())
        self.hub._read = Mock()
        self.reply = self.hub.note_down('a', 'a', 'جواب')
        self.mine = self.hub.note_down('a', 'you', 'سؤال')

    def test_reads_the_minions_reply(self):
        self.assertTrue(self.hub.read_aloud('a', self.reply['id'])['ok'])

    def test_reading_one_off_screen_brings_it_on_screen(self):
        # Two conversations side by side: in the one without the voice.
        self.hub.watching = 'b'
        self.hub.read_aloud('a', self.reply['id'])
        self.assertEqual('a', self.hub.watching)

    def test_refuses_their_own_line_another_minions_id_and_a_busy_speaker(self):
        with self.assertRaises(ValueError):
            self.hub.read_aloud('a', self.mine['id'])
        with self.assertRaises(ValueError):
            self.hub.read_aloud('b', self.reply['id'])
        self.hub._voice_for = 'b'
        with self.assertRaises(ValueError):
            self.hub.read_aloud('a', self.reply['id'])


if __name__ == '__main__':
    unittest.main()
