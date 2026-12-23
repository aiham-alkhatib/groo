// The eye's one state and its one cancel (desktop/eye-state.js).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { makeEyeState, STATES, allowed } = require('../desktop/eye-state.js')

function track() {
  const seen = []
  const eye = makeEyeState({ onChange: (s) => seen.push(s) })
  return { eye, seen }
}

test('a turn: thinking, a picture, thinking, answered', () => {
  const { eye, seen } = track()
  eye.begin()
  assert.ok(eye.go('thinking'))
  assert.ok(eye.go('capturing'))
  assert.ok(eye.go('thinking'))
  assert.ok(eye.go('idle'))
  assert.deepEqual(seen, ['thinking', 'capturing', 'thinking', 'idle'])
  assert.equal(eye.signal, null, 'the turn outlived its answer')
})

test('a move the table does not allow changes nothing', () => {
  const { eye, seen } = track()
  assert.equal(eye.go('capturing'), false, 'a picture with no question')
  assert.equal(eye.go('speaking'), false)
  assert.equal(eye.go('cancelled'), false, 'idle has nothing to end')
  assert.equal(eye.go('nonsense'), false)
  eye.go('thinking')
  assert.equal(eye.go('source_lost'), false, 'the window can only be lost while a picture is taken')
  assert.equal(eye.state, 'thinking')
  assert.deepEqual(seen, ['thinking'])
})

test('one cancel reaches every step of the turn, and the turn ends in idle', () => {
  const { eye, seen } = track()
  const signal = eye.begin()
  eye.go('thinking')
  let heard = 0
  signal.addEventListener('abort', () => { heard += 1 })
  eye.cancel()
  assert.ok(signal.aborted)
  assert.equal(heard, 1)
  assert.equal(eye.state, 'idle')
  assert.deepEqual(seen.slice(-2), ['cancelled', 'idle'])
  eye.cancel()
  assert.equal(heard, 1, 'a second cancel did something')
})

test('a new turn cancels the one before', () => {
  const { eye } = track()
  const first = eye.begin()
  eye.go('thinking')
  eye.go('capturing')
  const second = eye.begin()
  assert.ok(first.aborted, 'the old turn went on')
  assert.ok(!second.aborted)
  assert.equal(eye.state, 'idle')
  assert.ok(eye.go('thinking'))
})

test('the window gone while a picture is taken ends the turn as source_lost', () => {
  const { eye, seen } = track()
  const signal = eye.begin()
  eye.go('thinking')
  eye.go('capturing')
  assert.ok(eye.go('source_lost'))
  assert.ok(signal.aborted)
  assert.equal(eye.state, 'idle')
  assert.deepEqual(seen.slice(-2), ['source_lost', 'idle'])
})

test('a failure ends the turn too', () => {
  const { eye } = track()
  const signal = eye.begin()
  eye.go('thinking')
  assert.ok(eye.go('failed'))
  assert.ok(signal.aborted)
  assert.equal(eye.state, 'idle')
})

test('the voice has its place already, and every end goes back to idle only', () => {
  assert.ok(STATES.includes('listening') && STATES.includes('speaking') && STATES.includes('pointing'))
  assert.ok(allowed('idle', 'listening') && allowed('listening', 'thinking') && allowed('thinking', 'speaking'))
  for (const end of ['cancelled', 'failed', 'source_lost']) {
    for (const s of STATES) assert.equal(allowed(end, s), s === 'idle', `${end} -> ${s}`)
  }
})
