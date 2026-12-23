"""Bounded local task journal. No providers, files or worker execution here."""
import json
import sqlite3
import threading
import time
import uuid

import i18n

TERMINAL = {'completed', 'failed', 'cancelled', 'interrupted', 'continued'}


class TaskStore:
    def __init__(self, path, limit=100):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.limit = limit
        self.db.execute('CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, minion TEXT, request TEXT, payload TEXT, UNIQUE(minion, request))')
        self.db.commit()

    def recover(self):
        # Only the process holding the app's singleton lock may call this.
        with self.lock, self.db:
            for task in self._rows():
                if task['state'] not in TERMINAL:
                    task.update(state='interrupted', detail=i18n.t("server.tasks.interrupted"))
                    self._write(task)

    def _rows(self):
        return [json.loads(row[0]) for row in self.db.execute('SELECT payload FROM tasks ORDER BY rowid DESC')]

    def _write(self, task):
        self.db.execute('UPDATE tasks SET payload=? WHERE id=?', (json.dumps(task, ensure_ascii=False), task['id']))

    def create(self, minion, text, request=None):
        request = request or uuid.uuid4().hex
        if not isinstance(request, str) or not 1 <= len(request) <= 128:
            raise ValueError('Invalid request id')
        with self.lock, self.db:
            existing = self.db.execute('SELECT payload FROM tasks WHERE minion=? AND request=?', (minion, request)).fetchone()
            if existing:
                task = json.loads(existing[0])
                if task['prompt'] != text:
                    raise ValueError('Request id already belongs to another message')
                return task, False
            task = dict(id=uuid.uuid4().hex, minion=minion, prompt=text,
                        state='queued', detail='', result='', created=time.time(), updated=time.time())
            self.db.execute('INSERT INTO tasks VALUES (?, ?, ?, ?)', (task['id'], minion, request, json.dumps(task, ensure_ascii=False)))
            rows = self._rows()
            for old in rows[self.limit:]:
                if old['state'] in TERMINAL:
                    self.db.execute('DELETE FROM tasks WHERE id=?', (old['id'],))
            return task, True

    def by_request(self, minion, request):
        """The task this request already made, or None (the same check create() starts with)."""
        if not isinstance(request, str) or not request:
            return None
        with self.lock:
            row = self.db.execute('SELECT payload FROM tasks WHERE minion=? AND request=?', (minion, request)).fetchone()
            return json.loads(row[0]) if row else None

    def get(self, task_id):
        with self.lock:
            row = self.db.execute('SELECT payload FROM tasks WHERE id=?', (task_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def status(self, task_id, minion):
        """Bounded facts for a status question, with no model or worker lock."""
        if not isinstance(task_id, str):
            raise ValueError(i18n.t("server.tasks.error.bad-id"))
        with self.lock:
            task = self.get(task_id)
            if not task or task['minion'] != minion:
                raise ValueError(i18n.t("server.tasks.error.not-found"))
            result = task.get('result', '')
            detail = task.get('detail', '')
            return dict(id=task['id'], minion=task['minion'], state=task['state'],
                        updated=task['updated'], detail=detail[:240],
                        result_excerpt=result[-600:],
                        excerpt_truncated=len(result) > 600 or len(detail) > 240,
                        pending_guidance=sum(g['state'] == 'pending' for g in task.get('guidance', [])))

    def list(self, minion):
        with self.lock:
            return [row for row in self._rows() if row['minion'] == minion]

    def update(self, task_id, **changes):
        with self.lock, self.db:
            task = self.get(task_id)
            if not task or task['state'] in TERMINAL:
                return task
            task.update(changes, updated=time.time())
            self._write(task)
            return task

    def guide(self, task_id, minion, text, request_id):
        if not isinstance(text, str) or not text.strip() or len(text) > 8000:
            raise ValueError(i18n.t("server.tasks.error.guidance-length"))
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 128:
            raise ValueError('Invalid request id')
        with self.lock, self.db:
            task = self.get(task_id)
            if not task or task['minion'] != minion:
                raise ValueError(i18n.t("server.tasks.error.not-found"))
            guides = task.get('guidance', [])
            for guide in guides:
                if guide['id'] == request_id:
                    if guide['text'] != text: raise ValueError('Request id conflict')
                    return guide
            if task['state'] not in {'queued', 'running', 'waiting_user'}:
                raise ValueError(i18n.t("server.tasks.error.turn-over"))
            if sum(len(g['text']) for g in guides) + len(text) > 12000:
                raise ValueError(i18n.t("server.tasks.error.guidance-total"))
            if len(guides) >= 10: raise ValueError(i18n.t("server.tasks.error.guidance-count"))
            guide = dict(id=request_id, text=text, state='pending')
            task['guidance'] = guides + [guide]
            self._write(task)
            return guide

    def claim_guidance(self, task_id, states=('completed',)):
        # `states` because guidance is also picked up when an answer restarts a run that was
        # waiting on a question -- the words the user sent meanwhile ride along with the answer.
        with self.lock, self.db:
            task = self.get(task_id)
            if task['state'] not in states: return []
            pending = [g for g in task.get('guidance', []) if g['state'] == 'pending']
            for guide in pending: guide['state'] = 'claimed'
            self._write(task)
            return pending

    def cancel_guidance(self, task_id, guide_id=None):
        with self.lock, self.db:
            task = self.get(task_id)
            if not task:
                return []
            cancelled = []
            for guide in task.get('guidance', []):
                if guide['state'] == 'pending' and (guide_id is None or guide['id'] == guide_id):
                    guide['state'] = 'cancelled'
                    cancelled.append(guide)
            if cancelled:
                self._write(task)
            return cancelled

    def link_guidance(self, task_id, child_id):
        with self.lock, self.db:
            task = self.get(task_id)
            for guide in task.get('guidance', []):
                if guide['state'] == 'claimed': guide.update(state='queued', task_id=child_id)
            self._write(task)

    #: What a task holds of their words and the answer: what `scrub_talks` empties.
    WORDS = ('prompt', 'result', 'detail', 'envelope')

    def scrub_talks(self, talk_ids):
        """Empty the words of the eye's tasks for these conversations: the eye conversation
        is the record of what was said, the task only carried it to the bubble -- once the conversation
        ends, the journal keeps no second copy (their question, the answer, the marks' labels). The rows
        stay, with their state and times. Any state: a finished task is scrubbed too. Returns how many."""
        talk_ids = {str(t) for t in talk_ids if t}
        if not talk_ids:
            return 0
        with self.lock, self.db:
            n = 0
            for task in self._rows():
                if task.get('talk') in talk_ids and not task.get('scrubbed'):
                    for key in self.WORDS:
                        task.pop(key, None) if key == 'envelope' else task.__setitem__(key, '')
                    for guide in task.get('guidance', []):
                        guide['text'] = ''
                    task['scrubbed'] = True
                    self._write(task)
                    n += 1
            return n

    def close(self):
        self.db.close()
