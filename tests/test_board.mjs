/* The board on Work (ui/board.js, ui/plot.js).

   What must hold: the drawings add nothing (a missing value is a gap, the table's total is the program's
   and only where it means the sum of what is shown); every word from a file is escaped; a chart that
   failed has its own shape and says why; a pin opens big with the program's sums; a file the agent
   writes redraws the board.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'

class Node {
  constructor(tag) {
    this.tag = tag; this.children = []; this.parent = null; this.dataset = {}; this.attrs = {}; this.text = ''; this.html = ''
    this.isConnected = true; this.hidden = false; this.style = { setProperty: (k, v) => { this.style[k] = v } }; this.listeners = {}
    const names = new Set()
    this.classList = {
      toggle: (c, on) => { const want = on === undefined ? !names.has(c) : on; want ? names.add(c) : names.delete(c); return want },
      contains: (c) => names.has(c), add: (c) => names.add(c), remove: (c) => names.delete(c),
    }
    Object.defineProperty(this, 'className', { get: () => [...names].join(' '), set: (v) => { names.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => names.add(c)) } })
  }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join('') }
  set textContent(v) { this.text = String(v); this.children = [] }
  get innerHTML() { return this.html }
  set innerHTML(v) { this.html = String(v); this.children = [] }
  get childElementCount() { return this.children.length }
  append(...kids) { for (const k of kids) { if (typeof k === 'string') k = Object.assign(new Node('#text'), { text: k }); k.remove?.(); k.parent = this; this.children.push(k) } }
  replaceChildren(...kids) { this.children = []; this.append(...kids) }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((c) => c !== this); this.parent = null } }
  setAttribute(k, v) { this.attrs[k] = String(v) }
  addEventListener(type, fn) { this.listeners[type] = fn }
  all(cls) { return this.children.flatMap((c) => [...(c.classList.contains(cls) ? [c] : []), ...c.all(cls)]) }
  get allHtml() { return this.html + this.children.map((c) => c.allHtml).join('') }
}
const docListeners = {}      // the last one of a type, for a test to call
const heard = {}             // all of them, for dispatchEvent
globalThis.document = {
  createElement: (tag) => new Node(tag),
  createTextNode: (text) => Object.assign(new Node('#text'), { text }),
  addEventListener: (type, fn) => { docListeners[type] = fn; (heard[type] ||= []).push(fn) },
  removeEventListener: (type, fn) => { heard[type] = (heard[type] || []).filter((f) => f !== fn) },
  dispatchEvent: (e) => { for (const fn of [...(heard[e.type] || [])]) fn(e) },
}
const store = new Map()
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) }

const { barSvg, lineSvg, pieSvg, tableHtml, ticks, fmt } = await import('../ui/plot.js')
const { boardView, chatCharts, spanOf, kindsFor } = await import('../ui/board.js')

const tick = () => new Promise((r) => setTimeout(r, 0))
const SALES = { id: 'sales', title: 'Revenue by month', kind: 'bar', file: 'sales.xlsx', sheet: '2025', x: 'Date', by: 'month',
  y: ['Revenue'], agg: 'sum', labels: ['2026-01', '2026-02', '2026-03'], sets: [{ name: 'Revenue', values: [15, 0, 7] }],
  sums: [{ name: 'Revenue', count: 3, total: 22, mean: 7.333333, min: 5, max: 10 }], rows: 3, used: 3, skipped: 0, skipped_rows: [], error: null }
const BROKEN = { id: 'b', title: 'Costs', kind: 'bar', file: 'costs.csv', error: 'no-column', detail: 'Amount', columns: ['Item', 'Cost'] }

test('the scale is round marks with zero on it', () => {
  assert.deepEqual(ticks([3, 47]).marks, [0, 20, 40, 60])
  assert.deepEqual(ticks([-12, 8]).marks, [-15, -10, -5, 0, 5, 10])
  assert.deepEqual(ticks([]).marks, [0, 0.5, 1])
  assert.deepEqual(ticks([0.1, 0.3]).marks, [0, 0.1, 0.2, 0.3])
})

test('a number shows every decimal the program gave, in Latin digits', () => {
  assert.equal(fmt(1234.5), '1,234.5')
  assert.equal(fmt(0.123456), '0.123456')
  assert.equal(fmt(null), '–')
  assert.match(fmt(1234.5, 'ar'), /^[0-9.,٬٫‏؜]+$/)
})

test('a period with no value is a gap in the line, never a fall to zero', () => {
  const svg = lineSvg(['a', 'b', 'c', 'd'], [{ name: 'v', values: [1, null, 3, 4] }])
  const d = svg.match(/class="pl-line"[^>]* d="([^"]+)"/)[1]
  assert.equal((d.match(/M/g) || []).length, 2)
  assert.equal((svg.match(/<circle/g) || []).length, 3)
})

test('every word from the file is escaped', () => {
  const svg = barSvg(['<img src=x onerror=alert(1)>'], [{ name: '"><script>', values: [1] }])
  assert.doesNotMatch(svg, /<img|<script/)
  assert.doesNotMatch(tableHtml({ x: '<b>', labels: ['<i>'], sets: [{ name: 'n', values: [1] }] }), /<b>|<i>/)
})

test('the ring draws the program\'s rest, grey', () => {
  const svg = pieSvg(['a', 'b'], [6, 2], { rest: { count: 3, value: 2 } })
  assert.equal((svg.match(/class="pl-arc"/g) || []).length, 3)
  assert.match(svg, /var\(--ink-3\)/)
})

test('the totals row is the program\'s total, and only for a sum', () => {
  assert.match(tableHtml(SALES, { totalLabel: 'Total' }), /pl-tot.*Total.*22/)
  assert.doesNotMatch(tableHtml({ ...SALES, agg: 'mean' }), /pl-tot/)
  assert.doesNotMatch(tableHtml({ ...SALES, cut: 4 }), /pl-tot/)
})

test('a pin is as wide as what it holds; a ring is offered for one column only', () => {
  assert.equal(spanOf({ kind: 'number' }), 2)
  assert.equal(spanOf({ kind: 'bar', labels: Array(12).fill('x') }), 4)
  assert.equal(spanOf(BROKEN), 2)
  assert.deepEqual(kindsFor({ ...SALES, by: '' }), ['bar', 'line', 'pie', 'table'])
  assert.deepEqual(kindsFor(SALES), ['bar', 'line', 'table'])
  assert.deepEqual(kindsFor({ ...SALES, sets: [{}, {}], by: '' }), ['bar', 'line', 'table'])
  assert.deepEqual(kindsFor(BROKEN), [])
})

test('the wall: a pin per chart, the broken one in its own shape and saying why', async () => {
  store.clear()
  const asked = []
  const v = boardView(async (url) => { asked.push(url); return { on: true, charts: [SALES, BROKEN] } }, 'm')
  await tick()
  assert.match(asked[0], /^\/api\/charts\?minion=m$/)
  const pins = v.all('bd-pin')
  assert.equal(pins.length, 2)
  assert.ok(pins[1].classList.contains('bd-bad'))
  assert.match(pins[1].textContent, /No column called Amount/)
  assert.match(pins[0].textContent, /sales\.xlsx · 2025/)
})

test('a pin opens big with the program\'s sums, and the switch only redraws', async () => {
  store.clear()
  let calls = 0
  const v = boardView(async () => { calls++; return { on: true, charts: [SALES] } }, 'm')
  await tick()
  v.all('bd-pin')[0].listeners.click()
  const one = v.all('bd-one')[0]
  assert.ok(one)
  assert.match(one.textContent, /Computed by the program/)
  assert.match(one.textContent, /Total22/)
  assert.match(one.textContent, /Revenue/)
  const kinds = v.all('bd-kind')
  assert.equal(kinds.length, 3)
  kinds[2].listeners.click()
  assert.match(v.all('bd-draw')[0].allHtml, /pl-table/)
  assert.equal(calls, 1)
  v.all('bd-back')[0].listeners.click()
  assert.equal(v.all('bd-pin').length, 1)
})

test('a file the agent writes redraws the board', async () => {
  store.clear()
  let calls = 0
  boardView(async () => { calls++; return { on: true, charts: [] } }, 'm')
  await tick()
  const step = (detail) => docListeners['work-step']({ detail: { minion: 'm', ...detail } })
  step({ type: 'activity', tool: 'Read', id: 'r1' })
  step({ type: 'tool-result', id: 'r1', ok: true })
  step({ type: 'activity', tool: 'Write', id: 'w1', detail: 'charts.json' })
  step({ type: 'tool-result', id: 'w1', ok: true })
  await new Promise((r) => setTimeout(r, 300))
  assert.equal(calls, 2)
})

test('no charts: a line, and no flash of it before the answer', async () => {
  store.clear()
  let answer
  const v = boardView(() => new Promise((r) => { answer = r }), 'm')
  assert.equal(v.children.length, 0)
  answer({ on: false, charts: [] })
  await tick()
  assert.match(v.textContent, /No charts yet/)
})

const settle = () => new Promise((r) => setTimeout(r, 10))
const press = { stopPropagation() {} }

test('r3: the board holds the pinned ones; a chart made for one answer waits for their pin', async () => {
  store.clear()
  const SAID = { ...SALES, id: 'said', title: 'For one answer', pinned: false }
  const v = boardView(async () => ({ on: true, seen: 's', charts: [SALES, SAID] }), 'p1')
  await tick()
  assert.equal(v.all('bd-pin').length, 1)
  assert.doesNotMatch(v.textContent, /For one answer/)
  const none = boardView(async () => ({ on: true, seen: 's', charts: [SAID] }), 'p2')
  await tick()
  assert.match(none.textContent, /Nothing pinned/)
})

test('r3: a chart under an answer is the program\'s, and his pin goes against the list the page read', async () => {
  let pinned = false
  const posted = []
  const api = async (url, opts) => {
    if (opts?.method === 'POST') { posted.push(JSON.parse(opts.body)); pinned = true; return { ok: true } }
    return { on: true, seen: pinned ? 's2' : 's1', charts: [{ ...SALES, id: 'said', pinned }] }
  }
  const box = chatCharts(api, 'c1', ['said', 'gone'])
  await tick()
  const figs = box.all('bd-said')
  assert.equal(figs.length, 2)
  assert.equal(figs[0].all('bd-draw').length, 1)
  assert.match(figs[1].textContent, /no longer in the agent/)
  const pin = box.all('bd-pin-btn')[0]
  assert.equal(pin.attrs['aria-pressed'], 'false')
  pin.listeners.click(press)
  await settle()
  assert.deepEqual(posted, [{ minion: 'c1', id: 'said', on: true, seen: 's1' }])
  assert.equal(box.all('bd-pin-btn')[0].attrs['aria-pressed'], 'true')
})

test('r3: a pin refused (the agent changed the list) says so, and the chart stays as the file has it', async () => {
  const api = async (url, opts) => {
    if (opts?.method === 'POST') throw Object.assign(new Error('changed'), { status: 409 })
    return { on: true, seen: 's', charts: [{ ...SALES, id: 'said', pinned: false }] }
  }
  const box = chatCharts(api, 'c2', ['said'])
  await tick()
  box.all('bd-pin-btn')[0].listeners.click(press)
  await settle()
  assert.match(box.textContent, /list changed/)
  assert.equal(box.all('bd-pin-btn')[0].attrs['aria-pressed'], 'false')
})

test('r3: taking one off the board writes it and the wall redraws', async () => {
  store.clear()
  let pinned = true
  const posted = []
  const api = async (url, opts) => {
    if (opts?.method === 'POST') { posted.push(JSON.parse(opts.body)); pinned = false; return { ok: true } }
    return { on: true, seen: 'x', charts: [{ ...SALES, pinned }] }
  }
  const v = boardView(api, 'u1')
  await tick()
  v.all('bd-off')[0].listeners.click(press)
  await settle()
  assert.deepEqual(posted, [{ minion: 'u1', id: 'sales', on: false, seen: 'x' }])
  assert.match(v.textContent, /Nothing pinned/)
})
