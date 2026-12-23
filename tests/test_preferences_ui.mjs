/* The settings page's hold on the preferences service.

   What must hold: a saved choice takes the server's new revision; a failed one stays a draft;
   a 409 re-reads the file and keeps the draft without sending it again by itself; sending it
   again is an explicit retry on the new revision; the old browser choices move only when the
   server says nothing was saved, once, with no retry.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { makePreferences } from '../ui/settings.js'

const rev = (c) => c.repeat(64)
const snap = (revision, extra = {}) => ({
  revision,
  appearance: { background: 'layers', inside: 'smoke' },
  appearance_saved: true,
  ...extra,
})
const fail = (status, message = 'x') => Object.assign(new Error(message), { status })

function server({ onGet, onPost }) {
  const calls = { get: 0, post: [] }
  return {
    calls,
    get: async (minion) => { calls.get++; return onGet(minion, calls) },
    post: async (body) => { calls.post.push(body); return onPost(body, calls) },
  }
}

test('a saved choice takes the new revision and leaves no draft', async () => {
  const s = server({ onGet: () => snap(rev('a')), onPost: (b) => snap(rev('b'), { appearance: { ...snap('').appearance, ...b.changes.appearance } }) })
  const prefs = makePreferences(s)
  await prefs.load('alpha')
  const result = await prefs.save('appearance', 'background', 'studio')
  assert.equal(result.ok, true)
  assert.deepEqual(s.calls.post[0], { minion: 'alpha', revision: rev('a'), changes: { appearance: { background: 'studio' } } })
  assert.equal(prefs.revision, rev('b'))
  assert.deepEqual(prefs.draft, {})
})

test('a 409 re-reads, keeps the draft, and sends nothing more by itself', async () => {
  const s = server({
    onGet: (_, calls) => calls.get === 1 ? snap(rev('a')) : snap(rev('c'), { appearance: { ...snap('').appearance, background: 'petals' } }),
    onPost: () => { throw fail(409, 'الإعدادات تغيّرت بمكان تاني') },
  })
  const prefs = makePreferences(s)
  await prefs.load('alpha')
  const result = await prefs.save('appearance', 'background', 'studio')
  assert.equal(result.ok, false)
  assert.equal(result.conflict, true)
  assert.equal(prefs.conflict, true)
  assert.equal(s.calls.post.length, 1)
  assert.equal(s.calls.get, 2)
  assert.equal(prefs.snapshot.appearance.background, 'petals')
  assert.deepEqual(prefs.draft, { appearance: { background: 'studio' } })
})

test('retry is their click: the draft again, on the revision read after the conflict', async () => {
  let posts = 0
  const s = server({
    onGet: (_, calls) => snap(calls.get === 1 ? rev('a') : rev('c')),
    onPost: (b) => { posts++; if (posts === 1) throw fail(409); return snap(rev('d')) },
  })
  const prefs = makePreferences(s)
  await prefs.load('alpha')
  await prefs.save('appearance', 'background', 'studio')
  const again = await prefs.retry()
  assert.equal(again.ok, true)
  assert.equal(s.calls.post[1].revision, rev('c'))
  assert.deepEqual(s.calls.post[1].changes, { appearance: { background: 'studio' } })
  assert.equal(prefs.conflict, false)
  assert.deepEqual(prefs.draft, {})
})

test('a 503 or a lost connection keeps the draft and does not re-read', async () => {
  for (const error of [fail(503, 'تعذّر حفظ الإعدادات'), new TypeError('offline')]) {
    const s = server({ onGet: () => snap(rev('a')), onPost: () => { throw error } })
    const prefs = makePreferences(s)
    await prefs.load('alpha')
    const result = await prefs.save('appearance', 'background', 'studio')
    assert.equal(result.ok, false)
    assert.equal(result.conflict, false)
    assert.equal(s.calls.get, 1)
    assert.deepEqual(prefs.draft, { appearance: { background: 'studio' } })
  }
})

test('keeping what is saved forgets the draft', async () => {
  const s = server({ onGet: () => snap(rev('a')), onPost: () => { throw fail(409) } })
  const prefs = makePreferences(s)
  await prefs.load('alpha')
  await prefs.save('appearance', 'inside', 'ink')
  prefs.discard()
  assert.deepEqual(prefs.draft, {})
  assert.equal(prefs.conflict, false)
})

test('old browser choices move only when nothing was saved, once, on the revision read', async () => {
  const never = server({ onGet: () => snap(rev('a'), { appearance_saved: false }), onPost: () => { throw fail(409) } })
  const prefs = makePreferences(never)
  await prefs.load('alpha')
  const moved = await prefs.migrate({ inside: 'ink', background: 'layers', shape: 'galaxy' })
  assert.equal(moved, true)
  // only what differs from the server's defaults, and nothing retried after the refusal
  assert.deepEqual(never.calls.post, [{ minion: 'alpha', revision: rev('a'), changes: { appearance: { inside: 'ink' } } }])
  assert.deepEqual(prefs.draft, {})

  const saved = server({ onGet: () => snap(rev('a')), onPost: () => snap(rev('b')) })
  const other = makePreferences(saved)
  await other.load('alpha')
  assert.equal(await other.migrate({ inside: 'ink' }), false)
  assert.equal(saved.calls.post.length, 0)
})
