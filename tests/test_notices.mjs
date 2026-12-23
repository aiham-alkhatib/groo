/* The notices at the top centre (ui/notices.js).

   What must hold: work on a minion that is NOT on screen shows; the one on screen does not; several at
   once are one stack with one card in front; the cards take turns, and the pointer on the stack holds
   them; a permission request stays in front until answered; a finish leaves only after it has been in
   front, and stays in the list; a calendar reminder shows whoever is on screen; what a minion said while
   the user was elsewhere is on its finish; a press on the stack opens the full list.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'

class Node {
  constructor(tag) {
    this.tag = tag; this.children = []; this.attrs = {}; this.textContent = ''; this.hidden = false; this.parent = null
    const props = {}
    this.style = { setProperty: (k, v) => { props[k] = v }, get: (k) => props[k] }
    const names = new Set()
    this.classList = { toggle: (c, on) => (on ? names.add(c) : names.delete(c)), contains: (c) => names.has(c),
                       add: (c) => names.add(c), remove: (c) => names.delete(c) }
    Object.defineProperty(this, 'className', { get: () => [...names].join(' '), set: (v) => { names.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => names.add(c)) } })
  }
  append(...kids) { for (const k of kids) k.parent = this; this.children.push(...kids) }
  prepend(...kids) { for (const k of kids) k.parent = this; this.children.unshift(...kids) }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this) }
  replaceChildren(...kids) { this.children = kids }
  setAttribute(k, v) { this.attrs[k] = v }
  addEventListener(type, fn) { this['on' + type] = fn }
  contains() { return false }
}
globalThis.document = { createElement: (tag) => new Node(tag), createElementNS: (ns, tag) => new Node(tag), addEventListener() {} }
globalThis.addEventListener = () => {}

const { makeNotices } = await import('../ui/notices.js')

function setup(current = 'alpha') {
  const went = []
  const clock = { t: 1_000_000 }
  const view = makeNotices({ nameOf: (id) => ({ beta: 'بيتا', alpha: 'ألفا', delta: 'دلتا', gamma: 'غاما' })[id] || id,
                             currentOf: () => current, onGo: (id, tab) => went.push([id, tab]), now: () => clock.t })
  const [stack, pill, panel] = view.el.children
  const live = () => stack.children.filter((c) => !c.classList.contains('leaving'))
  const card = (c) => ({ title: c._parts.title.textContent, detail: c._parts.detail.textContent, face: c._parts.face.textContent,
                         pos: Number(c.style.get('--pos')), front: c.classList.contains('front'), kind: c.className, el: c })
  const front = () => live().map(card).find((c) => c.front)
  const later = (ms) => { clock.t += ms; for (let i = 0; i < Math.ceil(ms / 1000); i++) view.beat() }
  return { view, stack, pill, panel, live, card, front, later, clock, went }
}

test('nothing going on, nothing shown', () => {
  const { view } = setup()
  view.event({ type: 'said', text: 'hi', who: 'you' })
  assert.equal(view.el.hidden, true)
})

test('work on another minion is the front card, with its tool activity as the detail', () => {
  const { view, front } = setup('alpha')
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  view.event({ type: 'activity', tool: 'Read', detail: 'خطة.md', minion: 'beta' })
  assert.equal(view.el.hidden, false)
  assert.deepEqual([front().title, front().detail, front().face], ['بيتا is working', 'Reading خطة.md', 'ب'])
})

test('work on the minion on screen does not repeat itself up here', () => {
  const { view } = setup('beta')
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  assert.equal(view.el.hidden, true)
})

test('several at once are one stack: one in front, the others behind, updated in place', () => {
  const { view, live, card, front } = setup('alpha')
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  view.event({ type: 'job', job: 'sort', minion: 'delta', running: true, total: 9, finished: 1 })
  const first = live()
  view.event({ type: 'job', job: 'sort', minion: 'delta', running: true, total: 9, finished: 4 })
  assert.deepEqual(new Set(live()), new Set(first))
  assert.deepEqual(live().map(card).map((c) => c.pos).sort(), [0, 1])
  assert.equal(front().title, 'دلتا is sorting files')        // the newest comes in at the front
})

test('the cards take turns, and the pointer on the stack holds them', () => {
  const { view, stack, front, later } = setup('alpha')
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  view.event({ type: 'state', state: 'thinking', minion: 'delta' })
  assert.equal(front().title, 'دلتا is working')
  later(4000)
  assert.equal(front().title, 'بيتا is working')
  stack.onpointerenter()
  later(12000)
  assert.equal(front().title, 'بيتا is working')
  stack.onpointerleave()
  later(4000)
  assert.equal(front().title, 'دلتا is working')
})

test('with the pointer on the stack the wheel walks it: up is the next one, down the one before', () => {
  const { view, stack, front, clock } = setup('alpha')
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  view.event({ type: 'state', state: 'thinking', minion: 'delta' })
  view.event({ type: 'state', state: 'thinking', minion: 'gamma' })
  stack.onpointerenter()
  assert.equal(front().title, 'غاما is working')
  stack.onwheel({ deltaY: -100, preventDefault() {} })
  assert.equal(front().title, 'دلتا is working')
  stack.onwheel({ deltaY: 100, preventDefault() {} })               // too soon after the last notch
  assert.equal(front().title, 'دلتا is working')
  clock.t += 200
  stack.onwheel({ deltaY: 100, preventDefault() {} })
  assert.equal(front().title, 'غاما is working')
})

test('a permission request stays in front until it is answered', () => {
  const { view, front, later, live } = setup('alpha')
  view.event({ type: 'state', state: 'thinking', minion: 'delta' })
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  view.event({ type: 'permission', minion: 'delta', tool: 'Write', message: '' })
  assert.deepEqual([front().title, front().detail], ['دلتا wants permission', 'wants to write a file'])
  later(20000)
  assert.equal(front().title, 'دلتا wants permission')
  view.event({ type: 'permission-done', minion: 'delta' })
  later(1000)
  assert.ok(!live().some((c) => c._parts.title.textContent === 'دلتا wants permission'))
})

test('a finish leaves only after being in front, and stays in the list', () => {
  const { view, front, live, pill, stack, panel, later } = setup('alpha')
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  view.event({ type: 'said', minion: 'beta', who: 'beta', text: 'خلصت خطة الأسبوع' })
  view.event({ type: 'state', state: 'idle', minion: 'beta' })
  assert.deepEqual([front().title, front().detail], ['بيتا finished', 'خلصت خطة الأسبوع'])
  later(6000)
  assert.equal(live().length, 0)
  assert.equal(pill.hidden, false)
  pill.onclick()
  assert.equal(panel.hidden, false)
  assert.equal(panel.children[1].children.length, 1)
})

test('a card pushed back the moment it came in has not been seen, so it does not leave', () => {
  const { view, live, later } = setup('alpha')
  view.event({ type: 'reminder', minion: 'beta', title: 'موعد مهم', date: '2026-09-15', when: 'today' })
  view.event({ type: 'state', state: 'thinking', minion: 'delta' })
  later(5000)
  assert.ok(live().some((c) => c._parts.title.textContent === 'Today: موعد مهم'))
})

test('a calendar reminder shows even for the minion on screen', () => {
  const { view, front } = setup('beta')
  view.event({ type: 'reminder', minion: 'beta', minionName: 'بيتا', title: 'موعد مهم', date: '2026-09-15', when: 'tomorrow' })
  assert.equal(front().title, 'Tomorrow: موعد مهم')
  assert.equal(front().el._parts.go, undefined)          // lives in the list only
})

test('a press on the stack opens the full list; «روح عليه» there takes them to the minion', () => {
  const { view, stack, panel, front, went } = setup('alpha')
  view.event({ type: 'state', state: 'thinking', minion: 'gamma' })
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  view.event({ type: 'task', task: { minion: 'beta', state: 'failed', detail: 'انقطع الاتصال' } })
  assert.equal(front().title, 'بيتا stopped with an error')
  stack.onclick({ target: {} })
  assert.equal(panel.hidden, false)
  assert.equal(panel.children[1].children.length, 2)
  const rowOf = (r) => r.children[1].children[0].textContent
  const failed = panel.children[1].children.find((r) => rowOf(r) === 'بيتا stopped with an error')
  failed.children.find((c) => c.className === 'notice-go').onclick()
  assert.deepEqual(went, [['beta', 'book']])
})

test('the pill dot is the colour of the minion that finished, not of the one on screen (15.09)', () => {
  const clock = { t: 1_000_000 }
  const colors = { beta: '#e0a040', alpha: '#4080e0' }
  const view = makeNotices({ nameOf: (id) => id, colorOf: (id) => colors[id] || '', currentOf: () => 'alpha', now: () => clock.t })
  const [, pill] = view.el.children
  view.event({ type: 'state', state: 'thinking', minion: 'beta' })
  view.event({ type: 'state', state: 'idle', minion: 'beta' })
  for (let i = 0; i < 8; i++) { clock.t += 1000; view.beat() }
  assert.equal(pill.hidden, false)
  assert.equal(pill.children[0].style.get('--notice-tint'), '#e0a040')
})

/* A newer engine. The notice waits for their press, and the press is what installs. */
function updates() {
  const asked = []
  let fail = null
  const view = makeNotices({ currentOf: () => 'alpha', onAction: (payload, failed) => { asked.push(payload); fail = failed },
                             now: () => 1_000_000 })
  const [stack] = view.el.children
  return { view, stack, asked, fail: (why) => fail(why) }
}

