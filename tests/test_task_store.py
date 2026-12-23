import ast
import queue
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from task_store import TaskStore
from tests.lang_fixture import in_arabic  # noqa: E402

setUpModule = in_arabic


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'tasks.sqlite'
        self.store = TaskStore(self.path, limit=3)

    def tearDown(self):
        for worker in threading.enumerate():
            if worker.name == 'turn-a':
                worker.join(4)
                self.assertFalse(worker.is_alive(), 'Test worker did not stop')
        self.store.close()
        self.tmp.cleanup()

    def test_an_ended_eye_conversation_leaves_no_copy_of_its_words_in_the_journal(self):
        """The eye's task carried the question, the answer and the marks' labels -- and kept
        them after the conversation ended. Scrubbed by conversation, finished or not; other tasks kept."""
        mine, _ = self.store.create('a', 'what is on my screen', 'k1')
        self.store.update(mine['id'], talk='e1')
        self.store.update(mine['id'], state='completed', result='a private answer',
                          envelope={'annotations': [{'label': 'invoice 4711'}]})
        other, _ = self.store.create('a', 'another conversation', 'k2')
        self.store.update(other['id'], talk='e2', result='kept')
        self.assertEqual(self.store.scrub_talks(['e1']), 1)
        got = self.store.get(mine['id'])
        self.assertEqual((got['prompt'], got['result'], got['state'], got['scrubbed']), ('', '', 'completed', True))
        self.assertNotIn('envelope', got)
        raw = self.path.read_bytes() if self.path.exists() else b''
        self.store.db.execute('VACUUM')
        self.assertNotIn(b'invoice 4711', self.path.read_bytes(), 'the label is still in the file')
        self.assertEqual(self.store.get(other['id'])['result'], 'kept')
        self.assertEqual(self.store.scrub_talks(['e1']), 0, 'scrubbed twice')
        self.assertEqual(self.store.scrub_talks([]), 0)

    def test_retry_and_role_separation(self):
        first, made = self.store.create('a', 'hello', 'key')
        retry, made_again = self.store.create('a', 'hello', 'key')
        other, _ = self.store.create('b', 'hello', 'key')
        self.assertTrue(made)
        self.assertFalse(made_again)
        self.assertEqual(first['id'], retry['id'])
        self.assertNotEqual(first['id'], other['id'])
        self.assertEqual([first], self.store.list('a'))
        with self.assertRaises(ValueError):
            self.store.create('a', 'changed', 'key')

    def test_restart_never_replays(self):
        task, _ = self.store.create('a', 'hello')
        self.store.update(task['id'], state='running')
        self.store.close()
        self.store = TaskStore(self.path)
        self.assertEqual('running', self.store.get(task['id'])['state'])
        self.store.recover()
        self.assertEqual('interrupted', self.store.get(task['id'])['state'])

    def test_terminal_and_bound(self):
        for i in range(9):
            task, _ = self.store.create('a', str(i))
            self.store.update(task['id'], state='completed')
            self.store.update(task['id'], state='running')
        self.assertEqual(3, len(self.store.list('a')))
        self.assertTrue(all(t['state'] == 'completed' for t in self.store.list('a')))

    def test_guidance_once_and_only_after_success(self):
        task, _ = self.store.create('a', 'hello')
        first = self.store.guide(task['id'], 'a', 'do next', 'g1')
        self.assertEqual(first, self.store.guide(task['id'], 'a', 'do next', 'g1'))
        with self.assertRaises(ValueError):
            self.store.guide(task['id'], 'b', 'wrong role', 'g2')
        self.assertEqual([], self.store.claim_guidance(task['id']))
        self.store.update(task['id'], state='completed')
        self.assertEqual(1, len(self.store.claim_guidance(task['id'])))
        self.assertEqual([], self.store.claim_guidance(task['id']))

    def test_guidance_survives_cancellation_without_execution(self):
        task, _ = self.store.create('a', 'hello')
        self.store.guide(task['id'], 'a', 'do next', 'g1')
        self.store.update(task['id'], state='cancelled')
        self.assertEqual([], self.store.claim_guidance(task['id']))
        self.assertEqual('pending', self.store.get(task['id'])['guidance'][0]['state'])

    def test_guidance_capacity_rejects_instead_of_truncating(self):
        task, _ = self.store.create('a', 'hello')
        self.store.guide(task['id'], 'a', 'x' * 8000, 'g1')
        with self.assertRaises(ValueError):
            self.store.guide(task['id'], 'a', 'y' * 5000, 'g2')
        self.assertEqual(8000, len(self.store.get(task['id'])['guidance'][0]['text']))


