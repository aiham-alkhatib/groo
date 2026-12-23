import { test } from 'node:test'
import assert from 'node:assert/strict'
import { railPages, PAGES, DEV_PAGES } from '../ui/rail.js'
import { STARTERS } from '../ui/starters.js'

test('an unspecified role has no unused Files or Work page', () => {
  for (const rail of [undefined, [], ['nothing'], ['work', 'files', 'profile']]) assert.deepEqual(railPages(rail), [])
})
test('programming keeps its files and full work page', () => {
  const code = ['plugins', 'connectors', 'skills', 'files', 'profile']
  for (const developer of [false, true]) assert.deepEqual(railPages(code, { developer }), ['plugins', 'connectors', 'skills', 'work', 'files'])
})
test('developer mode adds developer pages once without changing the role', () => {
  assert.deepEqual(railPages([], { developer: true }), DEV_PAGES)
  assert.deepEqual(railPages(['skills'], { developer: true }), ['skills', 'plugins', 'connectors', 'work', 'files'])
})
test('all starter pages remain known and profiles stay in settings', () => {
  for (const starter of STARTERS) {
    for (const p of starter.rail || []) assert.ok(PAGES.includes(p))
    for (const developer of [false,true]) assert.ok(!railPages(starter.rail,{developer}).includes('profile'))
  }
})