test('a newer engine asks, with the version, and stays until answered', () => {
  const { view, stack } = updates()
  view.event({ type: 'update', engine: 'codex', installed: '0.153.4', latest: '0.156.1', source: 'registry.npmjs.org' })
  const front = stack.children[0]._parts
  assert.equal(front.title.textContent, "There's an update for Codex")
  assert.match(front.detail.textContent, /0\.153\.4 ← 0\.156\.1 · from registry\.npmjs\.org/)
  assert.equal(front.act.hidden, false)
  assert.equal(front.act.textContent, 'Update')
  assert.equal(front.close.hidden, true, 'no closing it away unanswered')
})

test('the press installs exactly the version shown, once', () => {
  const { view, stack, asked } = updates()
  view.event({ type: 'update', engine: 'codex', installed: '0.153.4', latest: '0.156.1', source: 'x' })
  const act = stack.children[0]._parts.act
  act.onclick({ stopPropagation() {} })
  act.onclick({ stopPropagation() {} })
  assert.deepEqual(asked, [{ engine: 'codex', version: '0.156.1' }])
  assert.equal(stack.children[0]._parts.act.disabled, true)
})

test('a refused press says why and can be pressed again', () => {
  const { view, stack, asked, fail } = updates()
  view.event({ type: 'update', engine: 'claude', installed: '0.2.158', latest: '0.2.159', source: 'pypi.org' })
  stack.children[0]._parts.act.onclick({ stopPropagation() {} })
  fail('في مينيون عم يشتغل')
  const front = stack.children[0]._parts
  assert.equal(front.act.disabled, false)
  assert.equal(front.act.textContent, 'Update')
  assert.match(front.detail.textContent, /في مينيون عم يشتغل/)
  front.act.onclick({ stopPropagation() {} })
  assert.equal(asked.length, 2)
})

