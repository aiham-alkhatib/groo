/* The glass ball's body: "physics when it moves, and it shakes", then "follow the
   mouse a little and shake with it", then "the physics is not right and not real".

   What was wrong the first time: the stretch came from speed, with the sign of the speed -- going
   right stretched it, going left squashed it -- and nothing in a real body works that way.

   What it is now, per axis:
     the body a mass on a spring towards where it should be (the free space, plus a lean after the
                mouse). It overshoots a little and settles.
     the core a softer mass inside, on its own loose spring. When the body accelerates the core lags
                behind, and when the body stops it runs on and swings back: the ball's centre wobbles.
     the shape an elastic mode. Acceleration presses the ball flat along the push (squash); let go, it
                springs through round into a stretch and back, smaller each time: the jiggle.
   Reduced motion: the same places, no overshoot, no wobble, no change of shape.

   Pure numbers, no DOM: glass.js drives it once a frame, it can run
   without a screen, and the tests check it settles. */

const LEAN = 0.04          // how much of the way to the mouse the ball leans (was 0.12: "too much")
const LEAN_MAX = 24        // and at most, in CSS pixels (was 70)
const STRAIN_MAX = 0.26    // how flat or long it may get (soft limit)

export function makeBody({ calm = false } = {}) {
  const spring = (x, v, target, k, zeta, h) => {
    v += (k * (target - x) - 2 * zeta * Math.sqrt(k) * v) * h
    return [x + v * h, v]
  }
  const soft = (x, max) => max * Math.tanh(x / max)

  const b = {
    calm,
    shift: 0, shiftV: 0, shiftTarget: 0,
    zoom: 1, zoomV: 0, zoomTarget: 1,
    lift: 0, liftV: 0, liftTarget: 0,       // up from the middle, px (the small ball flying to the mic)
    nudge: [0, 0], nudgeV: [0, 0],          // the lean, px (y up)
    core: [0, 0], coreV: [0, 0],            // the core's lag, px
    strain: [0, 0], strainV: [0, 0],        // the shape: - flat along the axis, + long
    squash: [0, 0],                         // what the shader gets: x and y scale - 1
    lag: [0, 0],                            // the centre, moved by the core, px
    view: 0, offset: [0, 0],                // what is drawn: the shift, and lean + lag, kept on screen
    pointer: null,
    // 0-1: calmer flight -- less overshoot and the wobble dies sooner. For the way back from the mic and the
    // moment after it lands, so it does not shake on arrival; the lean and the voice keep theirs.
    settle: 0,
    // Let it leave the window (the eye's ball sliding past the screen's edge). Off: kept on screen.
    free: false,

    setShift(px) { b.shiftTarget = Number(px) || 0 },
    setZoom(k) { b.zoomTarget = Math.min(1, Math.max(0.05, Number(k) || 1)) },
    setLift(px) { b.liftTarget = Number(px) || 0 },
    // straight to where it is headed, no flight (the small ball starts where the big one is)
    jump() {
      b.shift = b.shiftTarget; b.zoom = b.zoomTarget; b.lift = b.liftTarget
      b.shiftV = b.zoomV = b.liftV = 0
    },
    setPointer(p) { b.pointer = p || null },

    step(dt, { W, H }) {
      // No time (a scene's first frame): nothing moves, but what is drawn is still worked out -- it used to
      // return here, and a new small ball was drawn once at view 0, the middle of the screen, before it went
      // where it was: for one frame it showed in the middle, then jumped down.
      if (!(dt > 0)) dt = 0
      const still = b.calm
      const R = Math.max(40, 0.21 * H * b.zoom)          // the ball's radius on screen, px
      let lean = [0, 0]
      if (b.pointer && !still) {
        const dx = b.pointer.x - (W / 2 + b.shift), dy = H / 2 - b.pointer.y
        const far = Math.hypot(dx, dy) * LEAN
        const k = far > LEAN_MAX ? LEAN_MAX / far : 1
        lean = [dx * LEAN * k, dy * LEAN * k]
      }
      const s = Math.min(1, Math.max(0, b.settle || 0))
      const fly = (z) => still ? 1 : z + (0.85 - z) * s
      const ring = 0.09 + 0.26 * s, lagZ = 0.16 + 0.3 * s
      for (let left = Math.min(dt, 0.1); left > 1e-7; left -= 1 / 240) {
        const h = Math.min(left, 1 / 240)
        const before = [b.shiftV + b.nudgeV[0], b.liftV + b.nudgeV[1]]
        ;[b.shift, b.shiftV] = spring(b.shift, b.shiftV, b.shiftTarget, 34, fly(0.6), h)
        ;[b.zoom, b.zoomV] = spring(b.zoom, b.zoomV, b.zoomTarget, 34, fly(0.55), h)
        ;[b.lift, b.liftV] = spring(b.lift, b.liftV, b.liftTarget, 34, fly(0.6), h)
        for (const i of [0, 1]) {
          ;[b.nudge[i], b.nudgeV[i]] = spring(b.nudge[i], b.nudgeV[i], lean[i], 26, still ? 1 : 0.62, h)
          if (still) { b.core[i] = b.coreV[i] = b.strain[i] = b.strainV[i] = 0; continue }
          const after = i === 0 ? b.shiftV + b.nudgeV[0] : b.liftV + b.nudgeV[1]
          const a = (after - before[i]) / h                // px/s^2
          // the core lags against the push, on a loose spring
          ;[b.core[i], b.coreV[i]] = spring(b.core[i], b.coreV[i], -a / 300, 90, lagZ, h)
          // the push presses it flat along that axis; free, it rings between flat and long
          b.strainV[i] += (-140 * b.strain[i] - 2 * ring * Math.sqrt(140) * b.strainV[i] - Math.abs(a) / R * 0.2) * h
          b.strain[i] += b.strainV[i] * h
        }
      }
      const ex = soft(b.strain[0], STRAIN_MAX), ey = soft(b.strain[1], STRAIN_MAX)
      // longer one way is thinner the other: the glass keeps its volume
      b.squash[0] = ex - 0.5 * ey
      b.squash[1] = ey - 0.5 * ex
      b.lag[0] = soft(b.core[0], R * 0.18)
      b.lag[1] = soft(b.core[1], R * 0.18)
      // Always on screen, so it never goes out past the edge: the springs overshoot
      // and the ball leans, and next to the window's edge that carried it past. What is drawn stops at
      // the edge; the springs underneath carry on as they were.
      // With the ball's own radius, not R: R's 40 px floor is for the springs, and the small ball on the mic
      // is under 20 -- by a window edge the floor held it ~20 px in, on the button beside the mic
      
      const reach = 0.21 * H * b.zoom * (1 + Math.max(0, b.squash[0])) * 1.04 + 10
      const room = Math.max(0, W / 2 - reach)
      b.view = b.free ? b.shift : Math.max(-room, Math.min(room, b.shift))
      b.offset[0] = b.free ? b.nudge[0] + b.lag[0] : Math.max(-room - b.view, Math.min(room - b.view, b.nudge[0] + b.lag[0]))
      b.offset[1] = b.nudge[1] + b.lag[1]
    },
  }
  return b
}
