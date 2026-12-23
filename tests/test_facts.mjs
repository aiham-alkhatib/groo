/* What a minion is doing, as facts (ui/facts.js).

   What must hold: working and speaking are both allowed at once and the ball shows both; the voice
   stopping does not stop the work; a question leaves it waiting, which is not idle; and an event
   that only carries the old single word still reads correctly.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'

import { NOTHING, factsFrom, oneWord, moodFor, doingWord } from '../ui/facts.js'

test('a minion can work and speak at the same moment', () => {
  const facts = factsFrom({ minion: 'a', working: true, speaking: true })
  assert.equal(facts.working, true)
  assert.equal(facts.speaking, true)
  assert.equal(moodFor(facts), 'thinking_speaking')
})

test('the voice stopping leaves the work running', () => {
  const working = factsFrom({ minion: 'a', working: true, speaking: true })
  const quiet = factsFrom({ minion: 'a', working: true, speaking: false }, working)
  assert.equal(quiet.working, true)
  assert.equal(moodFor(quiet), 'thinking')
})

test('the work ending leaves the voice playing', () => {
  const talking = factsFrom({ minion: 'a', working: false, speaking: true })
  assert.equal(moodFor(talking), 'speaking')
  assert.equal(oneWord(talking), 'speaking')
})

test('waiting for an answer is its own state, and it is not idle', () => {
  const waiting = factsFrom({ minion: 'a', working: false, waiting: true, run_state: 'waiting_user' })
  assert.equal(oneWord(waiting), 'waiting')
  assert.equal(moodFor(waiting), 'waiting')
  assert.equal(doingWord(waiting), 'waiting')
})

test('a run that says waiting_user is waiting even if the flag is missing', () => {
  const waiting = factsFrom({ minion: 'a', run_state: 'waiting_user' })
  assert.equal(waiting.waiting, true)
})

test('the ids of a run are remembered when an event does not repeat them', () => {
  const first = factsFrom({ minion: 'a', working: true, run_id: 'r1', run_state: 'running' })
  const next = factsFrom({ minion: 'a', speaking: true }, first)
  assert.equal(next.run_id, 'r1')
  assert.equal(next.run_state, 'running')
})

test('an old event with only the single word still reads', () => {
  assert.equal(factsFrom({ minion: 'a', state: 'thinking' }).working, true)
  assert.equal(factsFrom({ minion: 'a', state: 'speaking' }).speaking, true)
  assert.equal(factsFrom({ minion: 'a', state: 'listening' }).listening, true)
  assert.equal(oneWord(factsFrom({ minion: 'a', state: 'idle' })), 'idle')
})

test('listening while working preserves both as thinking_listening mood', () => {
  const heard = factsFrom({ minion: 'a', listening: true, working: true })
  assert.equal(oneWord(heard), 'listening')
  assert.equal(moodFor(heard), 'thinking_listening')
})

test('listening while waiting also yields thinking_listening mood', () => {
  const heard = factsFrom({ minion: 'a', listening: true, waiting: true })
  assert.equal(oneWord(heard), 'listening')
  assert.equal(moodFor(heard), 'thinking_listening')
})

test('nothing at all is idle, and the row shows no mark', () => {
  assert.equal(oneWord(NOTHING), 'idle')
  assert.equal(moodFor(NOTHING), 'idle')
  assert.equal(doingWord(NOTHING), '')
  assert.equal(doingWord(), '')
})

test('a working minion is marked in the row, speaking or not', () => {
  assert.equal(doingWord(factsFrom({ working: true })), 'working')
  assert.equal(doingWord(factsFrom({ speaking: true })), 'working')
})
