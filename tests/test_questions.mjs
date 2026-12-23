import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cleanQuestion, isOtherOption } from '../ui/questions.js'
import { taskMood, moodFor } from '../ui/facts.js'

test('personal facts do not inherit old model recommendations; real choices can have one', () => {
  const options = [{ label: 'Beginner' }, { label: 'Intermediate (recommended)' }]
  assert.equal(cleanQuestion({ q: 'Experience?', options }).options[1].label, 'Intermediate')
  assert.equal(cleanQuestion({ q: 'Experience?', kind: 'fact', options }).options[1].label, 'Intermediate')
  const choice = cleanQuestion({ q: 'Approach?', kind: 'choice', options }).options
  assert.equal(choice[1].label, 'Intermediate')
  assert.equal(choice[1].recommended, true)
  assert.equal('recommended' in choice[0], false)
})
test('the recommendation tag never reaches the screen, in any language, and a fact cannot carry the flag', () => {
  for (const tag of ['(recommended)', '(Recommended)', '(مقترح)', '(الأنسب)']) {
    const [one] = cleanQuestion({ q: '?', kind: 'choice', options: [{ label: `خيار ${tag}` }, { label: 'B' }] }).options
    assert.equal(one.label, 'خيار', tag)
    assert.equal(one.recommended, true, tag)
  }
  const [fact] = cleanQuestion({ q: '?', kind: 'fact', options: [{ label: 'A', recommended: true }, { label: 'B' }] }).options
  assert.equal('recommended' in fact, false)
})
test('the panel owns exactly one free-form row, in either language', () => {
  for (const label of ['Other', 'Something else...', 'Something else…', '\u0634\u064a\u0621 \u0622\u062e\u0631', '\u0634\u064a \u062a\u0627\u0646\u064a']) assert.ok(isOtherOption(label), label)
  const q = cleanQuestion({ q: '?', options: [{ label: 'A' }, { label: 'B' }, { label: 'Something else…' }] })
  assert.deepEqual(q.options.map((o) => o.label), ['A', 'B'])
  assert.equal(isOtherOption('Other equipment at the gym'), false)
})
test('waiting and failure use the glass scene moods, scoped to the current run', () => {
  assert.equal(moodFor({ working: true, waiting: true }), 'waiting')
  const ended = { id: 'r1', minion: 'a', state: 'failed' }
  assert.equal(taskMood(ended, 'a', 'r1'), 'failed')
  assert.equal(taskMood(ended, 'b', 'r1'), '')
  assert.equal(taskMood(ended, 'a', 'r2'), '')
  assert.equal(taskMood(ended, 'a', null), '')
  assert.equal(taskMood({ ...ended, state: 'cancelled' }, 'a', 'r1'), 'cancelled')
})
