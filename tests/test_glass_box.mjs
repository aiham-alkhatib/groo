/* The box the ball's pass is scissored to (ui/ballbox.js).

   Since the picture is drawn in two passes -- the background small and blown up, the ball at the
   screen's own resolution over it -- the second pass is scissored to where the ball can be. Every
   test here is about the one way this can go wrong in a way nobody would call a performance bug:
   a box too small cuts a straight edge through the ball. So the box is checked to CONTAIN the
   ball's circle in every state it has (moved, lifted, zoomed, stretched by the voice), and the
   corner is checked to be scissor's -- from the bottom -- because getting that upside down would
   clip it only when the ball is off centre. */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ballBoxFor, holesBoxFor } from '../ui/ballbox.js'

const PANEL = { W: 1280, H: 720, cw: 1440, ch: 810 }      // a window at 1280x720, dpr 1.125

// where the ball's circle is on the canvas, in device pixels from the bottom left
const circle = (r, s) => {
  const kx = s.cw / s.W, ky = s.ch / s.H
  const rad = (r / 0.55) * 0.209 * s.H * (s.zoom ?? 1)
  const cx = s.W / 2 + (s.view ?? 0) + (s.offset?.[0] ?? 0)
  const cy = s.H / 2 - (s.lift ?? 0) - (s.offset?.[1] ?? 0)
  return { left: (cx - rad) * kx, right: (cx + rad) * kx, bottom: (s.H - cy - rad) * ky, top: (s.H - cy + rad) * ky }
}
const holds = (box, c, s) => {
  const inside = (v, lo, hi) => v <= lo || hi <= 0 || v >= hi   // clamped at the canvas edge counts
  assert.ok(box.x <= Math.max(0, c.left), `left: box ${box.x} > ball ${c.left}`)
  assert.ok(box.x + box.w >= Math.min(s.cw, c.right), `right: box ${box.x + box.w} < ball ${c.right}`)
  assert.ok(box.y <= Math.max(0, c.bottom), `bottom: box ${box.y} > ball ${c.bottom}`)
  assert.ok(box.y + box.h >= Math.min(s.ch, c.top), `top: box ${box.y + box.h} < ball ${c.top}`)
  return inside
}

test('at rest the box holds the whole ball, and is smaller than the canvas', () => {
  const s = { ...PANEL }
  const box = ballBoxFor(0.66, s)
  holds(box, circle(0.66, s), s)
  assert.ok(box.w < s.cw && box.h < s.ch, `the box is the whole canvas: ${box.w}x${box.h}`)
})

test('moved aside and lifted, the box goes with it -- measured from the bottom', () => {
  const s = { ...PANEL, view: -220, lift: 90, offset: [14, -8] }
  const box = ballBoxFor(0.66, s)
  holds(box, circle(0.66, s), s)
  // lifted on the page is HIGHER on the screen, which in scissor's corner is a LARGER y
  const middle = ballBoxFor(0.66, { ...PANEL, view: -220, offset: [14, -8] })
  assert.ok(box.y > middle.y, `lifted did not move the box up: ${box.y} vs ${middle.y}`)
})

test('the spikes of a loud voice are inside it: a larger reach, a larger box', () => {
  const s = { ...PANEL }
  const quiet = ballBoxFor(0.66, s), loud = ballBoxFor(1.1, s)
  assert.ok(loud.w > quiet.w && loud.h > quiet.h, 'the box did not grow with the reach')
  holds(loud, circle(1.1, s), s)
})

test('zoomed small or large, it still holds it', () => {
  for (const zoom of [0.2, 0.6, 1, 1.6]) {
    const s = { ...PANEL, zoom }
    holds(ballBoxFor(0.66, s), circle(0.66, s), s)
  }
})

test('pushed off the screen it is clamped to the canvas, never negative', () => {
  const s = { ...PANEL, view: -4000 }
  const box = ballBoxFor(0.66, s)
  assert.ok(box.x >= 0 && box.y >= 0 && box.w >= 0 && box.h >= 0, `outside the canvas: ${JSON.stringify(box)}`)
  assert.ok(box.x + box.w <= s.cw && box.y + box.h <= s.ch, `past the canvas: ${JSON.stringify(box)}`)
})

test('a window of no size does not divide by zero', () => {
  const box = ballBoxFor(0.66, { W: 0, H: 0, cw: 2, ch: 2 })
  assert.ok(Number.isFinite(box.x) && Number.isFinite(box.w), `not a number: ${JSON.stringify(box)}`)
})

/* The holes' box: while the small ball is out, the big scene is drawn only where the panels are,
   because that is the only place it is seen. Drawing too little here leaves a panel with nothing
   behind it, so every test is about covering them. */
test('no holes means no box -- the picture is drawn whole', () => {
  assert.equal(holesBoxFor([], PANEL), null)
  assert.equal(holesBoxFor(null, PANEL), null)
  assert.equal(holesBoxFor([{ left: 10, top: 10, right: 10, bottom: 40 }], PANEL), null)   // no width
})

test('one panel: the box covers it, measured from the bottom', () => {
  const r = { left: 40, top: 80, right: 360, bottom: 640 }
  const box = holesBoxFor([r], PANEL)
  const kx = PANEL.cw / PANEL.W, ky = PANEL.ch / PANEL.H
  assert.ok(box.x <= r.left * kx && box.x + box.w >= r.right * kx, `across: ${JSON.stringify(box)}`)
  assert.ok(box.y <= (PANEL.H - r.bottom) * ky, `below: ${box.y}`)
  assert.ok(box.y + box.h >= (PANEL.H - r.top) * ky, `above: ${box.y + box.h}`)
})

test('two panels at the two sides: the box holds both', () => {
  const a = { left: 20, top: 60, right: 300, bottom: 660 }
  const b = { left: 980, top: 100, right: 1260, bottom: 600 }
  const box = holesBoxFor([a, b], PANEL)
  const kx = PANEL.cw / PANEL.W, ky = PANEL.ch / PANEL.H
  assert.ok(box.x <= a.left * kx, 'the left panel is cut')
  assert.ok(box.x + box.w >= b.right * kx, 'the right panel is cut')
  assert.ok(box.y <= (PANEL.H - a.bottom) * ky && box.y + box.h >= (PANEL.H - b.top) * ky, 'not tall enough')
})

test('a panel over the window edge is clamped, and stays inside the canvas', () => {
  const box = holesBoxFor([{ left: -50, top: -30, right: 1400, bottom: 900 }], PANEL)
  assert.ok(box.x >= 0 && box.y >= 0, `outside: ${JSON.stringify(box)}`)
  assert.ok(box.x + box.w <= PANEL.cw && box.y + box.h <= PANEL.ch, `past: ${JSON.stringify(box)}`)
})

test('the box is in the canvas own pixels, not the window CSS ones', () => {
  const one = ballBoxFor(0.66, { W: 1280, H: 720, cw: 1280, ch: 720 })
  const two = ballBoxFor(0.66, { W: 1280, H: 720, cw: 2560, ch: 1440 })
  assert.ok(two.w > one.w * 1.9, `a canvas twice as wide gave ${two.w} against ${one.w}`)
})
