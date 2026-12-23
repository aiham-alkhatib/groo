/* The browser on Work (ui/browser.js).

   What must hold: only this computer loads in the frames; a page off it is a card that asks, and loads
   nothing; the panel itself never loads in its own frame; the servers a command printed become tabs and
   the newest opens; a file the agent wrote reloads the page and says which file; one size always stays on.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

class Node {
  constructor(tag) {
    this.tag = tag; this.children = []; this.parent = null; this.dataset = {}; this.attrs = {}; this.text = ''
    this.isConnected = true; this.hidden = false; this.value = ''; this.offsetWidth = 1; this.listeners = {}
    const names = new Set()
    this.classList = {
      toggle: (c, on) => { const want = on === undefined ? !names.has(c) : on; want ? names.add(c) : names.delete(c); return want },
      contains: (c) => names.has(c), add: (c) => names.add(c), remove: (c) => names.delete(c),
    }
    Object.defineProperty(this, 'className', { get: () => [...names].join(' '), set: (v) => { names.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => names.add(c)) } })
  }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join('') }
  set textContent(v) { this.text = String(v); this.children = [] }
  set innerHTML(v) { this.html = v; this.children = [] }
  get firstChild() { return this.children[0] || null }
  append(...kids) { for (const k of kids) { k.remove?.(); k.parent = this; this.children.push(k) } }
  replaceChildren(...kids) { for (const c of this.children) c.parent = null; this.children = []; this.append(...kids) }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((c) => c !== this); this.parent = null } }
  setAttribute(k, v) { this.attrs[k] = String(v) }
  getAttribute(k) { return this.attrs[k] ?? null }
  addEventListener(type, fn) { this.listeners[type] = fn }
  all(cls) { return this.children.flatMap((c) => [...(c.classList.contains(cls) ? [c] : []), ...c.all(cls)]) }
  tags(tag) { return this.children.flatMap((c) => [...(c.tag === tag ? [c] : []), ...c.tags(tag)]) }
  querySelector(sel) { return this.all(sel.slice(1))[0] || null }
}
const listeners = {}
const opened = []
globalThis.document = {
  createElement: (tag) => new Node(tag),
  createTextNode: (text) => Object.assign(new Node('#text'), { text }),
  addEventListener: (type, fn) => { listeners[type] = fn },
  removeEventListener: () => {},
}
globalThis.window = { open: (...a) => opened.push(a) }
const store = new Map()
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) }
globalThis.location = { origin: 'http://127.0.0.1:8780' }

const { pageAddress, serversIn, browserPage } = await import('../ui/browser.js')
const OWN = 'http://127.0.0.1:8780'

test('this computer loads; the rest is off it; the panel itself and non-pages are not addresses', () => {
  for (const [text, url] of [['5173', 'http://localhost:5173/'], ['localhost:4000/docs', 'http://localhost:4000/docs'],
    ['http://127.0.0.1:3000', 'http://127.0.0.1:3000/'], ['shop.localhost:8080', 'http://shop.localhost:8080/']]) {
    const page = pageAddress(text, OWN)
    assert.equal(page.url, url, text)
    assert.equal(page.local, true, text)
  }
  for (const text of ['example.com', 'https://fonts.google.com/x', 'localhost.evil.com', '192.168.1.5:80', 'http://[::1]:5173']) {
    assert.equal(pageAddress(text, OWN)?.local, false, text)
  }
  for (const text of ['', '   ', 'javascript:alert(1)', 'file:///C:/x', 'http://user:pw@localhost:1', OWN, `${OWN}/api/notes`]) {
    assert.equal(pageAddress(text, OWN), null, text)
  }
})

test('servers come from what commands printed, one per host, the newest first', () => {
  const notes = [
    { out: '  VITE ready\n  ➜  Local:   http://localhost:5173/\n' },
    { out: 'api listening on http://127.0.0.1:4000.' },
    { out: 'see https://vitejs.dev/guide and http://localhost:5173/menu' },
    { out: `panel at ${OWN}/` },
  ]
  assert.deepEqual(serversIn(notes, OWN).map((s) => s.url), ['http://localhost:5173/menu', 'http://127.0.0.1:4000/'])
})

test('the hosts the page allows match the panel policy', () => {
  const server = readFileSync(new URL('../server.py', import.meta.url), 'utf8')
  const policy = server.match(/FRAME_SRC = \(([\s\S]*?)\)\r?\n/)[1]
  for (const host of ['localhost', '127.0.0.1', '*.localhost']) {
    assert.match(policy, new RegExp(`http://${host.replace(/[.*]/g, '\\$&')}:\\*`), host)
  }
  // no source that is any host: a bare *, a scheme alone, or *://
  assert.doesNotMatch(policy, /(^|[\s"])(\*|https?:|https?:\/\/\*)(?=[\s"]|$)|https?:\/\/\*(?!\.)|'unsafe/)
})

async function page(notes) {
  store.clear()
  const p = browserPage(async () => ({ notes }), 'minion-3')
  await new Promise((r) => setTimeout(r, 0))
  return p
}
const frames = (p) => p.tags('iframe')

test('a printed server opens by itself, in both sizes, sandboxed', async () => {
  const p = await page([{ out: 'Local: http://localhost:5173/' }])
  const [big, ph] = frames(p)
  assert.equal(big.src, 'http://localhost:5173/')
  assert.equal(ph.src, 'http://localhost:5173/')
  assert.equal(big.getAttribute('sandbox'), 'allow-scripts allow-same-origin allow-forms allow-modals')
  assert.doesNotMatch(big.getAttribute('sandbox'), /popups|top-navigation/)
  assert.equal(p.all('br-tab').length, 1)
})

test('a page off this computer loads nothing, and opens outside only on their press', async () => {
  const p = await page([])
  const form = p.querySelector('.br-url')
  form.children[1].value = 'fonts.google.com/specimen'
  form.listeners.submit({ preventDefault() {} })
  assert.equal(frames(p).length, 0)
  assert.ok(p.querySelector('.br-off'))
  assert.equal(opened.length, 0)
  p.querySelector('.br-off-go').listeners.click()
  assert.deepEqual(opened.at(-1), ['https://fonts.google.com/specimen', '_blank', 'noopener,noreferrer'])
})

test('a file the agent wrote reloads the page and names the file', async () => {
  const p = await page([{ out: 'http://localhost:5173/' }])
  for (const f of frames(p)) f.src = 'stale'
  listeners['work-step']({ detail: { type: 'activity', minion: 'minion-3', id: 'w', tool: 'Edit', detail: 'src/Hero.vue' } })
  listeners['work-step']({ detail: { type: 'tool-result', minion: 'minion-3', id: 'w', ok: true } })
  assert.deepEqual(frames(p).map((f) => f.src), ['http://localhost:5173/', 'http://localhost:5173/'])
  const pulse = p.querySelector('.br-pulse')
  assert.equal(pulse.hidden, false)
  assert.match(pulse.textContent, /Hero\.vue/)
})

test('one size always stays on', async () => {
  const p = await page([{ out: 'http://localhost:5173/' }])
  const big = p.querySelector('.br-desk'), ph = p.querySelector('.br-phone')
  ph.listeners.click()
  assert.equal(ph.getAttribute('aria-pressed'), 'false')
  big.listeners.click()
  assert.equal(big.getAttribute('aria-pressed'), 'true')
})