def isolated_hub_class():
    # Execute the real methods, without importing hub's singleton or credentials.
    tree = ast.parse((ROOT / 'hub.py').read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Hub')
    methods = {'ask', 'add_guidance', 'answer', '_tracked_turn', '_turn', 'publish', 'stop_turn',
               'cancel_task', 'decide', 'interrupt', 'note_down', '_on_screen', 'set_state',
               'set_flags', 'flags_of', 'one_word', '_settle', '_end_run', '_take_turn', 'turn_of',
               'answer_questions', 'runs_now', 'page', '_read',
               'cancel_guidance', '_give_back', '_queued_note', '_sent_guidance',
               'take_back', 'ask_now', '_spent',
               '_admit', '_use_engine', '_done_with_engine',
               'known', 'seat',                              # seats
               'close_seat', '_close_if_asked', '_drop_session', '_working_on',
               '_siblings_for',
               'file_gate', '_file_conflict', 'answer_conflict', 'conflicts_waiting',
               'gate_task', '_gate_event',                        # the gate by seat
               '_for_screen',                                     # no path on screen
               '_setup_refusal',                                  # the card's ceiling at the turn
               '_stop_eye',                                       # a stop stops the eye too
               '_note_question',                                  # the question after the words
               '_keep_profile'}
    # Class-level assignments come too: the state-to-facts table is one of them, and a class with
    # its methods but not its tables is not the class under test.
    cls.body = [n for n in cls.body
                if (isinstance(n, ast.FunctionDef) and n.name in methods) or isinstance(n, ast.Assign)]
    scope = dict(Any=Any, threading=threading, queue=queue, time=time, uuid=uuid, i18n=__import__('i18n'), sys=sys,
                 seat_of=__import__('conversations').seat_of,
                 # and what a seat of its own is worked out with (hub.seat_minion)
                 dataclasses=__import__('dataclasses'), drivers=__import__('drivers'),
                 tool_views=__import__('tool_views'),
                 track_skills=__import__('track_skills'),   # a turn names its track
                 profile_memory=__import__('profile_memory'),   # a reply's remember lines
                 charts=__import__('charts'),   # a reply's chart line
                 model_choices=__import__('model_choices'), file_claims=__import__('file_claims'),
                 THINKING='thinking', IDLE='idle', SPEAKING='speaking', LISTENING='listening',
                 runs=__import__('runs'), carry_on=__import__('carry_on'), allowance=__import__('allowance'), plan_usage=__import__('plan_usage'), BridgeError=RuntimeError,
                 history=SimpleNamespace(mark=lambda *_: None),
                 player=SimpleNamespace(stop=lambda: None),
                 # Reading a reply out loud, up to the point where a speaker would be needed:
                 # nothing here is speakable, so the test sees the two events and no audio.
                 to_speech=lambda text, **kw: text,
                 looks_speakable=lambda _text: False,
                 tts_engine=SimpleNamespace(options=lambda: {'max_chars': 4000}))
    # The module-level helpers a turn calls (the suggestion line), taken from hub.py as they are.
    helpers = {'SUGGEST_OPEN', 'SUGGEST_CLOSE', 'SUGGEST_MAX', 'split_suggestion', '_before_suggestion',
               'ASK_OPEN', 'ASK_MAX', '_one_question', 'split_questions',
               'fit_suggestion', 'SUGGEST_ADVICE', 'SUGGEST_ABOUT_SELF', 'WRITING_EVERY',
               'RETRACTED', 'ASK_NOW_WAIT',
               'REFINE_OPEN', 'REFINE_MAX', 'REFINE_LONGEST', 'split_refinements',
               'CARRIED',   # a compaction's summary, handed to a fresh session
               '_marker', 'OLD_SUGGEST_OPEN', 'OLD_ASK_OPEN', 'OLD_REFINE_OPEN',
               'seat_known', 'seat_minion', 'SEAT_SETTINGS', 'closing_seats',            # seats
               'seat_siblings', 'siblings_line', 'SIBLINGS', 'SIBLING_ROW',
               'SIBLING_ASKED', 'SIBLING_FILES', 'SIBLING_MOST', 'SIBLINGS_GONE',
               'file_claims_of', 'file_conflicts', 'seat_by_session', 'release_files',
               'CONFLICT_WHO_OWN', 'CONFLICT_WHO_OTHER', 'CONFLICT_REASONS', 'STOPPED_EDIT',
               'told_about_made'}
    scope['json'] = __import__('json')
    scope['result_cards'] = __import__('result_cards')
    pure = [n for n in tree.body
            if (isinstance(n, ast.FunctionDef) and n.name in helpers)
            or (isinstance(n, ast.Assign) and any(getattr(t, 'id', None) in helpers
                                                  or any(getattr(e, 'id', None) in helpers for e in getattr(t, 'elts', []))
                                                  for t in n.targets))]
    scope['contextlib'] = __import__('contextlib')
    scope['engine_updates'] = __import__('engine_updates')
    scope['code_wall'] = __import__('code_wall')   # off in a test: its settings are the test's own
    exec(compile(ast.fix_missing_locations(ast.Module(body=pure + [cls], type_ignores=[])), 'hub-under-test', 'exec'), scope)
    hub_class = scope['Hub']
    # The engine lease a turn holds, as Hub.__init__ makes it. On this class, which is
    # made fresh for each hub a test builds, so nothing is shared between tests.
    hub_class._engine_use = threading.Condition()
    hub_class._engine_users = {engine: 0 for engine in hub_class.PLAN_ENGINES}
    hub_class._installing = set()
    return hub_class


class WorkerTests(unittest.TestCase):
    setUp = StoreTests.setUp
    tearDown = StoreTests.tearDown

    def make_hub(self):
        hub = isolated_hub_class()()
        hub.tasks = self.store
        hub._task_context = threading.local()
        hub._task_control = threading.RLock()
        hub.runs = __import__('runs').Runs()
        hub.limits = {}                     # Claude's allowance: nothing known, nothing stops (allowance.py)
        hub.plan = {}
        hub.refresh_plan = lambda *a, **k: None   # a test starts no engine to read a meter
        hub.flags = {}
        hub._voice_for = None
        hub._cancel = threading.Event()
        hub._read_cancel = threading.Event()
        hub._read_lock = threading.RLock()
        hub._reading = False
        hub._silence = lambda: None
        hub.watching = None
        hub._lock = threading.Lock()
        hub._seq = 0
        hub._subscribers = []
        hub.gate = SimpleNamespace(cancel=lambda **which: 0)   # the action gate: nothing waiting here
        hub.minions = {'a': SimpleNamespace(name='A', model='fake')}
        hub.sessions = {}
        hub.turn = None
        hub.pending = None
        hub._grants = {}
        hub._note_for = lambda _: ''
        hub.convos = __import__('conversations').Conversations(__import__('pathlib').Path(__import__('tempfile').mkdtemp()))
        hub._driver_of = lambda _: 'claude'
        hub._deliver = lambda *_: None
        hub._fit = lambda _m, session: session
        hub._remember = lambda *_: None
        hub._told_about_writes = lambda *_: None
        hub._answering = {}
        return hub

    def test_work_survives_voice_interrupt_and_retry(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()
        calls = []
        def stream(*args, **kwargs):
            calls.append(args)
            started.set()
            release.wait(3)
            yield {'kind': 'text', 'text': 'done'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'test', request_id='once')
        self.assertTrue(started.wait(2))
        hub.interrupt()
        self.assertEqual('running', self.store.get(task['id'])['state'])
        self.assertFalse(hub.runs.of('a').cancel.is_set())
        self.assertEqual(task['id'], hub.ask('a', 'test', request_id='once')['id'])
        # Not as guidance for its own run either: that ran the same words a second time after the turn
        # finished, and the count below only saw it when the second turn won the race.
        self.assertEqual([], self.store.get(task['id']).get('guidance', []))
        release.set()
        self.wait_done(task['id'])
        self.assertEqual(1, len(calls))
        self.assertEqual('completed', self.store.get(task['id'])['state'])

    def test_a_once_grant_goes_to_its_own_minions_next_turn_and_no_further(self):
        # "once" was one list every minion's turn read and nothing cleared, so a tool
        # given to Gamma for one retry stayed open to the whole family until the panel restarted.
        hub = self.make_hub()
        hub._grants = {'a': ['Read'], 'b': ['Glob']}
        given = []
        def stream(prompt, note, grants, **kwargs):
            given.append(list(grants))
            yield {'kind': 'text', 'text': 'done'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        for n in range(2):
            self.wait_done(hub.ask('a', f'turn {n}', request_id=f'grant-{n}')['id'])
        self.assertEqual([['Read'], []], given)
        self.assertEqual({'b': ['Glob']}, hub._grants)     # another minion's grant is not touched

    def test_words_for_a_run_whose_task_is_over_start_the_next_turn(self):
        # Gamma: a permission granted while the turn that asked was ending. decide() marked
        # the task "continued" and asked; the run was still registered as running, so the words went
        # to it as guidance, which a finished task refuses -- and nothing started. Stuck on thinking.
        hub = self.make_hub()
        ending, _ = self.store.create('a', 'the turn that asked')
        self.store.update(ending['id'], state='continued')
        worker = hub.runs.worker('a')
        worker.acquire()                                   # the ending turn still holds the minion
        hub.runs.start('a', ending['id'])
        said = []
        def stream(prompt, note, grants, **kwargs):
            said.append(prompt)
            yield {'kind': 'text', 'text': 'carried on'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'Permission given. Carry on.')
        self.assertNotEqual(ending['id'], task['id'])      # a turn of its own, not lost guidance
        hub.runs.finish('a', ending['id'], 'completed')
        worker.release()                                   # the old turn lets go; the new one runs
        self.wait_done(task['id'])
        self.assertEqual('completed', self.store.get(task['id'])['state'])
        self.assertTrue(any('Carry on' in p for p in said))

    def writing_of(self, hub, parts, every):
        # What the notebook is handed while a reply is being written.
        type(hub)._turn.__globals__['WRITING_EVERY'] = every
        hub.voice_on = False
        seen = queue.Queue()
        hub._subscribers.append(seen)
        def stream(*args, **kwargs):
            for part in parts:
                yield {'kind': 'partial', 'text': part}
            yield {'kind': 'text', 'text': ''.join(parts)}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'test', request_id='writing')
        self.wait_done(task['id'])
        events = []
        while not seen.empty():
            events.append(seen.get())
        return events

    def test_the_notebook_gets_the_reply_while_it_is_written_then_the_whole(self):
        events = self.writing_of(self.make_hub(), ['مرح', 'با', '\n[[اقتراح: كم', 'مّل]]'], every=0)
        writing = [e['text'] for e in events if e['type'] == 'writing']
        self.assertEqual(['مرح', 'مرحبا', 'مرحبا', 'مرحبا'], writing)   # the marker never shows
        said = [e for e in events if e['type'] == 'said' and e.get('who') == 'a']
        self.assertEqual(['مرحبا'], [e['text'] for e in said])
        self.assertLess(events.index(next(e for e in events if e['type'] == 'writing')), events.index(said[0]))

    def test_words_arriving_together_are_one_redraw(self):
        events = self.writing_of(self.make_hub(), ['و'] * 50, every=60)
        self.assertEqual(1, sum(e['type'] == 'writing' for e in events))

    def wait_done(self, task_id):
        end = time.monotonic() + 3
        while time.monotonic() < end and self.store.get(task_id)['state'] in {'queued', 'running'}:
            time.sleep(.01)
        for worker in threading.enumerate():
            if worker.name == 'turn-a':
                worker.join(4)
                self.assertFalse(worker.is_alive())

    def test_cancel_and_failed_turn_are_not_completed(self):
        for cancel in (True, False):
            hub = self.make_hub()
            started, release = threading.Event(), threading.Event()
            def stream(*args, **kwargs):
                started.set()
                release.wait(3)
                if not cancel:
                    raise RuntimeError('fake failure')
                yield {'kind': 'text', 'text': 'must not deliver'}
            hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
            task = hub.ask('a', 'test')
            self.assertTrue(started.wait(2))
            if cancel:
                hub.stop_turn('a')
            release.set()
            self.wait_done(task['id'])
            self.assertEqual('cancelled' if cancel else 'failed', self.store.get(task['id'])['state'])

    def test_stopped_process_error_is_cancellation(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()
        def stream(*args, **kwargs):
            started.set()
            release.wait(3)
            raise RuntimeError('process terminated after stop')
            yield
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'test')
        self.assertTrue(started.wait(2))
        self.store.guide(task['id'], 'a', 'never reached the run', 'cancel-guide')
        hub.stop_turn('a')
        release.set()
        self.wait_done(task['id'])
        held = self.store.get(task['id'])
        self.assertEqual('cancelled', held['state'])
        # The words are kept in the journal, and closed off: a stop stops the turn AND what was
        # queued behind it, rather than starting a second turn nobody asked for.
        self.assertEqual('cancelled', held['guidance'][0]['state'])
        self.assertFalse(hub.runs.worker('a').locked())

    def test_timing_failure_releases_worker_lock(self):
        hub = self.make_hub()
        hub.voice_on = False
        hub._voice_backend = 'fixture'
        def broken_close():
            raise RuntimeError('timing write failed')
        hub.turn = SimpleNamespace(mark=lambda *_: None, note=lambda **_: None, close=broken_close)
        hub.session_for = lambda _: SimpleNamespace(stream=lambda *_, **__: iter(()), minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'test')
        self.wait_done(task['id'])
        self.assertFalse(hub.runs.worker('a').locked())
        self.assertFalse(hub.runs.working('a'))
        self.assertIsNone(hub.turn)

    def test_queued_cancel_does_not_stop_active_worker(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()
        messages = []
        def stream(text, *args, **kwargs):
            messages.append(text)
            started.set()
            release.wait(3)
            yield {'kind': 'text', 'text': 'done'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        active = hub.ask('a', 'active')
        self.assertTrue(started.wait(2))
        # Words sent while it works join the run instead of opening a second one, and the run
        # they join is the one that is going -- so the same task comes back.
        joined = hub.ask('a', 'while it works')
        self.assertEqual(active['id'], joined['id'])
        with self.assertRaises(ValueError):
            hub.cancel_task('another-role', active['id'])
        self.assertFalse(hub.runs.of('a').cancel.is_set())
        release.set()
        self.wait_done(active['id'])
        # One turn for the first message, one for the words that joined it -- never a cancel.
        self.assertEqual(['active'], messages[:1])
        guidance = self.store.get(active['id'])['guidance'][0]
        self.wait_done(guidance['task_id'])
        self.assertEqual(2, len(messages))
        self.assertIn('while it works', messages[1])

    def test_status_while_worker_runs_is_bounded_and_does_not_restart(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()
        calls = []
        def stream(*args, **kwargs):
            calls.append(args)
            started.set()
            release.wait(3)
            yield {'kind': 'text', 'text': 'done'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'private prompt')
        try:
            self.assertTrue(started.wait(2))
            self.store.update(task['id'], result='x' * 1000, detail='y' * 300)
            with self.assertRaises(ValueError):
                self.store.status(task['id'], 'another-role')
            status = self.store.status(task['id'], 'a')
            self.assertEqual('running', status['state'])
            self.assertNotIn('prompt', status)
            self.assertEqual(600, len(status['result_excerpt']))
            self.assertEqual(240, len(status['detail']))
            self.assertTrue(status['excerpt_truncated'])
            self.assertEqual(1, len(calls))
        finally:
            release.set()
            self.wait_done(task['id'])
        self.assertEqual('completed', self.store.status(task['id'], 'a')['state'])

    def test_guidance_reaches_next_turn_once(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()
        messages = []
        def stream(text, *args, **kwargs):
            messages.append(text)
            if len(messages) == 1:
                started.set()
                release.wait(3)
            yield {'kind': 'text', 'text': 'finished'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'original')
        self.assertTrue(started.wait(2))
        self.store.guide(task['id'], 'a', 'keep the buttons clear', 'guide-once')
        self.store.guide(task['id'], 'a', 'keep the buttons clear', 'guide-once')
        release.set()
        self.wait_done(task['id'])
        guidance = self.store.get(task['id'])['guidance'][0]
        self.assertEqual('queued', guidance['state'])
        self.wait_done(guidance['task_id'])
        self.assertEqual(2, len(messages))
        self.assertIn('keep the buttons clear', messages[1])
        self.assertEqual('completed', self.store.get(guidance['task_id'])['state'])

    def running_with_guidance(self):
        # A turn held open, and words sent into it while it runs.
        hub = self.make_hub()
        seen = queue.Queue()
        hub._subscribers.append(seen)
        started, release = threading.Event(), threading.Event()
        messages = []
        def stream(text, *args, **kwargs):
            messages.append(text)
            if len(messages) == 1:
                started.set()
                release.wait(3)
            yield {'kind': 'text', 'text': 'finished'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'original')
        self.assertTrue(started.wait(2))
        hub.ask('a', 'wait, the other file', request_id='g-late')
        guide = self.store.get(task['id'])['guidance'][0]
        return hub, seen, release, task, guide, messages

    @staticmethod
    def drained(seen):
        out = []
        while not seen.empty():
            out.append(seen.get())
        return out

    def test_a_waiting_message_taken_back_leaves_the_conversation_and_comes_back(self):
        hub, seen, release, task, guide, messages = self.running_with_guidance()
        line = next(n for n in hub.convos.active('a')['notes'] if n.get('guidance_id') == guide['id'])
        self.assertTrue(line['queued'])
        self.assertEqual({'ok': True, 'cancelled': 1}, hub.cancel_guidance('a', guide['id']))
        self.assertNotIn(line['id'], [n['id'] for n in hub.convos.active('a')['notes']])
        unsaid = [e for e in self.drained(seen) if e['type'] == 'unsaid']
        self.assertEqual([(line['id'], 'wait, the other file')], [(e['id'], e['text']) for e in unsaid])
        release.set()
        self.wait_done(task['id'])
        self.assertEqual(['original'], messages)              # it never reached the minion

    def test_a_message_that_already_went_cannot_be_taken_back(self):
        hub, seen, release, task, guide, messages = self.running_with_guidance()
        release.set()
        self.wait_done(task['id'])
        self.wait_done(self.store.get(task['id'])['guidance'][0]['task_id'])
        line = next(n for n in hub.convos.active('a')['notes'] if n.get('guidance_id') == guide['id'])
        self.assertFalse(line['queued'])
        self.assertIn(('sent', line['id']), [(e['type'], e.get('id')) for e in self.drained(seen)])
        self.assertEqual(0, hub.cancel_guidance('a', guide['id']).get('cancelled', 0))

    def test_words_go_straight_into_a_turn_that_can_take_them(self):
        # An engine with a line open takes them now: nothing is queued for after the
        # turn, so nothing is sent twice and there is nothing to take back.
        hub = self.make_hub()
        seen = queue.Queue()
        hub._subscribers.append(seen)
        started, release, steered = threading.Event(), threading.Event(), []
        def stream(text, *args, **kwargs):
            started.set()
            release.wait(3)
            yield {'kind': 'text', 'text': 'finished'}
        live = SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake',
                               steer=lambda words: steered.append(words) or True)
        hub.session_for = lambda _: live
        hub.sessions = {'a': live}
        task = hub.ask('a', 'original')
        self.assertTrue(started.wait(2))
        hub.ask('a', 'the other file too', request_id='g-now')
        release.set()
        self.wait_done(task['id'])
        self.assertEqual(['the other file too'], steered)
        self.assertEqual([], self.store.get(task['id']).get('guidance', []))   # nothing queued
        line = [n for n in hub.convos.active('a')['notes'] if n.get('text') == 'the other file too']
        self.assertEqual(1, len(line))
        self.assertFalse(line[0].get('queued'))
        self.assertTrue(line[0].get('steered'))

    def test_stopping_the_run_gives_the_waiting_words_back(self):
        # Stopped, the words it was holding were never sent: they must not stay looking sent.
        hub, seen, release, task, guide, messages = self.running_with_guidance()
        hub.stop_turn('a')
        release.set()
        self.wait_done(task['id'])
        self.assertEqual(['wait, the other file'],
                         [e['text'] for e in self.drained(seen) if e['type'] == 'unsaid'])
        self.assertFalse(any(n.get('guidance_id') for n in hub.convos.active('a')['notes']))

    def stoppable(self, hub):
        # A turn that runs until it is released or stopped, as a real one does.
        started, release, messages = threading.Event(), threading.Event(), []
        def stream(text, *args, cancel=None, **kwargs):
            messages.append(text)
            started.set()
            while not release.is_set() and not (cancel is not None and cancel.is_set()):
                time.sleep(0.01)
            yield {'kind': 'text', 'text': 'done'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        return started, release, messages

    def test_a_message_the_turn_has_taken_back_stops_it_and_is_named_next_time(self):
        hub = self.make_hub()
        seen = queue.Queue()
        hub._subscribers.append(seen)
        started, release, messages = self.stoppable(hub)
        task = hub.ask('a', 'delete the old folder')
        self.assertTrue(started.wait(2))
        line = next(n for n in hub.convos.active('a')['notes'] if n.get('text') == 'delete the old folder')
        self.assertEqual({'ok': True}, hub.take_back('a', line['id']))
        self.wait_done(task['id'])
        self.assertEqual('cancelled', self.store.get(task['id'])['state'])
        self.assertNotIn(line['id'], [n['id'] for n in hub.convos.active('a')['notes']])
        self.assertIn(('unsaid', 'delete the old folder'),
                      [(e['type'], e.get('text')) for e in self.drained(seen)])
        release.set()
        again = hub.ask('a', 'just list it')
        self.wait_done(again['id'])
        self.assertTrue(messages[1].startswith('[') and 'delete the old folder' in messages[1])
        self.assertTrue(messages[1].endswith('just list it'))
        third = hub.ask('a', 'thanks')
        self.wait_done(third['id'])
        self.assertEqual('thanks', messages[2])          # said once, not every turn after

    def test_a_finished_turn_cannot_be_taken_back(self):
        hub = self.make_hub()
        started, release, messages = self.stoppable(hub)
        release.set()
        task = hub.ask('a', 'hello')
        self.wait_done(task['id'])
        line = next(n for n in hub.convos.active('a')['notes'] if n.get('text') == 'hello')
        self.assertFalse(hub.take_back('a', line['id'])['ok'])

    def test_ask_now_stops_the_turn_and_sends_the_words(self):
        hub = self.make_hub()
        started, release, messages = self.stoppable(hub)
        task = hub.ask('a', 'rewrite the whole page')
        self.assertTrue(started.wait(2))
        now = hub.ask_now('a', 'no -- only the header')
        release.set()                                    # the new turn finishes on its own
        self.wait_done(now['id'])
        self.assertEqual('cancelled', self.store.get(task['id'])['state'])
        self.assertEqual(['rewrite the whole page', 'no -- only the header'], messages)
        self.assertNotEqual(task['id'], now['id'])

    def test_stop_turn_cancels_guidance_and_prevents_followup(self):
        hub = self.make_hub()
        started, release = threading.Event(), threading.Event()
        messages = []
        def stream(text, *args, **kwargs):
            messages.append(text)
            started.set()
            release.wait(3)
            yield {'kind': 'text', 'text': 'stopped mid-way'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        task = hub.ask('a', 'first message')
        self.assertTrue(started.wait(2))
        self.store.guide(task['id'], 'a', 'mistaken extra guidance', 'guide-cancel-test')
        hub.stop_turn('a')
        release.set()
        self.wait_done(task['id'])
        self.assertEqual('cancelled', self.store.get(task['id'])['state'])
        guides = self.store.get(task['id'])['guidance']
        self.assertEqual('cancelled', guides[0]['state'])
        self.assertEqual(1, len(messages))


class RestorePointTests(unittest.TestCase):
    """The vault's commit before a turn hung 20 s and came first -- the answer showed
    nothing (no line, no state, no ball), and then the turn died of the timeout."""
    setUp = StoreTests.setUp
    tearDown = StoreTests.tearDown
    make_hub = WorkerTests.make_hub
    wait_done = WorkerTests.wait_done

    def test_their_line_and_the_working_state_come_before_the_commit_and_a_hung_one_ends_nothing(self):
        import subprocess
        from unittest.mock import patch
        hub = self.make_hub()
        hub._point = 'older'
        seen = []
        publish = hub.publish
        hub.publish = lambda kind, **data: (seen.append(kind), publish(kind, **data))[1]
        flags = hub.set_flags
        hub.set_flags = lambda *a, **k: (seen.append('working') if k.get('working') else None, flags(*a, **k))[1]

        def hung(label, where=None):
            seen.append('commit')
            raise subprocess.TimeoutExpired(['git', 'commit'], 20)

        def stream(*args, **kwargs):
            seen.append('engine')
            yield {'kind': 'text', 'text': 'done'}
        hub.session_for = lambda _: SimpleNamespace(stream=stream, minion=SimpleNamespace(id='a'), session_id='fake')
        # The isolated class's history is its scope's, not the module's (isolated_hub_class).
        with patch.dict(type(hub)._turn.__globals__, history=SimpleNamespace(mark=hung)), patch('sys.stderr'):
            task = hub.ask('a', 'go', request_id='hung-commit')
            self.wait_done(task['id'])
        self.assertLess(seen.index('said'), seen.index('commit'))
        self.assertLess(seen.index('working'), seen.index('commit'))
        self.assertIn('engine', seen)
        self.assertEqual('completed', self.store.get(task['id'])['state'])
        self.assertEqual('', hub._point)    # never the older point: that would take back more than this turn


if __name__ == '__main__':
    unittest.main()
