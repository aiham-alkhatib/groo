/* The liquid glass ball, the panel's base scene.

   Same face towards app.js as scene.js -- setMood, setLevel, setMic, setColor -- so the panel does not
   care which one is mounted. The shape, opening, thinking and theme menus belong to the dust scene;
   here they are accepted and ignored, and background and inside are this scene's own.

   Two rules, both learned the hard way:
   - the panel stays open for hours, so the clock handed to the shader wraps. Hashes fed a large time
     lose float precision and turn into streaks;
   - a speed that changes (voice, thinking) is integrated frame by frame (uFlow), never multiplied by
     the whole clock, or every change jumps the inside by speed x seconds-since-load.

   Held to 30 frames a second -- and that is a real cap, not a
   target: the picture is repainted thirty times a second and the animation frames in between cost
   nothing, so the rest of the panel has them. Drawing it on every frame was the whole of why the
   panel felt heavy (measured: 42 frames a second with the scene, 125 without it).

   The canvas resolution then follows the measured gap between DRAWS, between MIN_SCALE and
   MAX_SCALE of the CSS size. The backgrounds are soft, so a lower resolution costs little; the
   ball's bound follows its state so an idle ball is marched over a small area. */

import { COMMON, ORB, BACKGROUNDS, INSIDES } from '/glass-shaders.js'
import { makeBody } from '/jelly.js'
import { ballBoxFor } from '/ballbox.js'

export { BACKGROUNDS, INSIDES }

// setKind's names, as the shader's uKindMode numbers them (glass-shaders.js)
const KIND_MODE = { find: 0, read: 1, edit: 2, run: 3, web: 4, bg: 5 }

const VS = `#version 300 es
void main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }`

/* The background's small buffer, blown up to fill the canvas (two passes, below).

   With a step of noise on the way out. The backgrounds are wide, slow gradients, and a gradient is where an
   8-bit step is visible as a BAND rather than as a step: the eye finds an edge the numbers barely
   have. Two things here make those bands wider than the screen's own:

   - the small buffer is written at 8 bits and then stretched over about 1.7 pixels each way, so
     every step it quantised comes out 1.7 pixels wide;
   - each background adds its own grain before the tonemap (ograin), which is exactly what breaks
     a band up -- but it is added INSIDE the small buffer and the linear filter smooths it away
     again on the way up. The dither has to be applied at the size the picture is finally shown.

   So: half a level of interleaved-gradient noise, at the screen's own resolution, after the blow-up.
   It costs one fract-heavy line a pixel and it is the standard fix -- the band becomes a dappled
   edge the eye reads as the gradient it always was. */
const BLIT_FS = `#version 300 es
precision highp float;
uniform sampler2D uTex;
uniform vec2 uRes;
out vec4 fragColor;
float ignoise(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }
void main() {
  vec3 c = texture(uTex, gl_FragCoord.xy / uRes).rgb;
  fragColor = vec4(c + (ignoise(gl_FragCoord.xy) - 0.5) / 255.0, 1.0);
}`

// How often the picture is repainted, and the bar the resolution is steered against. Thirty a
// second is enough for this scene, and the frames BETWEEN the repaints belong to the
// rest of the panel instead of being spent drawing it again.
const SCENE_MS = 1000 / 30
/* The two bars the resolution is steered by, set AROUND the cap rather than at it.

   This matters, and it is easy to get wrong: with the cap in place a healthy gap between draws is
   SCENE_MS exactly. The old rule ("slower than 0.92 x the bar means scale down") was written for a
   loop that drew every frame, where the gap was the machine's honest answer. Left as it was it
   would read the cap itself as a struggle and walk the resolution to the floor on a machine with
   frames to spare. So: struggling is meaningfully slower than the cap, comfortable is at it. */
const SLOW_MS = SCENE_MS * 1.3        // not holding 30 -- give the GPU fewer pixels
const EASY_MS = SCENE_MS * 1.08       // holding 30 with room -- it can afford more
/* Two passes, two resolutions.

   Measured on their own panel at 1080x608 before this: the whole picture cost 29.6 ms a draw, and it
   was not shared out the way we assumed -- the BALL was 22.3 ms of it, the background 7.3, the halo
   0.4. So the background goes to a small buffer and is blown up (it is soft; nobody can see the
   pixels), and the ball is drawn over it at the full resolution of the screen, every pixel its own.
   That is the whole of the trade: the thing the user looks at stays sharp, the thing behind it gets
   cheaper. MIN/MAX below are the BACKGROUND's bounds only -- the ball is never scaled. */
/* Raised from 0.40. A panel was
   sitting at 0.528 and the floor let it go to 0.40 -- a background blown up two and a half times.
   What made room for a higher floor: the ball is no longer marched into this buffer as well
   (uOrbOff), which took the small pass from 17.5 ms to 10.0 on that machine's card.
   The trade, stated plainly: a background at 0.55 instead of 0.40
   costs about 3 ms a draw, and at this point the scene is already a little over the 30-a-second
   bar, so the frames it misses are real. Sharper picture, slightly fewer repaints. */
