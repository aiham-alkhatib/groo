/* The empty page and the error, one shape on every page (ui/emptystate.js).

   Every page has a drawing that says "nothing yet" with the add button under it, a drawing of its own for each (the same drawing everywhere loses its point), and an error with a
   shape of its own. As more pages take the block, a page that names a drawing that does not exist falls
   back to the files drawing in silence. So: every kind a module asks for is one emptystate.js draws, every
   drawing is asked for somewhere, the text the block shows comes from the book, and the drawing stands
   still for anyone who asked the system for less motion. Read-only, no browser.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const UI = join(ROOT, 'ui')
const block = readFileSync(join(UI, 'emptystate.js'), 'utf8')
const css = readFileSync(join(UI, 'layout.css'), 'utf8')
const en = readFileSync(join(UI, 'lang', 'en.js'), 'utf8')
const ar = readFileSync(join(UI, 'lang', 'ar.js'), 'utf8')
const modules = readdirSync(UI).filter((f) => f.endsWith('.js') && f !== 'emptystate.js')
  .map((f) => [f, readFileSync(join(UI, f), 'utf8')])

const drawings = [...block.slice(block.indexOf('const DRAW'), block.indexOf('\n}\n', block.indexOf('const DRAW')))
  .matchAll(/^ {2}([a-z]+): `/gm)].map((m) => m[1])
const asked = modules.flatMap(([f, src]) => [...src.matchAll(/emptyState\(\{\s*kind:\s*'([a-z]+)'/g)].map((m) => [f, m[1]]))

test('every drawing a page asks for is one the block draws', () => {
  assert.ok(drawings.length >= 5, `read ${drawings.length} drawings from emptystate.js`)
  const missing = asked.filter(([, k]) => !drawings.includes(k)).map(([f, k]) => `${f}: ${k}`)
  assert.deepEqual(missing, [], 'a page names a drawing emptystate.js does not have')
})

test('the error drawing is the error page\'s own, not an empty page\'s', () => {
  assert.ok(drawings.includes('broken'))
  assert.deepEqual(asked.filter(([, k]) => k === 'broken'), [], 'an empty page uses the error drawing')
})

test('the words the block shows are in both books', () => {
  const keys = [...block.matchAll(/\bt\('([a-z.-]+)'\)/g)].map((m) => m[1])
  assert.ok(keys.length >= 3)
  for (const key of keys) {
    assert.ok(en.includes(`"${key}":`), `${key} is not in en.js`)
    assert.ok(ar.includes(`"${key}":`), `${key} is not in ar.js`)
  }
})

test('the drawing stands still for less motion', () => {
  const start = css.indexOf('/* ---- the empty page and the error')
  assert.ok(start >= 0)
  const part = css.slice(start, css.indexOf('/* ----', start + 10) > 0 ? css.indexOf('/* ----', start + 10) : undefined)
  assert.match(part, /prefers-reduced-motion: reduce[\s\S]*\.es-art\.draw \.ln:not\(\.dash\) \{ animation: none/)
})