test('when it is done the notice says so and asks nothing more', () => {
  const { view, stack } = updates()
  view.event({ type: 'update', engine: 'codex', installed: '0.153.4', latest: '0.156.1', source: 'x' })
  view.event({ type: 'update-done', engine: 'codex', version: '0.156.1', ok: true })
  const front = stack.children[0]._parts
  assert.equal(front.title.textContent, 'Codex updated to 0.156.1')
  assert.equal(front.act.hidden, true)
})

/* The way the install goes, as a bar:
   bytes where pip counts them, a moving bar where nothing is counted, and gone when it is done. */
test('a download shows how much of it is left, and the bar goes when it is done', () => {
  const { view, stack } = updates()
  view.event({ type: 'update', engine: 'claude', installed: '0.2.158', latest: '0.2.159', source: 'pypi.org' })
  view.event({ type: 'update-progress', engine: 'claude', version: '0.2.159', stage: 'download', done: 26214400, total: 104857600 })
  const front = stack.children[0]._parts
  assert.equal(front.title.textContent, 'Updating Claude to 0.2.159')
  assert.match(front.detail.textContent, /Downloading · 25\.0 of 100\.0 MB · 25%/)
  assert.equal(front.bar.hidden, false)
  assert.equal(front.fillBar.style.transform, 'scaleX(0.25)')
  assert.equal(front.act.hidden, true, 'pressed: nothing more to press')
  assert.equal(front.close.hidden, true, 'running: not closed by hand')
  view.event({ type: 'update', engine: 'claude', installed: '0.2.158', latest: '0.2.159', source: 'pypi.org', auto: true })
  assert.equal(stack.children[0]._parts.act.hidden, true, 'a re-sent offer does not ask again mid-install')
  view.event({ type: 'update-done', engine: 'claude', version: '0.2.159', ok: true })
  assert.equal(stack.children[0]._parts.bar.hidden, true)
})

