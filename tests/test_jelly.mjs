// The ball's body (ui/jelly.js).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { makeBody } from '../ui/jelly.js'

const run = (b, seconds, size = { W: 1440, H: 900 }) => {
  let most = 0
  for (let f = 0; f < seconds * 60; f++) { b.step(1 / 60, size); most = Math.max(most, Math.abs(b.squash[0])) }
  return most
}

test('it gets where it is sent and settles there', () => {
  const b = makeBody()
  b.setShift(700); b.setZoom(0.6)
  run(b, 6)
  assert.ok(Math.abs(b.shift - 700) < 1, `shift ${b.shift}`)
  assert.ok(Math.abs(b.zoom - 0.6) < 0.01, `zoom ${b.zoom}`)
  assert.ok(Math.abs(b.squash[0]) < 0.005 && Math.abs(b.lag[0]) < 1, 'still shaking after six seconds')
})

test('moving left shakes it exactly like moving right -- the first version squashed one way and stretched the other', () => {
  const right = makeBody(), left = makeBody()
  right.setShift(600); left.setShift(-600)
  for (let f = 0; f < 90; f++) {
    right.step(1 / 60, { W: 1440, H: 900 }); left.step(1 / 60, { W: 1440, H: 900 })
    assert.ok(Math.abs(right.squash[0] - left.squash[0]) < 1e-9, `frame ${f}`)
    assert.ok(Math.abs(right.lag[0] + left.lag[0]) < 1e-9, `frame ${f}: the centre should swing the mirror way`)
  }
})

test('a real move shakes it visibly, but never past its limit', () => {
  const b = makeBody()
  b.setShift(700)
  const most = run(b, 2)
  assert.ok(most > 0.05, `barely moves: ${most}`)
  assert.ok(most < 0.3, `too much: ${most}`)
})

test('it leans after the mouse, a little and no further than the limit', () => {
  const b = makeBody()
  b.setPointer({ x: 1440, y: 450 })
  run(b, 4)
  assert.ok(b.nudge[0] > 8 && b.nudge[0] <= 25, `lean ${b.nudge[0]}`)
  b.setPointer(null)
  run(b, 6)
  assert.ok(Math.abs(b.nudge[0]) < 1, 'it should come back when the mouse leaves')
})

test('reduced motion: the same place, no overshoot, no change of shape', () => {
  const b = makeBody({ calm: true })
  b.setShift(700); b.setPointer({ x: 0, y: 0 })
  let over = 0
  for (let f = 0; f < 360; f++) { b.step(1 / 60, { W: 1440, H: 900 }); over = Math.max(over, b.shift - 700) }
  assert.equal(b.squash[0], 0); assert.equal(b.lag[0], 0); assert.equal(b.nudge[0], 0)
  assert.ok(over < 0.5, `overshoot ${over}`)
})

test('next to the window edge the drawn ball never goes past it, overshoot and lean included', () => {
  const b = makeBody()
  const W = 1440, H = 860
  b.setShift(490)                               // the free space runs to the right edge (menu left, book centre)
  b.setPointer({ x: W - 2, y: H / 2 })          // and the mouse is out there too
  let far = 0
  for (let f = 0; f < 6 * 60; f++) {
    b.step(1 / 60, { W, H })
    const R = 0.21 * H * b.zoom * (1 + Math.max(0, b.squash[0]))
    far = Math.max(far, W / 2 + b.view + b.offset[0] + R)
  }
  assert.ok(far <= W, `out by ${(far - W).toFixed(1)} px`)
  assert.ok(Math.abs(b.shift - 490) < 1, 'the springs underneath still arrive')
})

test('the small ball sits on a mic by the window edge, not pushed onto the button beside it', () => {
  // with the menu dragged right, the notebook full screen on the left and the edges
  // stuck to the window (), the ball sat on the attach button. The mic's middle was 31 px in
  // and the edge guard reckoned with a 40 px radius the small ball does not have (measured: it held it at 52).
  const size = { W: 1100, H: 560 }
  const b = makeBody()
  const mic = { x: 31, d: 32 * 1.15 }
  b.setShift(mic.x - size.W / 2); b.setZoom(mic.d / (0.418 * size.H)); b.jump()
  run(b, 3, size)
  const drawn = size.W / 2 + b.view + b.offset[0]
  assert.ok(Math.abs(drawn - mic.x) < 1.5, `drawn at ${drawn.toFixed(1)}, the mic is at ${mic.x}`)
  assert.ok(drawn - mic.d / 2 >= 0, 'and still inside the window')
})
