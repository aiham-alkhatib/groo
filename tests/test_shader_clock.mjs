/* The ball's noise after the panel has been open a long time (ui/glass-shaders.js ohash).

   After a long time open, lines of the ball's pieces showed and the shape folded. The surface's
   noise rides the clock, so its lattice points grow with the time the page is open, and the hash
   multiplies a rounding error at the first product by thousands. A GPU may round that product one way
   in the march and another in the normal (fused or not), and the surface stops agreeing with itself.

   What must hold: over two hours open, one float32 step of difference at the first product moves the
   hash by less than 0.01 -- and the test can see the fault: without the wrap, the same step moves it far
   more. Floats are float32 throughout (Math.fround), as the shader's highp is.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'

import { ORB } from '../ui/glass-shaders.js'

const f = Math.fround
const fract = (v) => f(v - Math.floor(v))
const ulp = (v) => 2 ** (Math.floor(Math.log2(Math.abs(v) || 1)) - 23)

// ohash as the shader has it, with `bump` float32 steps added to the first product on y -- the axis
// the clock moves fastest (t * 0.5)
function ohash([px, py, pz], wrap, bump) {
  const w = (v) => (wrap ? v - 64 * Math.floor(v / 64) : v)
  let x = f(w(px) * f(0.1031)), y = f(w(py) * f(0.1030)), z = f(w(pz) * f(0.0973))
  y = f(y + bump * ulp(y))
  x = fract(x); y = fract(y); z = fract(z)
  const d = f(f(f(x * f(y + f(33.33))) + f(y * f(x + f(33.33)))) + f(z * f(z + f(33.33))))
  x = f(x + d); y = f(y + d); z = f(z + d)
  return fract(f(f(x + y) * z))
}

// the worst a one-step difference moves the hash, at the lattice points the surface reaches over two hours
function worst(wrap) {
  let most = 0
  for (let t = 0; t <= 7200; t += 7) {
    const p = [Math.floor(0.37), Math.floor(0.71 + t * 0.5), Math.floor(0.13 + t * 0.25)]
    const a = ohash(p, wrap, 0), b = ohash(p, wrap, 1)
    const gap = Math.abs(a - b)
    most = Math.max(most, Math.min(gap, 1 - gap))
  }
  return most
}

test('the ball hash wraps its lattice points before it multiplies', () => {
  assert.match(ORB, /float ohash\(vec3 p\) \{ p = fract\(mod\(p, 64\.0\) \*/)
})

test('an hour or two open, a rounding step does not move the wrapped hash', () => {
  assert.ok(worst(true) < 0.01, `wrapped: ${worst(true)}`)
})

test('and the measure can see the fault: unwrapped, the same step moves it far', () => {
  assert.ok(worst(false) > 0.05, `unwrapped: ${worst(false)}`)
})
