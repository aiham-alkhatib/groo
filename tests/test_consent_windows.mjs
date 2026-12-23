/* The windows that guard something: the approval sheet, giving a connector as ✓/✕ rows with a tag,
   and running a skill open by holding a button.

   What these hold, read from the source (no browser here):
   - running open has no box to tick, and its yes is only the timer a full hold starts;
   - Enter in an asking window does not answer yes from another button in it;
   - giving a connector asks through the rows;
   - every word these windows show is in both books.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const read = (...p) => readFileSync(join(ROOT, ...p), 'utf8')
const ask = read('ui', 'ask.js')
const layout = read('ui', 'layout.js')
const approve = read('ui', 'approve.js')
const books = { en: read('ui', 'lang', 'en.js'), ar: read('ui', 'lang', 'ar.js') }
const value = (book, key) => (book.match(new RegExp(`^\\s*"${key.replace(/\./g, '\\.')}":\\s*"((?:[^"\\\\]|\\\\.)*)"`, 'm')) || [])[1]
const body = (src, name) => {
  const at = src.indexOf(`function ${name}(`)
  assert.ok(at >= 0, `${name} is defined`)
  return src.slice(at, src.indexOf('\n}\n', at))
}

test('running a skill open: no box to tick, the yes is a full hold', () => {
  const open = body(ask, 'confirmOpen')
  assert.doesNotMatch(open, /checkbox/, 'no box to tick')
  assert.match(open, /setTimeout\(\(\) => close\(true\), HOLD\)/, 'a full hold answers yes')
  assert.equal((open.match(/close\(true\)/g) || []).length, 1, 'and nothing else does')
  const hold = Number((ask.match(/export const HOLD = (\d+)/) || [])[1])
  assert.ok(hold >= 1000, `held long enough not to happen by accident (${hold} ms)`)
  assert.match(open, /pointerleave/, 'sliding off the button lets go')
  assert.match(open, /no\.focus\(\)/, 'the focus starts on no')
  assert.match(layout, /confirmOpen\(wrap, one\.name\)/, 'the skill page asks through it')
})

test('Enter does not answer yes from another button in the window', () => {
  const win = body(ask, 'askWindow')
  assert.match(win, /event\.target !== yes/)
  assert.match(win, /!careful && !other/)
})

test('giving a connector asks with rows', () => {
  assert.match(layout, /confirmLimits\(wrap, \{ \.\.\.giveLimits\(item, m\)/)
})

test('every word the windows show is in both books', () => {
  const keys = new Set([...`${ask}\n${layout}\n${approve}`.matchAll(/t\(['`]((?:approve|layout\.connectors|layout\.skills|help\.skills)\.[a-z.-]+)['`]/g)].map((m) => m[1]))
  for (const key of ['layout.connectors.give-use', 'layout.connectors.give-never', 'layout.connectors.give-maker',
                     'layout.skills.open-ask', 'layout.skills.open-hold', 'help.skills.open']) keys.add(key)
  for (const key of keys) {
    for (const [lang, book] of Object.entries(books)) assert.ok(value(book, key) !== undefined, `${lang} has ${key}`)
  }
})
