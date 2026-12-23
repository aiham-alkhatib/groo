/* The activity line (ui/activity.js).

   What must hold: the same step twice in a row is one line with a count, never two; several steps of
   one kind become the kind; a single step stays itself; two minions do not share a line; a new run
   starts a new story; and the end of a turn can say what it did.

   Run with: node --test "tests/*.mjs"
*/

import './arabic-page.mjs'      // activity.js still speaks Arabic only; its digits follow the page
import { test } from 'node:test'
import assert from 'node:assert/strict'

import { makeActivity, summarize, outcome, step, arabicNumber } from '../ui/activity.js'

test('the same tool on the same file, four times, is one line', () => {
  const activity = makeActivity()
  let line = ''
  for (let i = 0; i < 4; i += 1) line = activity.push('a', 'Read', 'glass.js', 'run-1')
  assert.equal(line, 'عم يقرأ glass.js')
  assert.equal(activity.steps('a').length, 1)
  assert.equal(activity.count('a'), 4)
})

test('searching the web is never called reading the project files', () => {
  // video: four minutes of web searches said over an empty folder.
  const line = summarize([{ tool: 'WebSearch', detail: 'jobs Berlin' }, { tool: 'WebFetch', detail: 'https://a.example' },
                          { tool: 'WebSearch', detail: 'jobs Hamburg' }])
  assert.ok(line.startsWith('يبحث في الإنترنت'), line)
  assert.ok(!line.includes('ملفات'), line)
})

test('different files of the same kind become the kind, with how many', () => {
  const activity = makeActivity()
  activity.push('a', 'Read', 'glass.js', 'run-1')
  activity.push('a', 'Read', 'scene.js', 'run-1')
  const line = activity.push('a', 'Grep', 'setMood', 'run-1')
  assert.match(line, /عم يقرأ ملفات المشروع/)
  assert.match(line, /٣/)
})

test('one step on its own is written as itself', () => {
  const activity = makeActivity()
  assert.equal(activity.push('a', 'Edit', 'glass.js', 'run-1'), 'عم يعدّل glass.js')
})

test('a write after reads is the write, not the reads', () => {
  const activity = makeActivity()
  activity.push('a', 'Read', 'one.js', 'run-1')
  activity.push('a', 'Read', 'two.js', 'run-1')
  assert.equal(activity.push('a', 'Edit', 'one.js', 'run-1'), 'عم يعدّل one.js')
})

test('two minions keep their own lines', () => {
  const activity = makeActivity()
  activity.push('a', 'Read', 'a.js', 'run-1')
  activity.push('b', 'Bash', 'npm test', 'run-2')
  assert.equal(activity.line('a'), 'عم يقرأ a.js')
  assert.equal(activity.line('b'), 'عم ينفّذ npm test')
})

test('a new run starts a new story for that minion', () => {
  const activity = makeActivity()
  activity.push('a', 'Read', 'a.js', 'run-1')
  activity.push('a', 'Read', 'b.js', 'run-1')
  assert.equal(activity.push('a', 'Read', 'c.js', 'run-2'), 'عم يقرأ c.js')
  assert.equal(activity.steps('a').length, 1)
})

test('what the turn did to the files, once it is over', () => {
  const activity = makeActivity()
  activity.push('a', 'Read', 'a.js', 'run-1')
  assert.equal(activity.outcome('a'), '')
  activity.push('a', 'Edit', 'a.js', 'run-1')
  assert.equal(activity.outcome('a'), 'عدّل a.js')
  activity.push('a', 'Edit', 'b.js', 'run-1')
  activity.push('a', 'Write', 'c.js', 'run-1')
  activity.push('a', 'Edit', 'd.js', 'run-1')
  assert.equal(activity.outcome('a'), 'عدّل ٤ ملفات')
})

test('nothing to say is an empty line, not a placeholder', () => {
  assert.equal(summarize([]), '')
  assert.equal(outcome([]), '')
  assert.equal(makeActivity().line('nobody'), '')
})

test('a panel note is shown as written', () => {
  const activity = makeActivity()
  assert.equal(activity.say('a', 'ضغطت المحادثة'), 'ضغطت المحادثة')
})

test('the small pieces', () => {
  assert.equal(step('Read', 'x.js'), 'عم يقرأ x.js')
  assert.equal(step('Unknown', ''), 'Unknown')
  assert.equal(arabicNumber(12), '١٢')
})
