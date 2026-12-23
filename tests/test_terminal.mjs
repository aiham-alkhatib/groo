/* The terminal view on Work (ui/terminal.js).

   What must hold: without the window's door (a browser tab, a phone) it says so and starts nothing;
   with it, the agent's commands are listed and "Put in terminal" types the command into their shell with
   no Enter; the grid follows the box; what the shell says lands in its terminal.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'

class Node {
  constructor(tag) {
    this.tag = tag; this.children = []; this.parent = null; this.dataset = {}; this.attrs = {}; this.text = ''
    this.isConnected = true; this.hidden = false; this.style = {}; this.listeners = {}; this.clientWidth = 816; this.clientHeight = 412
    const names = new Set()
    this.classList = {
      toggle: (c, on) => { const want = on === undefined ? !names.has(c) : on; want ? names.add(c) : names.delete(c); return want },
      contains: (c) => names.has(c), add: (c) => names.add(c), remove: (c) => names.delete(c),
    }
    Object.defineProperty(this, 'className', { get: () => [...names].join(' '), set: (v) => { names.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => names.add(c)) } })
  }
  // as in a real page: every element has a `slot`, and it keeps only text
  get slot() { return this._slot ?? '' }
  set slot(v) { this._slot = String(v) }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join('') }
  set textContent(v) { this.text = String(v); this.children = [] }
  set innerHTML(v) { this.html = v; this.children = [] }
  append(...kids) { for (const k of kids) { k.remove?.(); k.parent = this; this.children.push(k) } }
  insertBefore(k, ref) { k.remove?.(); k.parent = this; const i = this.children.indexOf(ref); this.children.splice(i < 0 ? this.children.length : i, 0, k) }
  replaceChildren(...kids) { this.children = []; this.append(...kids) }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((c) => c !== this); this.parent = null } }
  setAttribute(k, v) { this.attrs[k] = String(v) }
  addEventListener(type, fn) { this.listeners[type] = fn }
  getBoundingClientRect() { return { width: this.tag === 'span' ? 40 * 7.8 : 0 } }
  all(cls) { return this.children.flatMap((c) => [...(c.classList.contains(cls) ? [c] : []), ...c.all(cls)]) }
  querySelector(sel) { return this.all(sel.slice(1))[0] || null }
  querySelectorAll(sel) { return this.all(sel.slice(1)) }
}
const listeners = {}
globalThis.document = {
  head: { append() {} },
  querySelector: () => null,
  createElement: (tag) => new Node(tag),
  createTextNode: (text) => Object.assign(new Node('#text'), { text }),
  addEventListener: (type, fn) => { listeners[type] = fn },
  removeEventListener: () => {},
}
globalThis.getComputedStyle = () => ({ backgroundColor: 'rgb(8,9,12)', color: 'rgb(230,230,230)', getPropertyValue: () => '#e0a05c' })
globalThis.ResizeObserver = class { observe() {} }
globalThis.addEventListener = () => {}

const store = new Map()
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) }
globalThis.location = { origin: 'http://127.0.0.1:8780' }
globalThis.window = { open() {} }
const { terminalView, gridFor, commandsIn } = await import('../ui/terminal.js')
const { workArea } = await import('../ui/workarea.js')

class FakeTerminal {
  constructor(opts) { this.opts = opts; this.cols = 100; this.rows = 30; this.out = []; FakeTerminal.made.push(this) }
  open(box) { this.box = box }
  onData(fn) { this.send = fn }
  write(d) { this.out.push(d) }
  resize(c, r) { this.cols = c; this.rows = r }
  focus() {}
}
FakeTerminal.made = []

function fakeDoor() {
  const door = { made: 0, created: [], written: [], sized: [], data: null, exit: null,
    create: async (opts) => { door.created.push(opts); return { ok: true, id: ++door.made, shell: 'pwsh' } },
    write: (id, d) => door.written.push([id, d]), resize: (id, c, r) => door.sized.push([id, c, r]), kill() {},
    onData: (fn) => { door.data = fn }, onExit: (fn) => { door.exit = fn } }
  return door
}
const NOTES = [
  { id: 'a', who: 'you', text: 'run the tests' },
  { id: 'b', who: 'tool', tool: 'Read', text: 'src/a.js', out: '' },
  { id: 'c', who: 'tool', tool: 'Bash', text: 'npm test', out: 'line\n✓ 86 passed', ok: true },
  { id: 'd', who: 'tool', tool: 'command_execution', text: 'git status', out: '', ok: false },
]
const tick = () => new Promise((r) => setTimeout(r, 0))

test('the grid follows the box, on the font cell', () => {
  assert.deepEqual(gridFor(780, 375, { w: 7.8, h: 17 }), { cols: 100, rows: 22 })
  assert.equal(gridFor(780, 375, null), null)
  assert.deepEqual(gridFor(10, 10, { w: 7.8, h: 17 }), { cols: 20, rows: 5 })
})

test('only commands are the agent\'s commands', () => {
  assert.deepEqual(commandsIn(NOTES).map((c) => c.text), ['npm test', 'git status'])
})

test('no door: it says so, and starts nothing', () => {
  const v = terminalView(async () => ({ notes: NOTES }), 'm', { door: null })
  assert.match(v.textContent, /app window/)
  assert.equal(v.all('tm-term').length, 0)
})

test('the agent\'s commands are listed; "Put in terminal" types one with no Enter', async () => {
  const door = fakeDoor()
  const v = terminalView(async () => ({ notes: NOTES }), 'm', { door, Terminal: FakeTerminal, name: 'Coder' })
  await tick()
  const rows = v.all('tm-cmd')
  assert.equal(rows.length, 2)
  assert.ok(rows[1].classList.contains('tm-bad'))
  rows[0].querySelector('.tm-put').listeners.click()
  await tick(); await tick()
  assert.equal(door.made, 1)
  assert.deepEqual(door.written.at(-1), [1, 'npm test'])
  assert.doesNotMatch(door.written.at(-1)[1], /[\r\n]/)
})

test('the Work page: the terminal view holds the steps beside it, and gives them back', async () => {
  // Found on Electron, not here: the holder was named `slot`, which a real element keeps as text.
  globalThis.grooTerminal = fakeDoor()
  try {
    const page = workArea(async () => ({ notes: NOTES }), 'm', { name: 'Coder', Terminal: FakeTerminal })
    const [seg, body] = page.children
    const tab = (n) => seg.children.find((b) => b.textContent === n)
    tab('Terminal').listeners.click()
    const steps = page.all('wk')[0]
    assert.ok(steps.parent.classList.contains('tm-left'))
    assert.equal(steps.hidden, false)
    tab('Steps').listeners.click()
    assert.equal(steps.parent, body)
  } finally { delete globalThis.grooTerminal }
})

test('opening starts a shell; its output lands in it; its size goes to the shell', async () => {
  const door = fakeDoor()
  FakeTerminal.made = []
  const v = terminalView(async () => ({ notes: [] }), 'm', { door, Terminal: FakeTerminal })
  v.opened()
  await tick(); await tick()
  assert.equal(FakeTerminal.made.length, 1)
  door.data({ id: 1, data: 'PS C:\\> ' })
  assert.deepEqual(FakeTerminal.made[0].out, ['PS C:\\> '])
  assert.deepEqual(door.sized.at(-1), [1, 102, 23])
  FakeTerminal.made[0].send('dir\r')
  assert.deepEqual(door.written.at(-1), [1, 'dir\r'])
  door.exit({ id: 1, code: 0 })
  FakeTerminal.made[0].send('x')
  assert.deepEqual(door.written.at(-1), [1, 'dir\r'])
})

test('every shell of an agent starts in its folder; two agents keep their own folders', async () => {
  const one = fakeDoor(), two = fakeDoor()
  const a = terminalView(async () => ({ notes: [] }), 'one', { cwd: 'C:/fixture/One', door: one, Terminal: FakeTerminal })
  const b = terminalView(async () => ({ notes: [] }), 'two', { cwd: 'C:/fixture/Two', door: two, Terminal: FakeTerminal })
  a.opened(); b.opened()
  await tick(); await tick()
  a.querySelector('.tm-plus').listeners.click()
  await tick()
  assert.deepEqual(one.created.map((o) => o.cwd), ['C:/fixture/One', 'C:/fixture/One'])
  assert.deepEqual(two.created.map((o) => o.cwd), ['C:/fixture/Two'])
})

test('opening Terminal through Work keeps the agent folder through the view switch', async () => {
  const door = fakeDoor()
  globalThis.grooTerminal = door
  try {
    const page = workArea(async () => ({ notes: [] }), 'coach', { cwd: 'C:/fixture/Coach', Terminal: FakeTerminal })
    page.children[0].children.find((b) => b.textContent === 'Terminal').listeners.click()
    await tick(); await tick()
    assert.equal(door.created[0].cwd, 'C:/fixture/Coach')
  } finally { delete globalThis.grooTerminal }
})
