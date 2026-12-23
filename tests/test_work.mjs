/* The Work page draws (ui/work.js).

   Written after its first trial: the page said "The work couldn't be read" over a conversation full of
   steps. clock() called lang() and lang is a string, so the first row threw, and load()'s catch said
   the server had failed. The unit tests passed because none of them drew a row.

   What must hold: a request with steps opens its group and talk alone does not; each step has its
   words; a command's long output shows its end and a button for all of it; a failed step is marked;
   a read file shows no output; a live result lands on its row.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'

class Node {
  constructor(tag) {
    this.tag = tag; this.children = []; this.parent = null; this.dataset = {}; this.attrs = {}; this.text = ''
    this.isConnected = true
    const names = new Set()
    this.classList = {
      toggle: (c, on) => { const want = on === undefined ? !names.has(c) : on; want ? names.add(c) : names.delete(c); return want },
      contains: (c) => names.has(c), add: (c) => names.add(c), remove: (c) => names.delete(c),
    }
    Object.defineProperty(this, 'className', { get: () => [...names].join(' '), set: (v) => { names.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => names.add(c)) } })
  }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join('') }
  set textContent(v) { this.text = String(v); this.children = [] }
  set innerHTML(v) { this.html = v }
  append(...kids) { for (const k of kids) { k.parent = this; this.children.push(k) } }
  replaceChildren(...kids) { this.children = []; this.append(...kids) }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this) }
  setAttribute(k, v) { this.attrs[k] = v }
  addEventListener(type, fn) { this['on' + type] = fn }
  get lastElementChild() { return this.children.at(-1) }
  scrollIntoView() {}
  all(cls) { return this.children.flatMap((c) => [...(c.classList.contains(cls) ? [c] : []), ...c.all(cls)]) }
  querySelector(sel) { return this.all(sel.slice(1))[0] || null }
}
const listeners = {}
globalThis.document = {
  createElement: (tag) => new Node(tag),
  createElementNS: (ns, tag) => new Node(tag),
  createTextNode: (text) => Object.assign(new Node('#text'), { text }),
  addEventListener: (type, fn) => { listeners[type] = fn },
  removeEventListener: () => {},
}

const { workPage } = await import('../ui/work.js')

const LONG = Array.from({ length: 30 }, (_, i) => `line ${i + 1}`).join('\n')
const NOTES = [
  { id: 'a', who: 'you', text: 'Just saying hello', at: 1 },
  { id: 'b', who: 'minion-3', text: 'Hello', at: 2 },
  { id: 'c', who: 'you', text: 'Fix the booking form', at: 3 },
  { id: 'd', who: 'tool', tool: 'Read', text: 'src/Book.vue', out: '', ok: true, at: 4 },
  { id: 'e', who: 'tool', tool: 'Bash', text: 'npm test', out: 'expected full to be booked', ok: false, at: 5 },
  { id: 'f', who: 'tool', tool: 'Bash', text: 'npm test', out: LONG, ok: true, at: 6 },
]

async function draw(notes = NOTES) {
  const page = workPage(async () => ({ notes }), 'minion-3')
  await new Promise((r) => setTimeout(r, 0))
  const col = page.children[1]
  return { page, col, say: page.children[0].textContent }
}

test('a conversation with steps draws them, not an error', async () => {
  const { col, say } = await draw()
  assert.equal(say, '')
  assert.deepEqual(col.children.map((c) => c.className.split(' ')[0]), ['wk-asked', 'wk-row', 'wk-row', 'wk-row'])
  assert.match(col.children[0].textContent, /Fix the booking form/)
  assert.doesNotMatch(col.textContent, /Just saying hello/)
})

test('each step has its words; a read file shows no output', async () => {
  const { col } = await draw()
  const [, read, failed] = col.children
  assert.match(read.textContent, /src\/Book\.vue/)
  assert.equal(read.querySelector('.wk-out'), null)
  assert.ok(failed.classList.contains('wk-bad'))
  assert.match(failed.querySelector('.wk-out').textContent, /expected full to be booked/)
})

test('a long output shows its end, and the button shows all of it', async () => {
  const { col } = await draw()
  const box = col.children[3].querySelector('.wk-out')
  const pre = box.querySelector('.wk-pre')
  assert.doesNotMatch(pre.textContent, /^line 1\n/)
  assert.match(pre.textContent, /line 30$/)
  box.querySelector('.wk-more').onclick()
  assert.match(pre.textContent, /^line 1\n/)
})

test('nothing done yet: the empty state', async () => {
  const { page, col } = await draw([{ id: 'a', who: 'you', text: 'hi', at: 1 }])
  assert.equal(col.children.length, 0)
  assert.ok(page.querySelector('.es'))
})

test('a live step and then its result land on one row', async () => {
  const { col } = await draw([])
  listeners['work-step']({ detail: { type: 'activity', minion: 'minion-3', id: 'z', tool: 'Bash', detail: 'npm run build' } })
  assert.ok(col.children[0].classList.contains('wk-live'))
  listeners['work-step']({ detail: { type: 'tool-result', minion: 'minion-3', id: 'z', out: 'built in 1.2s', ok: true } })
  assert.equal(col.children.length, 1)
  assert.ok(!col.children[0].classList.contains('wk-live'))
  assert.match(col.children[0].querySelector('.wk-out').textContent, /built in 1\.2s/)
})