test('a step with nothing to count moves without a share', () => {
  const { view, stack } = updates()
  view.event({ type: 'update-progress', engine: 'codex', version: '1.1.0', stage: 'download', done: 0, total: 0 })
  let front = stack.children[0]._parts
  assert.equal(front.bar.hidden, false)
  assert.equal(front.bar.classList.contains('sweep'), true)
  assert.equal(front.detail.textContent, 'Downloading')
  view.event({ type: 'update-progress', engine: 'codex', version: '1.1.0', stage: 'check' })
  front = stack.children[0]._parts
  assert.equal(front.detail.textContent, 'Checking that it runs')
  assert.equal(front.bar.classList.contains('sweep'), true)
})

/* On its own, once the user said yes. Until the user has answered, the
   notice carries the one question as an icon; after a yes it says when; a version that did not run
   is put back and the notice says which one is there now. */
test('until the user has answered, the notice asks once, as an icon beside Update', () => {
  const { view, stack, asked } = updates()
  view.event({ type: 'update', engine: 'codex', installed: '1.0.0', latest: '1.1.0', source: 'x', auto: null })
  const front = stack.children[0]._parts
  assert.equal(front.also.hidden, false)
  assert.equal(front.also.attrs['aria-label'], 'Always update on its own')
  front.also.onclick({ stopPropagation() {} })
  assert.deepEqual(asked, [{ auto: true }])
})

test('after a yes it says when, and asks nothing more', () => {
  const { view, stack } = updates()
  const due = Date.now() / 1000 + 5 * 3600 - 60
  view.event({ type: 'update', engine: 'codex', installed: '1.0.0', latest: '1.1.0', source: 'x', auto: true, due })
  const front = stack.children[0]._parts
  assert.equal(front.also.hidden, true)
  assert.match(front.detail.textContent, /updates on its own in 5 h/)
  assert.equal(front.act.hidden, false, 'Update still installs it at once')
})

test('after a no there is neither the question nor the time', () => {
  const { view, stack } = updates()
  view.event({ type: 'update', engine: 'codex', installed: '1.0.0', latest: '1.1.0', source: 'x', auto: false, due: 1 })
  const front = stack.children[0]._parts
  assert.equal(front.also.hidden, true)
  assert.doesNotMatch(front.detail.textContent, /on its own/)
})

test('an update done on its own, and one put back, say so', () => {
  const { view, stack } = updates()
  view.event({ type: 'update-done', engine: 'claude', version: '0.2.160', ok: true, by: 'auto' })
  assert.equal(stack.children[0]._parts.title.textContent, 'Claude updated itself to 0.2.160')
  view.event({ type: 'update-done', engine: 'codex', version: '1.1.0', ok: false, back: '1.0.0', stayed: true })
  const back = stack.children.map((c) => c._parts).find((p) => p.title.textContent.startsWith('Codex'))
  assert.equal(back.title.textContent, 'Codex went back to 1.0.0')
  assert.match(back.detail.textContent, /1\.1\.0 did not run here/)
})

