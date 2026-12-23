/* The eye's marks land where the picture showed them, and nowhere near.
   desktop/eye-marks.js turns 0..1 of the picture into places on a display; this fails when a mark moves
   off its place, when one past the display's edge is drawn, or when a window that moved still counts.

   Run with: node --test "tests/*.mjs"
*/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { toDisplay, byDisplay, sameRect, sameLife, sameShape, handleOf } = require('../desktop/eye-marks.js')

test('a window of the same size is not the same window: its owner must be the one that was', () => {
  // ±4 px proves a size, not a window. winrect.py says whose (a hash) -- and on a doubt
  // (either side does not know) nothing is pointed at.
  const was = { x: 0, y: 0, w: 800, h: 600, life: 'a1b2c3d4e5f60718' }
  assert.ok(sameLife({ ...was }, was))
  assert.ok(!sameLife({ ...was, life: 'ffffffffffffffff' }, was), 'another program in the same place')
  assert.ok(!sameLife({ ...was, life: undefined }, was), 'an owner that would not say counted as the same')
  assert.ok(!sameLife({ ...was }, { ...was, life: undefined }), 'a picture with no owner counted')
  assert.ok(!sameLife({ ...was, life: '' }, { ...was, life: '' }))
  assert.ok(!sameLife(null, was))
})

const PRIMARY = { bounds: { x: 0, y: 0, width: 1920, height: 1080 } }
const RIGHT = { bounds: { x: 1920, y: 0, width: 1280, height: 1024 } }

test('a point and a box on a whole screen: fractions of the screen', () => {
  const rect = PRIMARY.bounds
  const got = toDisplay([{ type: 'point', x: 0.5, y: 0.25, label: 'Layers' },
    { type: 'box', x: 0.1, y: 0.2, w: 0.3, h: 0.1 }], rect, PRIMARY)
  assert.deepEqual(got[0], { type: 'point', x: 960, y: 270, w: 0, h: 0, label: 'Layers', n: 1 })
  assert.deepEqual(got[1], { type: 'box', x: 192, y: 216, w: 576, h: 108, label: '', n: 2 })
})

test('a window on the second display: its own place, from that display\'s corner', () => {
  const win = { x: 2020, y: 100, width: 800, height: 600 }
  const [m] = toDisplay([{ type: 'point', x: 0.5, y: 0.5 }], win, RIGHT)
  assert.equal(m.x, 100 + 400)
  assert.equal(m.y, 100 + 300)
})

test('a mark that falls off the display is not drawn; the rest keep their numbers', () => {
  const win = { x: 1500, y: 100, width: 800, height: 600 }       // half on the primary, half off it
  const got = toDisplay([{ type: 'point', x: 0.9, y: 0.5 }, { type: 'point', x: 0.1, y: 0.5 }], win, PRIMARY)
  assert.equal(got.length, 1)
  assert.equal(got[0].n, 2, 'the step lost its number')
})

test('a window across two displays: each display draws its own marks, numbered from the whole answer', () => {
  // one overlay on the display that matched most dropped the second display's marks.
  const win = { x: 1500, y: 100, width: 800, height: 600 }       // 420 on the primary, 380 on the right
  const marks = [{ type: 'point', x: 0.1, y: 0.5 }, { type: 'point', x: 0.9, y: 0.5 },
    { type: 'box', x: 0.45, y: 0.1, w: 0.2, h: 0.1 }, { type: 'point', x: 0.3, y: 0.2 }]
  const parts = byDisplay(marks, win, [PRIMARY, RIGHT])
  assert.deepEqual(parts.map((p) => p.display), [PRIMARY, RIGHT])
  assert.deepEqual(parts[0].drawn.map((m) => m.n), [1, 4])
  assert.deepEqual(parts[1].drawn.map((m) => m.n), [2])
  assert.equal(parts[1].drawn[0].x, 1500 + 720 - 1920)
  const all = parts.flatMap((p) => p.drawn.map((m) => m.n))
  assert.ok(!all.includes(3), 'a box across the line was drawn as half on one display')
  assert.equal(new Set(all).size, all.length, 'a mark was drawn twice')
})

test('a point on the line between two displays is drawn once, on the one it starts', () => {
  const parts = byDisplay([{ type: 'point', x: 0.5, y: 0.5 }], { x: 1820, y: 0, width: 200, height: 200 }, [PRIMARY, RIGHT])
  assert.equal(parts.length, 1)
  assert.equal(parts[0].display, RIGHT)
  assert.equal(parts[0].drawn[0].x, 0)
})

test('marks off every display: nothing to draw', () => {
  assert.deepEqual(byDisplay([{ type: 'point', x: 0.5, y: 0.5 }], { x: -900, y: 0, width: 200, height: 200 }, [PRIMARY, RIGHT]), [])
})

test('a window that moved or changed size is not the one in the picture', () => {
  const was = { x: 10, y: 20, w: 800, h: 600 }
  assert.ok(sameRect(was, { ...was }))
  assert.ok(sameRect(was, { ...was, x: 12 }), 'two pixels is the same place')
  assert.ok(!sameRect(was, { ...was, x: 40 }))
  assert.ok(!sameRect(was, { ...was, w: 820 }))
  assert.ok(!sameRect(was, null))
})

test('a picture of a screen must have the screen\'s shape', () => {
  assert.ok(sameShape(3840, 2160, 1920, 1080), 'a scaled screen is the same shape')
  assert.ok(!sameShape(1920, 1200, 1920, 1080))
  assert.ok(!sameShape(0, 1080, 1920, 1080))
})

test('only a window source gives a window number', () => {
  assert.equal(handleOf('window:1114648:0'), 1114648)
  for (const bad of ['screen:0:0', 'window:abc:0', 'window:0:0', '', null, 'window:99999999999999999999:0']) {
    assert.equal(handleOf(bad), null, String(bad))
  }
})
