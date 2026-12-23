/* The first run (ui/firstrun.js) --.

   A draft saved on the creation page is a minion in the registry with a mark. The first run used to
   end as soon as the registry held anyone, so saving a draft, going back to the folder and pressing
   on dropped them into the panel with an agent that was never made. A family is a finished agent. */

import { test } from 'node:test'
import assert from 'node:assert/strict'

import { finished, needsFirstRun } from '../ui/firstrun.js'

test('a draft alone is not a family', () => {
  assert.equal(finished([{ id: 'a', draft: true }]), false)
  assert.equal(finished([]), false)
  assert.equal(finished(undefined), false)
})

test('one finished agent is a family, drafts or not', () => {
  assert.equal(finished([{ id: 'a', draft: true }, { id: 'b', draft: false }]), true)
  assert.equal(finished([{ id: 'b' }]), true)
})

/* a draft in a chosen home opens the panel, with the draft in the row, instead of the
   sheet on every opening. */
test('a draft in a chosen home opens the panel, not the first run', () => {
  assert.equal(needsFirstRun({ home: { set: true }, minions: [{ id: 'dana', draft: true }] }), false)
})

test('no home, or a home with nobody in it, is still the first run', () => {
  assert.equal(needsFirstRun({ home: { set: false }, minions: [{ id: 'dana', draft: true }] }), true)
  assert.equal(needsFirstRun({ home: { set: true }, minions: [] }), true)
  assert.equal(needsFirstRun({ home: undefined, minions: undefined }), true)
})

test('a finished agent is never the first run, home or not', () => {
  assert.equal(needsFirstRun({ home: { set: false }, minions: [{ id: 'b' }] }), false)
})
