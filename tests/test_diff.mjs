/* The notebook's diff: which lines an edit kept, removed and added (parity with Claude
   Code and Codex). Pure, so no browser.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { lineDiff, trimContext } from '../ui/diff.js'

const ops = (lines) => lines.map((l) => `${l.op}${l.text}`)

test('one changed line in the middle is one out and one in, the rest kept', () => {
  assert.deepEqual(ops(lineDiff('a\nb\nc', 'a\nB\nc')), [' a', '-b', '+B', ' c'])
})

test('an added line is only an addition', () => {
  assert.deepEqual(ops(lineDiff('a\nc', 'a\nb\nc')), [' a', '+b', ' c'])
})

test('a removed line is only a removal', () => {
  assert.deepEqual(ops(lineDiff('a\nb\nc', 'a\nc')), [' a', '-b', ' c'])
})

test('nothing before is all new, nothing after is all gone', () => {
  assert.deepEqual(ops(lineDiff('', 'x\ny')), ['+x', '+y'])
  assert.deepEqual(ops(lineDiff('x\ny', '')), ['-x', '-y'])
})

test('every line of both sides is accounted for, in order', () => {
  const before = 'one\ntwo\nthree\nfour\nfive', after = 'zero\none\nthree\nFOUR\nfive\nsix'
  const out = lineDiff(before, after)
  assert.deepEqual(out.filter((l) => l.op !== '+').map((l) => l.text), before.split('\n'))
  assert.deepEqual(out.filter((l) => l.op !== '-').map((l) => l.text), after.split('\n'))
})

test('a change too big to compare still shows every line, out then in', () => {
  const before = Array.from({ length: 600 }, (_, i) => `old ${i}`).join('\n')
  const after = Array.from({ length: 600 }, (_, i) => `new ${i}`).join('\n')
  const out = lineDiff(before, after)
  assert.equal(out.filter((l) => l.op === '-').length, 600)
  assert.equal(out.filter((l) => l.op === '+').length, 600)
})

test('kept lines far from a change fold to a gap', () => {
  const before = Array.from({ length: 20 }, (_, i) => `l${i}`).join('\n')
  const after = before.replace('l10', 'L10')
  const out = trimContext(lineDiff(before, after), 2)
  assert.deepEqual(ops(out), ['…', ' l8', ' l9', '-l10', '+L10', ' l11', ' l12', '…'])
})