const MIN_SCALE = 0.55        // the background, never below eleven twentieths
const MAX_SCALE = 0.75        // the background, never above three quarters -- the ball is always 1.0
const WRAP_SECONDS = 3600     // one small jump an hour instead of streaks after a few
/* The talking spikes' seven places (glass-shaders.js uSpikes; user never two close together).
   Spread by repulsion round the edge of the ball as you see it (|z| <= 0.35, z towards the camera): the closest
   two are 60 degrees apart, and a spike wanders ~8 from its place, so no two are ever nearer than ~45 (a spike
   is ~15 either side). Kept off the view axis on purpose: a first set had one place pointing at the camera, and
   a spike standing there made frames so slow the GPU process was reset and the ball vanished (measured).
   Turned slowly round the view, here once a frame rather than in the shader for every step of every ray --
   worked out there, the shader took twice as long to build. */
const SPIKE_HOMES = [[-0.3305, 0.8762, 0.3508], [0.4802, 0.8039, -0.3509], [0.7151, -0.6989, -0.0075], [0.9115, 0.2151, 0.3507],
  [-0.8820, 0.3147, -0.3508], [-0.7947, -0.4953, 0.3509], [-0.1999, -0.9149, -0.3507]]
const spikePlaces = new Float32Array(21)
function spikesAt(seconds) {
  const a = seconds * 0.015, c = Math.cos(a), s = Math.sin(a)
  SPIKE_HOMES.forEach(([x, y, z], i) => { spikePlaces.set([c * x - s * y, s * x + c * y, z], i * 3) })
  return spikePlaces
}

const linear = (hex) => {
  const h = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''))?.[1] || 'e2a03f'
  return [0, 2, 4].map((k) => Math.pow(parseInt(h.slice(k, k + 2), 16) / 255, 2.2))
}

/* `capped`: a ball alone held to the scene's 30 a second like the room is. The one on the mic is
   the only thing moving while it flies and stays uncapped; three in a row of conversations would
   each take every frame the display offers. */
