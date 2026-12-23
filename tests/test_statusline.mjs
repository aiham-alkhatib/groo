// The line above the composer (variant 1): what it says for each state.
import './arabic-page.mjs'      // this file checks the Arabic page's words and counting
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { statusFor, jobsLine } from '../ui/statusline.js'

test('nothing going on hides the line', () => {
  assert.equal(statusFor({}).state, '')
})

test('working without a step yet is thinking; with a step, the step is the word', () => {
  assert.deepEqual(statusFor({ facts: { working: true } }), { state: 'thinking', word: 'عم يفكّر…', tail: '' })
  const got = statusFor({ facts: { working: true }, doing: 'عم يعدّل glass.js', jobs: ['extract', 'sort'] })
  assert.deepEqual(got, { state: 'working', word: 'عم يعدّل glass.js', tail: 'مهمّتين بالخلفية' })
})

test('waiting for them wins over working', () => {
  assert.equal(statusFor({ facts: { working: true, waiting: true }, doing: 'x' }).state, 'waiting')
})

test('a question waits on their answer, a blocked tool on their permission', () => {
  assert.equal(statusFor({ facts: { waiting: true } }).word, 'مستنّي جوابك')
  assert.equal(statusFor({ facts: { waiting: true, permission: true } }).word, 'مستنّي إذنك')
})

test('only jobs: the first job is the word and the count says the rest', () => {
  assert.deepEqual(statusFor({ jobs: ['extract'] }), { state: 'working', word: 'عم يستخرج نصّ…', tail: '' })
  assert.equal(statusFor({ jobs: ['sort', 'extract', 'extract'] }).tail, '٣ مهام بالخلفية')
})

test('Arabic counts its nouns', () => {
  assert.equal(jobsLine(0), '')
  assert.equal(jobsLine(1), 'مهمة بالخلفية')
  assert.equal(jobsLine(2), 'مهمّتين بالخلفية')
  assert.equal(jobsLine(11), '١١ مهمة بالخلفية')
})
