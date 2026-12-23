/* activity.js on the English page: the same sentences as test_activity.mjs checks in
   Arabic, in the English book's words -- node has no page, so this file is the English one. */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import { summarize, outcome, step } from '../ui/activity.js'

test('one step, several of a kind, and what the turn did', () => {
  assert.equal(step('Edit', 'glass.js'), 'Editing glass.js')
  const reads = ['a.js', 'b.js', 'c.js'].map((detail) => ({ tool: 'Read', detail }))
  assert.equal(summarize(reads), 'Reading project files… (3)')
  const writes = ['a.js', 'b.js', 'c.js', 'd.js'].map((detail) => ({ tool: 'Edit', detail }))
  assert.equal(outcome(writes), 'Edited 4 files')
  assert.equal(outcome(writes.slice(0, 1)), 'Edited a.js')
})