export function mount(host, { color = '#e2a03f', background = 'layers', inside = 'smoke', onFrameStats = null, alone = false, bgScale = null, quietFps = null, capped = false } = {}) {
  const canvas = document.createElement('canvas')
  canvas.style.width = '100%'
  canvas.style.height = '100%'
  canvas.style.display = 'block'
  const gl = canvas.getContext('webgl2', { antialias: false, alpha: alone, premultipliedAlpha: true, powerPreference: 'high-performance' })
  if (!gl) return null
  host.appendChild(canvas)
  // Compiled off the main thread where the driver allows it: asking for a status the moment a
  // program is linked makes the page wait for the compile, and a page that waits is a frozen panel.
  const parallel = gl.getExtension('KHR_parallel_shader_compile')

  const programs = new Map()
  // One program per background and inside: the inside is compiled in, not branched on.
  function compile(id, insideId) {
    const scene = BACKGROUNDS.find((b) => b.id === id) || BACKGROUNDS[0]
    const kind = INSIDES.find((i) => i.id === insideId) || INSIDES[0]
    const key = `${scene.id}:${kind.id}`
    if (programs.has(key)) return programs.get(key)
    const make = (type, src) => {
      const sh = gl.createShader(type)
      gl.shaderSource(sh, src)
      gl.compileShader(sh)
      return sh
    }
    const p = gl.createProgram()
    const vs = make(gl.VERTEX_SHADER, VS)
    const fs = make(gl.FRAGMENT_SHADER, COMMON + `#define INSIDE_KIND ${kind.index}
` + scene.prelude + ORB + scene.main)
    gl.attachShader(p, vs)
    gl.attachShader(p, fs)
    gl.linkProgram(p)
    // `soft`: whether this background may be drawn small and blown up (glass-shaders.js measures it)
    const entry = { p, id: scene.id, inside: kind.id, key, fs, u: null, failed: false, soft: Boolean(scene.soft) }
    programs.set(key, entry)
    return entry
  }
  function ready(entry) {
    if (entry.u || entry.failed) return Boolean(entry.u)
    if (parallel && !gl.getProgramParameter(entry.p, parallel.COMPLETION_STATUS_KHR)) return false
    if (!gl.getProgramParameter(entry.p, gl.LINK_STATUS)) {
      entry.failed = true
      console.error(`glass ${entry.id}:`, gl.getShaderInfoLog(entry.fs) || gl.getProgramInfoLog(entry.p))
      return false
    }
    const u = (name) => gl.getUniformLocation(entry.p, name)
    entry.u = { res: u('uRes'), time: u('uTime'), tint: u('uTint'), level: u('uLevel'),
                think: u('uThink'), kind: u('uKind'), kindMode: u('uKindMode'), wait: u('uWait'), shot: u('uShot'), end: u('uEnd'), endAge: u('uEndAge'), endKind: u('uEndKind'), endThink: u('uEndThink'), inside: u('uInside'), flow: u('uFlow'), bound: u('uBound'), shift: u('uShift'), lift: u('uLift'),
                zoom: u('uZoom'), squash: u('uSquash'), nudge: u('uNudge'), alone: u('uAlone'), halo: u('uHalo'), orbOff: u('uOrbOff'),
                holeA: u('uHoleA'), holeB: u('uHoleB'), spikes: u('uSpikes') }
    return true
  }

  // What is drawn, and what is on its way: a new background keeps the old one on screen until it compiles.
  let current = null
  let pending = compile(background, inside)
  /* While the scene compiles -- ~3.4 s the first time after it changed, longer on a busy machine, 0.02 s
     when the browser has it cached -- the window shows a tiny picture of this background from the last
     time, blown up and soft, instead of black; the scene eases in over it. The first time ever there is no picture, and it is dark as before. */
  const STILL = (id) => `glass-still:${id}`
  let stillFor = '', shownAt = 0
  function keepStill(id) {
    try {
      // tiny first (same task as the draw, so the buffer is still there), then blurred up: blown up from
      // 64 px as it was, the browser showed it in blocks (checked)
      const small = document.createElement('canvas'); small.width = 32; small.height = 18
      small.getContext('2d').drawImage(canvas, 0, 0, 32, 18)
      const c = document.createElement('canvas'); c.width = 192; c.height = 108
      const g = c.getContext('2d')
      g.filter = 'blur(7px)'; g.imageSmoothingQuality = 'high'
      g.drawImage(small, -12, -12, 216, 132)              // past the edges, so the blur has no dark rim
      localStorage.setItem(STILL(id), c.toDataURL('image/jpeg', 0.8))
    } catch {}
  }
  if (!alone) {
    try {
      const still = localStorage.getItem(STILL(pending.id))
      if (still) Object.assign(host.style, { backgroundImage: `url("${still}")`, backgroundSize: 'cover', backgroundPosition: 'center' })
    } catch {}
    canvas.style.opacity = '0'
    canvas.style.transition = 'opacity .5s ease-out'
  }
  let tint = linear(color)
  let hex = color
  // Full screen (layout.js): the ball alone goes onto the mic, as a second small scene, and
  // this one keeps the room and sends its own ball out of sight. Whatever this one is told, it tells it.
  let mini = null, miniHost = null, ballAway = false
  let settleUntil = 0   // until when the big one stays calm after the small one hands over
  let halo = 0          // alone: 1 draws the whole scene off the panels too (glass-shaders.js aloneRing)
  let holes = []        // alone: the panels' rects on screen, CSS px -- only the ball is drawn over them

  /* The canvas is always the screen's own resolution: the ball is drawn straight into it and is
     never blown up. `scale` is the BACKGROUND's share -- the size of the small buffer it is drawn
     into, before the ball goes over it (the two passes, at the top of the file). */
  // A number given here pins the background's share and stops the steering: for measuring one
  // against another (ui/dev-scene.html), not for the panel, which steers it by the frames it gets.
  const bgPinned = typeof bgScale === 'number' && bgScale > 0
  let scale = alone ? 1.0 : bgPinned ? Math.min(1, bgScale) : 0.6
  let bgW = 0, bgH = 0, bgTex = null, bgFbo = null
  let bgDeep = false, bgFboChecked = false   // whether the small buffer holds 10 bits a channel (size())
  function size() {
    const dpr = Math.min(devicePixelRatio || 1, 2)
    const w = Math.max(2, Math.round(host.clientWidth * dpr))
    const h = Math.max(2, Math.round(host.clientHeight * dpr))
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h }
    if (alone) return                       // the small one on the mic is one pass, as it was
    const bw = Math.max(2, Math.round(w * scale)), bh = Math.max(2, Math.round(h * scale))
    if (bw === bgW && bh === bgH && bgTex) return
    bgW = bw; bgH = bh
    if (!bgTex) {
      bgTex = gl.createTexture()
      gl.bindTexture(gl.TEXTURE_2D, bgTex)
      // blown up with a linear filter, clamped at the edges: the background is soft and slow, so
      // the only thing a smaller buffer costs is detail nothing in the picture has anyway
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
      bgFbo = gl.createFramebuffer()
      gl.bindFramebuffer(gl.FRAMEBUFFER, bgFbo)
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, bgTex, 0)
      gl.bindFramebuffer(gl.FRAMEBUFFER, null)
    }
    gl.bindTexture(gl.TEXTURE_2D, bgTex)
    /* Ten bits a channel, not eight: dithering alone only made the banding lines
       fainter. This buffer is the FIRST of two places a smooth gradient is rounded off, and it is
       the one that shows: what it quantises is then stretched over about 1.7 pixels each way, so an
       8-bit step arrived on screen 1.7 px wide. RGB10_A2 is colour-renderable in WebGL2 itself, so
       there is no extension to ask for, and it is the same 32 bits a pixel -- same bandwidth, same
       memory, four times the levels. The dither in BLIT_FS then handles the second rounding, the
       one into the canvas, which is a true one-pixel step. If the driver refuses the format the
       buffer falls back to 8-bit and everything works as it did. */
    let deep = false
    if (!bgFboChecked) {
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB10_A2, bgW, bgH, 0, gl.RGBA, gl.UNSIGNED_INT_2_10_10_10_REV, null)
      gl.bindFramebuffer(gl.FRAMEBUFFER, bgFbo)
      bgDeep = gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE
      gl.bindFramebuffer(gl.FRAMEBUFFER, null)
      bgFboChecked = true
      deep = bgDeep
    } else deep = bgDeep
    if (deep) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB10_A2, bgW, bgH, 0, gl.RGBA, gl.UNSIGNED_INT_2_10_10_10_REV, null)
    else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, bgW, bgH, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
    gl.bindTexture(gl.TEXTURE_2D, null)
  }
  // Blows the small background buffer up over the whole canvas, before the ball is drawn on it.
  const blit = alone ? null : (() => {
    const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s }
    const p = gl.createProgram()
    gl.attachShader(p, sh(gl.VERTEX_SHADER, VS))
    gl.attachShader(p, sh(gl.FRAGMENT_SHADER, BLIT_FS))
    gl.linkProgram(p)
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) { console.error('glass blit:', gl.getProgramInfoLog(p)); return null }
    return { p, tex: gl.getUniformLocation(p, 'uTex'), res: gl.getUniformLocation(p, 'uRes') }
  })()
  size()
  // A new size clears the buffer: a frozen room is drawn once more at it (pause).
  const resized = () => { size(); frozen = false }
  addEventListener('resize', resized)

  let mood = 'idle', rawLevel = 0, rawMic = 0

  /* ---- the ball's body: where it goes, how big, the lean after the mouse, the
     wobble and the jiggle -- all in jelly.js, stepped here once a frame. */
  const still = matchMedia('(prefers-reduced-motion: reduce)')
  const jelly = makeBody({ calm: still.matches })
  let follow = true     // off while the ball is the small one on the mic (layout.js)
  addEventListener('pointermove', (e) => {
    if (!follow) return
    const r = host.getBoundingClientRect()
    jelly.setPointer({ x: e.clientX - r.left, y: e.clientY - r.top })
  }, { passive: true })
  document.documentElement.addEventListener('pointerleave', () => jelly.setPointer(null))
  addEventListener('blur', () => jelly.setPointer(null))
  let level = 0, think = 0, wait = 0, flow = 0, lastNow = 0
  /* What it is doing, when it is one of six: set by setKind, shown in place of thinking's drops while it works or sits idle with a helper on.
     Waiting, talking and listening keep their own. A new kind while one shows: the old goes out, then the new comes. */
  let kindName = '', kind = 0, kindMode = 0
  /* The eye's picture and its ends. `capturing` is a mood like waiting. An end
     -- cancelled · failed · source_lost -- is passed through on the way back to idle (desktop/eye-state.js),
     so it is caught here as a moment: its motion plays its ~1.5 s out though idle comes right after it,
     and any mood that is busy again stops it. */
  let shot = 0, end = 0, endOn = false, endKind = 0, endStart = 0, endUntil = 0, endThink = 0
  const END_KIND = { cancelled: 1, failed: 2, source_lost: 3 }
  const END_MS = 2200
  const EMBER = linear('#c4473a')   // failed: the colour goes through this and back
  // in 0.12 s, held 0.5 s, back over 0.9 s.
  function endTint(now) {
    if (endKind !== 2 || !endStart) return tint
    const e = now - endStart
    const k0 = e < 120 ? e / 120 : e < 620 ? 1 : Math.max(0, 1 - (e - 620) / 900)
    if (k0 <= 0) return tint
    const k = k0 * k0 * (3 - 2 * k0)
    return tint.map((c, i) => c + (EMBER[i] - c) * k)
  }
  function startEnd(name) {
    endKind = END_KIND[name]
    endStart = performance.now()
    endUntil = endStart + END_MS
    endOn = true
    end = 1
    // failed: the frozen drops ARE thinking's -- at its size now, and thinking's own gone at once
    if (name === 'failed') { endThink = think; think = 0 }
  }
  let frame = 0, stopped = false
  /* Put away while conversations stand side by side (ui/split.js): the room is drawn once more without
     the ball, and then nothing runs -- no physics, no draw -- until it is asked back. */
  let paused = false, frozen = false
  /* Called once, after the next time the picture is actually REPAINTED -- not after the next
     animation frame. Since the 30-a-second cap those are different things, and
     anything that waited on animation frames to know the scene had drawn itself has been waiting
     on the wrong clock: two animation frames can pass inside one repaint's 33 ms. */
  let afterDraw = null

  // Frame time, smoothed, from one DRAW to the next -- which, with the cap below, is the thing
  // that says whether the GPU is keeping up. The GPU answers late, so the gap is the measurement.
  let smoothMs = SCENE_MS, settledAt = 0, samples = 0
  let drawnAt = 0                          // when the picture was last painted

  /* The box on the canvas the ball can reach, in device pixels from the bottom left (scissor's own
     corner). Its radius 0.55 is 0.418 of the height across (ballAt), so a reach of `r` is r/0.55 of
     that; a twelfth on top of it, and 16 px, carry the soft edge, the slow bob of orbC, and the
     rounding. Wrong small here would clip the ball, so it is deliberately generous -- the pixels it
     costs are ones the ray misses cheaply. */
  const ballBox = (r) => ballBoxFor(r, {
    W: host.clientWidth, H: host.clientHeight, cw: canvas.width, ch: canvas.height,
    zoom: jelly.zoom, view: jelly.view, lift: jelly.lift, offset: jelly.offset,
  })

  function steer(now, gap, capMs) {
    if (alone || bgPinned) return          // the small ball on the mic stays crisp at full resolution
    if (!gap || gap > 250) return          // a hidden window or a stall, not a measurement
    // Read against 30 a second whatever the cap is now: a quiet 15 is a slower clock, not a GPU
    // that is struggling, and must not walk the resolution down.
    gap *= SCENE_MS / capMs
    smoothMs += (gap - smoothMs) * 0.08
    samples++
    if (now - settledAt < 700 || samples < 20) return
    let next = scale
    // Down as soon as the average is properly past the cap -- an average just over it hides
    // frames well under; up only when it is sitting on the cap, so it does not hunt back and forth.
    if (smoothMs > SLOW_MS) next = scale * 0.88
    else if (smoothMs < EASY_MS) next = scale * 1.05
    next = Math.min(MAX_SCALE, Math.max(MIN_SCALE, next))
    if (Math.abs(next - scale) > 0.01) { scale = next; size(); settledAt = now; samples = 0 }
    onFrameStats?.({ ms: smoothMs, fps: 1000 / smoothMs, scale })
  }

  function render(now) {
    if (stopped) return
    frame = requestAnimationFrame(render)
    if (document.hidden || frozen) { lastNow = 0; return }
    const dt = lastNow ? Math.min(0.1, (now - lastNow) / 1000) : 0
    lastNow = now

    // Speaking moves it by the voice; listening by their own, softer; thinking brings the drops out.
    // Two facts rather than one word: a minion goes on working while it talks,
    // and the ball should do both -- the voice moves the surface, the drops stay out.
    const talking = mood === 'speaking' || mood === 'thinking_speaking'
    const kinding = Boolean(kindName) && (mood === 'thinking' || mood === 'idle')
    const working = !kinding && (mood === 'thinking' || mood === 'thinking_speaking' || mood === 'thinking_listening')
    const target = talking ? rawLevel : (mood === 'listening' || mood === 'thinking_listening') ? rawMic * 0.45 : 0
    // By time, not by frame, and fast both ways: a syllable up, the gap after it down. The old per-frame
    // 0.22/0.05 lagged by most of a second at 35 fps, so the ball moved after the voice, not with it.
    // Only while it speaks, though: when the voice is stopped the spikes settle back (~0.3 s time
    // constant) instead of snapping in the 0.16 s a gap between syllables takes.
    const fall = talking ? 2e-3 : 0.03
    if (dt) level += (target - level) * (1 - Math.pow(target > level ? 1e-6 : fall, dt))
    // Thinking comes in over ~0.4 s and goes out faster (~0.26 s), so a press that stops the run shows at
    // once. The drops fade their pull on the surface with it (glass-shaders.js), so there is no last pop.
    if (dt) think += ((working ? 1 : 0) - think) * (1 - Math.pow(working ? 0.08 : 0.02, dt))
    // Waiting on them: in and out like thinking, so an answer shows at once.
    const waiting = mood === 'waiting'
    if (dt) wait += ((waiting ? 1 : 0) - wait) * (1 - Math.pow(waiting ? 0.08 : 0.02, dt))
    const shooting = mood === 'capturing'
    if (dt) shot += ((shooting ? 1 : 0) - shot) * (1 - Math.pow(shooting ? 0.08 : 0.02, dt))
    if (endUntil && now > endUntil) { endOn = false; endUntil = 0 }
    if (dt) end += ((endOn ? 1 : 0) - end) * (1 - Math.pow(endOn ? 1e-4 : 0.02, dt))
    const kindWant = kinding ? KIND_MODE[kindName] : kindMode
    if (kindWant !== kindMode && kind < 0.02) kindMode = kindWant
    const kindOn = kinding && kindWant === kindMode
    if (dt) kind += ((kindOn ? 1 : 0) - kind) * (1 - Math.pow(kindOn ? 0.08 : 0.02, dt))
    flow += dt * (1 + think * 2.3 + level * 2.5)
    // The small one's inside moves on this one's clock, so the smoke is where it was at the hand-over; its
    // own started at 0 and jumped there, the smoke in one place and then another.
    mini?.setFlow?.(flow)
    jelly.calm = still.matches
    // Landed from the mic: calm for a while, then back to its own springs over ~0.8 s (showBall).
    if (jelly.settle > 0 && now > settleUntil) jelly.settle = Math.max(0, jelly.settle - dt / 0.8)
    jelly.step(dt, { W: host.clientWidth, H: host.clientHeight })
    const shift = jelly.view, squash = jelly.squash
    // CSS pixels to the scene's units at the ball: its radius (0.55) is ~21% of the height, times its size
    const pxToWorld = 0.55 / (0.21 * Math.max(1, host.clientHeight) * Math.max(0.02, jelly.zoom))

    const talk = Math.min(1, Math.max(0, (level - 0.05) / 0.55))
    // stretched, it reaches further than the round ball did
    const sx = Math.max(0.5, 1 + squash[0]), sy = Math.max(0.5, 1 + squash[1])
    const bound = Math.min(1.1, 0.66 + 0.42 * think + 0.44 * kind + 0.34 * wait + 0.45 * end + 0.44 * talk * talk * (3 - 2 * talk)) * Math.max(sx, sy, 1 / Math.sqrt(sx * sy))

    if (pending && ready(pending)) {
      current = pending; pending = null; shownAt = now
      canvas.style.opacity = '1'               // over the still, eased in (mount)
    }
    else if (pending?.failed) pending = null

    /* The picture is redrawn on its own clock, and the rest of the panel gets the frames in
       between.

       Measured on their own panel, idle, before this line: 42 frames a second with the scene, 125
       with the scene taken away. The scene was not one cost among several -- it was all of it,
       drawn again on every single animation frame, whether anything about it had changed or not.

       At 30 a second it looks the same. It is a soft, slow picture; the ball's own motion comes
       from physics that still runs every frame above (jelly.step, the voice, the drops), so
       nothing about how it moves is coarser -- only how often the GPU is asked to paint it. What
       changes is everything else: scrolling the notebook, typing, a window opening now has the
       other half of the budget instead of queueing behind a full-screen shader.

       The ball's resolution is untouched. It stays at 100% -- and
        it is the ball alone that holds it, because the ball alone is what the user looks at. */
    /* On trial: with nothing happening -- no voice, no work -- the
       picture can be repainted less often still. Off unless the caller asks (`quietFps`), and
       only in 'idle': listening follows their voice and keeps the full rate. */
    const capMs = quietFps && mood === 'idle' ? 1000 / quietFps : SCENE_MS
    if ((!alone || capped) && drawnAt && now - drawnAt < capMs - 1) return
    const sinceDrawn = drawnAt ? now - drawnAt : 0
    drawnAt = now
    // Steered by the gap between DRAWS, not between animation frames: with the cap in place the
    // frame gap is the display's and says nothing about whether the GPU is keeping up.
    steer(now, sinceDrawn, capMs)
    gl.viewport(0, 0, canvas.width, canvas.height)
    if (!current) { alone ? gl.clearColor(0, 0, 0, 0) : gl.clearColor(0.004, 0.005, 0.01, 1); gl.clear(gl.COLOR_BUFFER_BIT); return }
    // One picture, painted twice at two sizes: `w` and `h` are the buffer being painted into, and
    // everything measured in pixels (the shift, the lift, the panels' rects) follows it.
    const paint = (w, h, boundNow, aloneNow, haloNow, orbOff = 0) => {
      gl.useProgram(current.p)
      gl.uniform2f(current.u.res, w, h)
      gl.uniform1f(current.u.time, (now / 1000) % WRAP_SECONDS)
      if (current.u.spikes) gl.uniform3fv(current.u.spikes, spikesAt((now / 1000) % WRAP_SECONDS))
      gl.uniform3fv(current.u.tint, endTint(now))
      gl.uniform1f(current.u.level, level)
      gl.uniform1f(current.u.think, think)
      gl.uniform1f(current.u.kind, kind)
      gl.uniform1f(current.u.kindMode, kindMode)
      gl.uniform1f(current.u.wait, wait)
      gl.uniform1f(current.u.shot, shot)
      gl.uniform1f(current.u.end, end)
      gl.uniform1f(current.u.endAge, endStart ? Math.min(60, (now - endStart) / 1000) : 60)
      gl.uniform1f(current.u.endKind, endKind)
      gl.uniform1f(current.u.endThink, endThink)
      gl.uniform1f(current.u.flow, flow % 20000)
      gl.uniform1f(current.u.bound, boundNow)
      gl.uniform1f(current.u.shift, shift * w / Math.max(1, host.clientWidth))
      gl.uniform1f(current.u.lift, jelly.lift * h / Math.max(1, host.clientHeight))
      gl.uniform1f(current.u.zoom, jelly.zoom)
      gl.uniform1f(current.u.alone, aloneNow)
      gl.uniform1f(current.u.halo, haloNow)
      gl.uniform1f(current.u.orbOff, orbOff)
      {
        const sx = w / Math.max(1, host.clientWidth), sy = h / Math.max(1, host.clientHeight)
        const H = host.clientHeight
        const hole = (r) => r ? [r.left * sx, (H - r.bottom) * sy, r.right * sx, (H - r.top) * sy] : [-1, -1, -1, -1]
        gl.uniform4fv(current.u.holeA, hole(holes[0]))
        gl.uniform4fv(current.u.holeB, hole(holes[1]))
      }
      gl.uniform2f(current.u.squash, squash[0], squash[1])
      // away: far above the room, where neither it nor its light reaches the picture
      if (ballAway) gl.uniform2f(current.u.nudge, 0, 60)
      else gl.uniform2f(current.u.nudge, jelly.offset[0] * pxToWorld, jelly.offset[1] * pxToWorld)
      gl.drawArrays(gl.TRIANGLES, 0, 3)
    }
    /* This canvas keeps the whole window at all times, full screen included. the
       small one on the mic drew the room too wherever no panel was, and this one was cut to the
       panels' holes to stay out of its way -- two pictures of one room, which only agree while the
       ball has not moved. It moves: the flight to the mic is a shift, a lift and a zoom, and all
       three move the CAMERA, so the small one's room went down and shrank with the ball while this
       one's stayed. Now the small one is the ball alone (setMini) and the room has one owner. */
    /* And the shrunk pass only where the background can take it. A gradient blown up loses
       nothing; a background built of thin bright edges (light slabs, curved layers) breaks along every one of them, however
       small the shrink -- measured per background in glass-shaders.js, and visible on both of
       them. Those are drawn whole, at the screen's size. */
    if (!alone && blit && bgFbo && current.soft) {
      /* One: the room into a smaller buffer -- with the ball's shadow, the light it spills and its
         reflection in the floor, but WITHOUT the ball itself (uOrbOff). The three it
         keeps are not the ball's own march: two are arithmetic on its centre and the reflection is
         a separate, shorter one, so the floor still carries it. What goes is a low-resolution ball drawn underneath the sharp one, which pass two
         covers completely -- it was paid for on every pixel of the silhouette and never seen.
         Why it matters here and not as a micro-saving: the ball was 17 ms of a 50 ms draw against
         the background's 2.6, and the resolution steering, which can only move the BACKGROUND, was
         walking it down to 52% of the screen to pay a bill the background did not run up. */
      gl.bindFramebuffer(gl.FRAMEBUFFER, bgFbo)
      gl.viewport(0, 0, bgW, bgH)
      paint(bgW, bgH, bound, 0, 0, 1)
      gl.bindFramebuffer(gl.FRAMEBUFFER, null)
      gl.viewport(0, 0, canvas.width, canvas.height)
      gl.disable(gl.BLEND)
      gl.useProgram(blit.p)
      gl.activeTexture(gl.TEXTURE0)
      gl.bindTexture(gl.TEXTURE_2D, bgTex)
      gl.uniform1i(blit.tex, 0)
      gl.uniform2f(blit.res, canvas.width, canvas.height)
      gl.drawArrays(gl.TRIANGLES, 0, 3)
      /* Two: the ball again, at the screen's own resolution, over the low one -- the same silhouette
         from the same arithmetic, so it covers it -- and only inside the box it can reach. Outside
         that box every pixel would pay for a ray that misses it, and if the box were ever a little
         short the ball under it is still there, soft, instead of a hole. */
      // while the small one carries it, the ball here is pushed out of the room: nothing to draw
      const box = ballAway ? { x: 0, y: 0, w: 0, h: 0 } : ballBox(bound)
      if (box.w > 0 && box.h > 0) {
        gl.enable(gl.SCISSOR_TEST)
        gl.scissor(box.x, box.y, box.w, box.h)
        gl.enable(gl.BLEND)
        gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)   // the ball comes out premultiplied
        paint(canvas.width, canvas.height, bound, 1, 0)
        gl.disable(gl.BLEND)
        gl.disable(gl.SCISSOR_TEST)
      }
    } else {
      // One pass, whole and unshrunk.
      paint(canvas.width, canvas.height, bound, alone ? 1 : 0, halo)
    }
    if (afterDraw) { const done = afterDraw; afterDraw = null; done() }
    if (paused) frozen = true
    // Once it has been on screen a while, a tiny picture of it is kept for the next time the panel opens.
    if (!alone && current.id !== stillFor && now - shownAt > 1500) { stillFor = current.id; keepStill(current.id) }
  }
  frame = requestAnimationFrame(render)

  return {
    kind: 'glass',
    setMood(name) {
      if (END_KIND[name]) { startEnd(name); mood = 'idle' }
      else {
        mood = name || 'idle'
        if (mood !== 'idle') { endOn = false; endUntil = 0 }   // busy again: the end gives way
      }
      mini?.setMood(name)
    },
    // One of find · read · edit · run · web · bg, or '' for none.
    setKind(name) { kindName = Object.hasOwn(KIND_MODE, name || '') ? name : ''; mini?.setKind?.(kindName) },
    setLevel(value) { rawLevel = Math.min(1, Math.max(0, Number(value) || 0)); mini?.setLevel(value) },
    setMic(value) { rawMic = Math.min(1, Math.max(0, Number(value) || 0)); mini?.setMic(value) },
    setColor(next) { tint = linear(next); hex = next; mini?.setColor(next) },
    // The room stays as its last picture, without the ball in it; back, the ball returns where it was.
    pause(on) { paused = Boolean(on); frozen = false; ballAway = paused || Boolean(mini) },
    // The small ball on the mic: a host element to draw it in, or null to bring it back here.
    setMini(h) {
      mini?.destroy(); mini = null
      miniHost = h || null
      ballAway = Boolean(h)
      if (!h) return
      const scene = pending || current
      mini = mount(h, { color: hex, background: scene?.id || background, inside: scene?.inside || inside, alone: true })
      mini?.setFollow(false)
      /* The ball only, never the room. It used to draw the whole scene wherever no panel was, on the idea that the two
         pictures were one -- but the small one's shift, lift and zoom are the BALL's flight to the
         mic, and those three move the CAMERA, so its room flew down and shrank with it while the
         big one's stayed put. Measured: sending the ball to the mic's corner took the whole studio
         off the bottom of the screen. The room belongs to the big scene, which draws it without a
         ball while the small one has it, and the small one is now only what it is called. */
      mini?.setHalo?.(0); mini?.setHoles?.(holes); mini?.setFlow?.(flow)
      mini?.setMood(mood); mini?.setKind?.(kindName); mini?.setLevel(rawLevel); mini?.setMic(rawMic)
    },
    // Move the ball (and the room with it) to sit in the space the side panels leave. Eased here.
    setShift(px) { jelly.setShift(px) },
    // How big it is for the space it has: 1 is its usual size. A spring, like the shift.
    setZoom(k) { jelly.setZoom(k) },
    // Whether it leans after the mouse at all.
    setFollow(on) { follow = !!on; if (!follow) jelly.setPointer(null) },
    // May it leave its window? Off for every ball but the eye's, which slides out past the screen's edge.
    setFree(on) { jelly.free = !!on },
    // Where the big ball is on screen right now, CSS px: its centre and width (radius 0.55 at 5 units,
    // focal 1.9 -> 0.418 of the height across). For the flight to the mic (layout.js).
    ballAt() {
      const H = host.clientHeight
      return { x: host.clientWidth / 2 + jelly.view + jelly.offset[0], y: H / 2 - jelly.lift - jelly.offset[1], d: 0.418 * H * jelly.zoom }
    },
    // Send this ball -- or the small one, when there is one -- to {x, y, d} on the screen: it flies there
    // on its springs, or with `jump` is there at once. The small one is drawn over the whole window, so it
    // stays sharp at every size on the way instead of coming out blurred and then rendering.
    flyTo(ball, jump = false) {
      const body = mini ? mini.body : jelly
      const W = host.clientWidth, H = Math.max(1, host.clientHeight)
      body.setShift(ball.x - W / 2)
      body.setLift(H / 2 - ball.y)
      body.setZoom(ball.d / (0.418 * H))
      if (jump) body.jump()
    },
    miniAt: () => mini?.ballAt() || null,
    // The small one's flight calmer (the way back) or as it was (the way to the mic). jelly.js settle.
    // 0.7, not all the way: shaking ~1.3 s instead of ~3.7, and still some life in it (less shaking, not none)
    settleFlight(on) { if (mini?.body) mini.body.settle = on ? 0.7 : 0 },
    setFlow(v) { flow = Number(v) || 0 },
    setHalo(k) { halo = Math.min(1, Math.max(0, Number(k) || 0)) },
    // The panels the small one is drawn over (layout.js, every frame while it is out): [{left, top, right, bottom}]
    setHoles(list) { holes = list || []; mini?.setHoles(list) },
    // The big ball back on screen while the small one is still there -- it fades out over it (layout.js).
    // The big one takes the small one's motion as it is: where it is, how fast, and its wobble. It came
    // back at rest before, so the last shakes of the flight stopped dead at the hand-over: still
    // shaking, then suddenly cut and still. Same springs from the same state,
    // so under the fade both move alike, and the big one rings out on its own.
    /* `onDrawn` fires after this scene has actually repainted with the ball back in it -- which is
       what the caller needs before it takes the small one away. It used to count two animation frames, which was right until the scene
       got a 30-a-second cap: two frames can now go by with no repaint at all, and the small one
       left while this one still had nothing, so the ball -- and on the studio and the light slabs
       its reflection with it -- blinked out for a frame. */
    showBall(onDrawn) {
      if (onDrawn) afterDraw = onDrawn
      ballAway = false
      const m = mini?.body
      if (!m) return
      jelly.settle = m.settle; settleUntil = performance.now() + 1200
      // the small one does not lean; the big one keeps its lean and is placed so it is drawn where the small one is
      jelly.shift = m.shift + m.nudge[0] - jelly.nudge[0]; jelly.shiftV = m.shiftV
      jelly.lift = m.lift + m.nudge[1] - jelly.nudge[1]; jelly.liftV = m.liftV
      jelly.zoom = m.zoom; jelly.zoomV = m.zoomV
      for (const i of [0, 1]) {
        jelly.strain[i] = m.strain[i]; jelly.strainV[i] = m.strainV[i]
        jelly.core[i] = m.core[i]; jelly.coreV[i] = m.coreV[i]
      }
    },
    body: jelly,
    setBackground(id) {
      const next = compile(id, (pending || current)?.inside)
      if (next !== current) pending = next
      mini?.setBackground(id)
      return next.id
    },
    setInside(id) {
      const next = compile((pending || current)?.id, id)
      if (next !== current) pending = next
      mini?.setInside(id)
      return next.inside
    },
    // The dust scene's menus: nothing to do here, and the value stands as chosen.
    setShape: (id) => id,
    setOpening: (id) => id,
    setThinking: (id) => id,
    setTheme: (id) => id,
    // `scale` and bgWidth/bgHeight are the BACKGROUND's buffer; width/height are the canvas, which
    // is the screen's own resolution and is what the ball is drawn at.
    stats: () => ({ ms: smoothMs, fps: 1000 / smoothMs, scale, width: canvas.width, height: canvas.height,
                    bgWidth: bgW, bgHeight: bgH, twoPass: Boolean(!alone && blit && bgFbo && current?.soft),
                    background: current?.id || null, inside: current?.inside || null, compiling: pending?.key || null }),
    destroy() {
      stopped = true
      mini?.destroy()
      cancelAnimationFrame(frame)
      removeEventListener('resize', resized)
      if (bgFbo) gl.deleteFramebuffer(bgFbo)
      if (bgTex) gl.deleteTexture(bgTex)
      if (blit) gl.deleteProgram(blit.p)
      gl.getExtension('WEBGL_lose_context')?.loseContext()
      canvas.remove()
      if (!alone) host.style.backgroundImage = ''
    },
  }
}
