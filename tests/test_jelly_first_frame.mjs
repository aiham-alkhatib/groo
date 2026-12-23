// A new ball is drawn where it is from its very first frame, when no time has passed yet (
// "for one frame the ball shows in the middle of the screen, then goes down").
import test from 'node:test'
import assert from 'node:assert/strict'
import { makeBody } from '../ui/jelly.js'

test('first frame (dt 0) works out what is drawn, without moving', () => {
  const b = makeBody()
  b.setShift(500); b.setLift(-300); b.setZoom(0.1); b.jump()
  b.step(0, { W: 1600, H: 900 })
  assert.equal(b.view, 500)
  assert.equal(b.shift, 500)
  assert.equal(b.lift, -300)
})
