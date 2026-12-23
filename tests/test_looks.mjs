/* A look comes off completely when another goes on (theme stage 1).

   Each look may bring its own mechanics, so the one promise the switcher makes is the one that is easy to
   break: nothing of the old look is left under the new one -- no sheet, no
   attribute, no listener its mechanics added. And a quick second switch while
   the first is still loading must not leave both half on.

   Run with: node --test "tests/*.mjs"
*/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// A data: URL has no folder, so the module's own './x.js' imports are pointed at ui/ first.
const beside = (text) => text.replace(/from '\.\/([\w-]+\.js)'/g,
  (_, file) => `from '${new URL(`../ui/${file}`, import.meta.url)}'`)
const source = beside(readFileSync(new URL('../ui/looks.js', import.meta.url), 'utf8'))
const { makeLooks, LOOKS, lookById, DEFAULT_LOOK } =
  await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'))

function fakeDoc({ failSheet = () => false } = {}) {
  const head = { children: [], append(el) { this.children.push(el); el.parent = this
    queueMicrotask(() => (failSheet(el.dataset.lookSheet) ? el.onerror?.() : el.onload?.())) } }
  return {
    head,
    documentElement: { dataset: {}, listeners: 0 },
    createElement: () => ({ dataset: {}, remove() { head.children = head.children.filter((c) => c !== this) } }),
  }
}

// Two built looks with mechanics, stand-ins for what stages 2-6 add.
function withLooks(...looks) {
  const saved = LOOKS.map((l) => ({ ...l }))
  for (const [id, fields] of looks) Object.assign(LOOKS.find((l) => l.id === id), fields)
  return () => saved.forEach((s, i) => { for (const k of Object.keys(LOOKS[i])) delete LOOKS[i][k]; Object.assign(LOOKS[i], s) })
}
// A selector list split at its own commas, not the ones inside:is or:not.
function splitTop(list) {
  const parts = []; let depth = 0; let at = 0
  for (let i = 0; i < list.length; i++) {
    if (list[i] === '(') depth++
    else if (list[i] === ')') depth--
    else if (list[i] === ',' && depth === 0) { parts.push(list.slice(at, i).trim()); at = i + 1 }
  }
  parts.push(list.slice(at).trim())
  return parts
}
function mechanics(root, log, name) {
  return { mount: ({ root: r }) => { r.listeners++; log.push(`mount ${name}`); return () => { r.listeners--; log.push(`undo ${name}`) } } }
}

test('a look not built yet is never applied: it falls back to the panel as it is', async () => {
  const doc = fakeDoc()
  const looks = makeLooks({ doc, load: async () => ({}) })
  assert.equal(lookById('orbit').id, DEFAULT_LOOK)
  assert.equal(await looks.apply('orbit'), DEFAULT_LOOK)
  assert.equal(doc.documentElement.dataset.look, DEFAULT_LOOK)
  // The default may have a sheet of its own (Ink & Edge); the unbuilt one never does.
  assert.ok(![...doc.head.children].some((l) => String(l.href || '').includes('orbit')))
  assert.ok(doc.head.children.length <= 1)
})

test('switching takes the old look off completely -- sheet, attribute and mechanics', async () => {
  const restore = withLooks(['ink', { soon: false, js: true }], ['rail', { soon: false, js: true }])
  try {
    const doc = fakeDoc(); const log = []
    const looks = makeLooks({ doc, load: async (url) => mechanics(doc.documentElement, log, url.match(/(\w+)\.js$/)[1]) })
    assert.equal(await looks.apply('ink'), 'ink')
    assert.deepEqual(doc.head.children.map((c) => c.dataset.lookSheet), ['ink'])
    assert.equal(doc.documentElement.listeners, 1)
    assert.equal(await looks.apply('rail'), 'rail')
    assert.deepEqual(doc.head.children.map((c) => c.dataset.lookSheet), ['rail'])
    assert.equal(doc.documentElement.dataset.look, 'rail')
    assert.equal(doc.documentElement.listeners, 1, 'ink\'s mechanics were undone')
    assert.equal(await looks.apply('hanging'), 'hanging')
    assert.equal(doc.head.children.length, 0)
    assert.equal(doc.documentElement.listeners, 0)
    assert.deepEqual(log, ['mount ink', 'undo ink', 'mount rail', 'undo rail'])
  } finally { restore() }
})

test('a second switch while the first still loads wins, and the first leaves nothing', async () => {
  // rail has mechanics of its own in LOOKS; here it is the plain one, so only ink waits on the slow load.
  const restore = withLooks(['ink', { soon: false, js: true }], ['rail', { soon: false, js: false }])
  try {
    const doc = fakeDoc(); const log = []
    let release
    const slow = new Promise((r) => { release = r })
    const looks = makeLooks({ doc, load: async () => { await slow; return mechanics(doc.documentElement, log, 'ink') } })
    const first = looks.apply('ink')
    const second = await looks.apply('rail')
    release()
    assert.equal(await first, 'rail')
    assert.equal(second, 'rail')
    assert.deepEqual(doc.head.children.map((c) => c.dataset.lookSheet), ['rail'])
    assert.equal(doc.documentElement.listeners, 0)
    assert.deepEqual(log, [], 'the dropped look never mounted')
  } finally { restore() }
})

test('a look whose sheet does not load leaves the one on screen as it was', async () => {
  const restore = withLooks(['ink', { soon: false }], ['rail', { soon: false, js: false }])
  try {
    const doc = fakeDoc({ failSheet: (id) => id === 'rail' }); const errors = []
    const looks = makeLooks({ doc, onError: (e) => errors.push(e) })
    await looks.apply('ink')
    assert.equal(await looks.apply('rail'), 'ink')
    assert.equal(doc.documentElement.dataset.look, 'ink')
    assert.deepEqual(doc.head.children.map((c) => c.dataset.lookSheet), ['ink'])
    assert.equal(errors.length, 1)
  } finally { restore() }
})

test('every look open to pick has its files, and every file speaks only under its own look', () => {
  for (const look of LOOKS.filter((l) => !l.soon)) {
    for (const [flag, ext] of [['css', 'css'], ['js', 'js']]) {
      if (!look[flag]) continue
      const text = readFileSync(new URL(`../ui/looks/${look.id}.${ext}`, import.meta.url), 'utf8')
      if (ext === 'css') {
        // Every rule outside @keyframes -- inside @media too -- is scoped to this look, or it changes the others.
        const bare = text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/@keyframes[^{]*\{(?:[^{}]*\{[^}]*\})*[^}]*\}/g, '')
        const preludes = [...bare.matchAll(/(?<=^|[{};])\s*([^{};]+?)\s*\{/g)].map((m) => m[1]).filter((p) => !p.startsWith('@'))
        assert.ok(preludes.length > 0)
        for (const sel of preludes) for (const part of splitTop(sel))
          assert.match(part, new RegExp(`^:root\\[data-look="${look.id}"\\]`), `${look.id}.css: ${part}`)
      }
    }
  }
})

test('the ids are safe to put in a path, and the server knows the same list', () => {
  for (const look of LOOKS) assert.match(look.id, /^[a-z]+$/)
  const py = readFileSync(new URL('../preferences.py', import.meta.url), 'utf8')
  const listed = py.match(/LOOKS = \(([^)]*)\)/)[1]
  assert.deepEqual(new Set(listed.match(/'([a-z]+)'/g).map((s) => s.slice(1, -1))), new Set(LOOKS.map((l) => l.id)))
})
