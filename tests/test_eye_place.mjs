/* The steps' words never sit on each other. desktop/eye-place.js places them; this fails when two meet,
   when words cover a number or a marked place, or when words leave the screen.

   Run with: node --test "tests/*.mjs"
*/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { place, clashes, MARGIN } = require('../desktop/eye-place.js')

const SCREEN = { width: 1440, height: 900 }
const WORDS = { w: 170, h: 30 }

// A step as way 11 draws it: a point's number under the place, a region's number in its corner.
function step(mark, type = 'point', size = WORDS) {
  const anchor = type === 'box' ? { x: mark.x + mark.w - 16, y: mark.y + 16, r: 12 }
    : { x: mark.x + mark.w / 2, y: mark.y + mark.h + 20, r: 12 }
  return { anchor, mark, size }
}

function onScreen(boxes) {
  for (const b of boxes) {
    assert.ok(b.x >= MARGIN && b.y >= MARGIN && b.x + b.w <= SCREEN.width - MARGIN
      && b.y + b.h <= SCREEN.height - MARGIN, `off the screen: ${JSON.stringify(b)}`)
  }
}

// A quantity sheet: a quantity, the formula beside it a row down, the totals under them.
const SHEET = [
  step({ x: 700, y: 300, w: 80, h: 24 }),
  step({ x: 790, y: 328, w: 80, h: 24 }),
  step({ x: 560, y: 410, w: 320, h: 26 }, 'box'),
]

test('the check bites: the first build\'s words (each under its number) meet on the sheet', () => {
  const naive = SHEET.map((s) => ({ x: s.anchor.x - s.size.w / 2, y: s.anchor.y + 18, ...s.size }))
  assert.ok(clashes(SHEET, naive).some(([what]) => what === 'words'), 'the example the user saw must fail the check')
})

test('the sheet: no two boxes meet, none covers a number or a marked place', () => {
  const boxes = place(SHEET, SCREEN)
  assert.deepEqual(clashes(SHEET, boxes), [])
  assert.ok(boxes.every((b) => b.clear))
  onScreen(boxes)
})

test('three steps close together', () => {
  const steps = [step({ x: 600, y: 400, w: 30, h: 20 }), step({ x: 640, y: 410, w: 30, h: 20 }),
    step({ x: 620, y: 440, w: 30, h: 20 })]
  const boxes = place(steps, SCREEN)
  assert.deepEqual(clashes(steps, boxes), [])
  onScreen(boxes)
})

test('a step at the edge of the screen stays on it', () => {
  for (const mark of [{ x: 1400, y: 440, w: 30, h: 20 }, { x: 4, y: 440, w: 30, h: 20 },
    { x: 700, y: 846, w: 30, h: 20 }, { x: 700, y: 4, w: 30, h: 20 }, { x: 1404, y: 850, w: 26, h: 16 }]) {
    const steps = [step(mark)]
    const boxes = place(steps, SCREEN)
    assert.deepEqual(clashes(steps, boxes), [], JSON.stringify(mark))
    onScreen(boxes)
  }
})

test('one point is one number and one box of words', () => {
  const steps = [step({ x: 300, y: 300, w: 40, h: 20 })]
  const boxes = place(steps, SCREEN)
  assert.equal(boxes.length, 1)
  assert.deepEqual(clashes(steps, boxes), [])
})

test('many screens: words never meet words, and «clear» tells the truth', () => {
  let seed = 7
  const rand = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646 }
  let unclear = 0
  for (let n = 0; n < 300; n++) {
    const count = 1 + Math.floor(rand() * 4)
    const steps = []
    for (let i = 0; i < count; i++) {
      const box = rand() < 0.3
      const w = box ? 120 + rand() * 260 : 20 + rand() * 60
      const h = box ? 40 + rand() * 120 : 16 + rand() * 12
      steps.push(step({ x: 20 + rand() * (SCREEN.width - w - 40), y: 20 + rand() * (SCREEN.height - h - 60), w, h },
        box ? 'box' : 'point', { w: 110 + rand() * 120, h: 28 + (rand() < 0.3 ? 20 : 0) }))
    }
    const boxes = place(steps, SCREEN)
    onScreen(boxes)
    const found = clashes(steps, boxes)
    assert.deepEqual(found.filter(([what]) => what === 'words'), [], `screen ${n}: two boxes of words meet`)
    boxes.forEach((b, i) => {
      const mine = found.filter(([, a]) => a === i).length
      assert.equal(b.clear, mine === 0, `screen ${n}, box ${i}: clear says ${b.clear} with ${mine} clashes`)
      if (!b.clear) unclear++
    })
  }
  // Measured 0 of 814 boxes without a clear place. A change that loses one says so here.
  assert.equal(unclear, 0, `${unclear} boxes had no clear place in 300 screens`)
})