/* Two sessions, one file: Wait is the word,
   going on is the icon; of another minion the card names it and nothing of its conversation; the answer
   is sent once, and the end says what happened. */
test('a session stopped on a file asks: Wait as the word, go on as the icon', () => {
  const { view, stack, asked } = updates()
  view.event({ type: 'conflict', id: 'c1', seat: 'alpha@x1', file: 'plan.md', other_name: 'gamma' })
  const front = stack.children[0]._parts
  assert.equal(front.title.textContent, 'alpha@x1 wants to edit plan.md')
  assert.equal(front.detail.textContent, 'gamma is editing it now')
  assert.equal(front.act.textContent, 'Wait')
  assert.equal(front.also.attrs['aria-label'], 'Go on and edit it now')
  assert.equal(front.also.children[0].attrs['data-icon'], 'edit')
  assert.equal(front.close.hidden, true, 'no closing it away unanswered')
  front.also.onclick({ stopPropagation() {} })
  front.act.onclick({ stopPropagation() {} })
  assert.deepEqual(asked, [{ conflict: 'c1', choice: 'go' }, { conflict: 'c1', choice: 'wait' }])
})

test('of its own minion the card says the other conversation; after Wait it shows it waiting', () => {
  const { view, stack } = updates()
  view.event({ type: 'conflict', id: 'c2', seat: 'alpha@x1', file: 'plan.md', other_title: 'Notebook plan' })
  assert.equal(stack.children[0]._parts.detail.textContent, 'Its other session “Notebook plan” is editing it now')
  view.event({ type: 'conflict', id: 'c2', seat: 'alpha@x1', file: 'plan.md', other_title: 'Notebook plan', answer: 'wait' })
  const front = stack.children[0]._parts
  assert.equal(front.act.textContent, 'Waiting…')
  assert.equal(front.act.disabled, true)
  assert.equal(front.also.hidden, true)
})

test('the end of a conflict says what happened, and a stopped one just goes', () => {
  const { view, stack } = updates()
  view.event({ type: 'conflict', id: 'c3', seat: 'alpha@x1', file: 'plan.md', other_name: 'gamma' })
  view.event({ type: 'conflict-done', id: 'c3', seat: 'alpha@x1', outcome: 'still' })
  let front = stack.children[0]._parts
  assert.equal(front.title.textContent, "alpha@x1 didn't edit plan.md")
  assert.equal(front.act.hidden, true)
  view.event({ type: 'conflict', id: 'c4', seat: 'alpha@x2', file: 'a.md', other_name: 'gamma' })
  view.event({ type: 'conflict-done', id: 'c4', seat: 'alpha@x2', outcome: 'stopped' })
  assert.ok(!stack.children.some((c) => !c.classList.contains('leaving') && c._parts.title.textContent.includes('a.md')))
  view.event({ type: 'conflict', id: 'c5', seat: 'alpha@x3', file: 'b.md', other_name: 'gamma' })
  view.event({ type: 'conflict-done', id: 'c5', seat: 'alpha@x3', outcome: 'go' })
  front = stack.children.map((c) => c._parts).find((p) => p.title.textContent.includes('b.md'))
  assert.equal(front.title.textContent, 'alpha@x3 edited b.md')
  assert.equal(front.detail.textContent, 'Went on, as you said')
})

test('a conflict shows for the minion on screen too: the work waits on it', () => {
  const { view, stack } = updates()          // alpha is on screen
  view.event({ type: 'conflict', id: 'c6', seat: 'alpha', file: 'plan.md', other_title: 'x' })
  assert.equal(stack.children.length, 1)
  assert.equal(stack.children[0]._parts.title.textContent, 'alpha wants to edit plan.md')
})
