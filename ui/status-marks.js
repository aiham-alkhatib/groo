/* The mark beside the status line: what the minion is doing, drawn in our own line.

   Eight states:
     think · find (logo) · read · edit
     run · web (logo) · bg (logo) · wait
   Those marked "logo" come out of the logo, at 34 px on its own line, the dots
   a little bigger: signs never under 1.1 px, the dots r 3.3 instead of 2.81. The others stand alone,
   filling the box with one line width (BARE, below).
   LOGO_D is the path of assets/groo/groo-mono.svg (tests/test_status_marks.mjs holds them equal).

   `kindOf` is pure (tests/test_status_marks.mjs); `makeMarks` only draws the kind it is given. */

/* Which of the eight a moment is. `tool` is the last tool of the turn (the `activity` event's name). */
export function kindOf({ facts = {}, tool = '', jobs = 0 } = {}) {
  if (facts.waiting) return 'wait'
  if (facts.working || facts.speaking) return tool && facts.working ? toolKind(tool) : 'think'
  return jobs ? 'bg' : ''
}

const TOOLS = {
  Glob: 'find', Grep: 'find', LS: 'find',
  Read: 'read', NotebookRead: 'read',
  Write: 'edit', Edit: 'edit', MultiEdit: 'edit', NotebookEdit: 'edit',
  WebSearch: 'web', WebFetch: 'web',
  Task: 'bg', Agent: 'bg',
  Bash: 'run', PowerShell: 'run',
}
// The panel's own tools come as mcp__<server>__<name>: what they do, by name. (Without this the broker's
// edit_file / write_file showed as thinking, and view_image / run_skill_program too.)
const OWN = [[/(^|_)(run_app|run_skill_program)$/, 'run'], [/(^|_)(pdf_\w+|cad_read|read_\w+|view_image|keep_reference)$/, 'read'],
  [/(^|_)(find|search|list)_?\w*$/, 'find'], [/(^|_)(hand_over|edit_\w+|write_\w+)$/, 'edit']]
export function toolKind(tool) {
  const name = String(tool || '')
  if (TOOLS[name]) return TOOLS[name]
  const own = name.split('__').pop()
  for (const [pattern, kind] of OWN) if (pattern.test(own)) return kind
  return 'think'
}

// ---- drawing (geometry: the logo's circle, where its line starts and ends, the three dots) ----
const NS = 'http://www.w3.org/2000/svg'
const C = [48.7, 51], R = 39.5, START = -51.5, END = 3, DOTS = [-11.1, -25.5, -39.9]
const rad = (a) => a * Math.PI / 180
const pt = (a, r = R) => [C[0] + r * Math.cos(rad(a)), C[1] + r * Math.sin(rad(a))]
const f = (n) => n.toFixed(2)
const SPINE = `M${pt(START).map(f).join(' ')}A${R} ${R} 0 1 0 ${pt(END).map(f).join(' ')}`
const ORIGIN = `${C[0]}px ${C[1]}px`
const ease = 'cubic-bezier(.45, 0, .2, 1)'
// the signs' stroke: bold at 20 px, thin on the real logo -- never under m.min (1.1 px at the size drawn)
const sw = (m, k = 1) => Math.max((m.bold ? 5 : 2.6) * k, m.min)
let uid = 0

function svgEl(tag, attrs = {}) { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e }

/* The bold logo: its line under a mask (so a motion can draw or light part of it), and the three dots, each
   in a group turned about the centre with an inner one moved along its own radius. */
function logo(svg, thin, min = 0, dot = 2.81) {
  const id = 'sm' + (++uid)
  const defs = svgEl('defs')
  defs.innerHTML = `<mask id="${id}" maskUnits="userSpaceOnUse" x="-20" y="-20" width="140" height="140"><path d="${SPINE}" fill="none" stroke="#fff" stroke-width="22" pathLength="1" stroke-dasharray="1 1"/></mask>`
  const all = svgEl('g'), ink = svgEl('g', { mask: `url(#${id})` })
  ink.append(thin ? svgEl('path', { d: thin, fill: 'currentColor' }) : svgEl('path', { d: SPINE, fill: 'none', stroke: 'currentColor', 'stroke-width': 11, 'stroke-linecap': 'round' }))
  all.append(ink)
  const dots = [], outs = [], dotEls = []
  DOTS.forEach((a) => {
    const g = svgEl('g'), o = svgEl('g'), d = svgEl('circle', { cx: f(pt(a)[0]), cy: f(pt(a)[1]), r: thin ? dot : 9, fill: 'currentColor' })
    o.append(d); g.append(o); all.append(g)
    dots.push(g); outs.push(o); dotEls.push(d)
  })
  const extra = svgEl('g')
  all.append(extra)
  svg.append(defs, all)
  return { svg, defs, all, ink, dots, outs, dotEls, extra, bold: !thin, min, dot }
}

const loop = (el, frames, duration, opts = {}) => el.animate(frames, { duration, iterations: Infinity, easing: ease, ...opts })
const turn = (deg) => ({ transform: `rotate(${deg}deg)`, transformOrigin: ORIGIN })
const outBy = (i, k) => { const a = rad(DOTS[i]); return { transform: `translate(${f(Math.cos(a) * k)}px, ${f(Math.sin(a) * k)}px)` } }
const times = (frames, offsets) => frames.map((fr, i) => ({ ...fr, offset: offsets[i] }))
const line = (m, d, k = 1) => { const p = svgEl('path', { d, fill: 'none', stroke: 'currentColor', 'stroke-width': sw(m, k), 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }); m.extra.append(p); return p }

const MOTIONS = {
  // the logo without its dots, and three bubbles out of its gap, small to large, leaning up as they go
  think: (m) => {
    m.dots.forEach((d) => d.remove())
    const small = !m.bold && m.dot > 2.81            // at 40 px and under: bigger and bolder, as the dots are
    ;[[R + 7, -22, 3.2], [R + 17, -32, 5.4], [R + 32, -44, 8.6]].forEach(([dist, a, r], i) => {
      const p = pt(a, dist)
      const c = svgEl('circle', { cx: f(p[0]), cy: f(p[1]), r: f(r * (small ? 1.3 : 1)), fill: 'none', stroke: 'currentColor', 'stroke-width': m.bold ? 5 : small ? 3.4 : 2.4 })
      m.extra.append(c)
      loop(c, times([{ opacity: 0 }, { opacity: 0 }, { opacity: 1 }, { opacity: 1 }, { opacity: 0 }], [0, i * .14, i * .14 + .12, .8, 1]), 3200)
    })
  },
  // the last dot opens into a ring and goes round the circle (logo)
  find: (m) => {
    loop(m.dots[2], [turn(0), turn(-360)], 3000)
    const r0 = m.bold ? 9 : m.dot, r1 = m.bold ? 9 : 6, w = m.bold ? 4 : Math.max(2.2, m.min)
    m.dotEls[2].animate([{ r: r0, fill: 'currentColor', stroke: 'none' }, { r: r1, fill: 'none', stroke: 'currentColor', strokeWidth: w, offset: .2 }, { r: r1, fill: 'none', stroke: 'currentColor', strokeWidth: w, offset: .8 }, { r: r0, fill: 'currentColor', stroke: 'none' }], { duration: 3000, iterations: Infinity, easing: ease })
  },
  // two waves leave the gap (logo)
  web: (m) => {
    const c = pt(-25.5, R + 2), r = 10, o = `${f(c[0])}px ${f(c[1])}px`
    for (const k of [0, 1]) {
      const a = line(m, `M${f(c[0] + r * Math.cos(rad(-75)))} ${f(c[1] + r * Math.sin(rad(-75)))}A${r} ${r} 0 0 1 ${f(c[0] + r * Math.cos(rad(25)))} ${f(c[1] + r * Math.sin(rad(25)))}`)
      loop(a, [{ transform: 'scale(.4)', transformOrigin: o, opacity: 0 }, { opacity: 1, offset: .3 }, { transform: 'scale(1.6)', transformOrigin: o, opacity: 0 }], 2200, { delay: k * 1100, easing: 'ease-out' })
    }
  },
  // a see-through copy behind, moved aside, its dots at work; the logo in front stays clear
  bg: (m) => {
    const back = svgEl('g')
    back.append(m.ink.cloneNode(true), ...m.dots.map((d) => d.cloneNode(true)))
    back.style.opacity = .35
    back.style.transform = 'translate(12px, 9px)'
    m.svg.insertBefore(back, m.all)
    ;[...back.children].slice(1).forEach((g, i) => loop(g.firstChild, [outBy(i, 0), outBy(i, 7), outBy(i, 0)], 1400, { delay: i * 200 }))
  },
}

/* Five of them without the logo. Inside the logo
   the window and the console were ~10 px wide at 34 and their lines ~1.1 px, so they blurred. Alone, each motion
   fills the box: drawn on a 34-unit grid (one unit a pixel at 34), one line width for all (BARE_W), the same
   motions as before. find · web · bg keep the logo, and think uses it too (MOTIONS above). */
const BOX = 34, MID = BOX / 2, BARE_W = 1.5
const bareLine = (g, d, w = BARE_W) => { const p = svgEl('path', { d, fill: 'none', stroke: 'currentColor', 'stroke-width': w, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }); g.append(p); return p }
// the window and the console: one frame, 26 x 20, in the middle
const FW = 26, FH = 20, FX = (BOX - FW) / 2, FY = (BOX - FH) / 2
const frame = (g) => g.append(svgEl('rect', { x: FX, y: FY, width: FW, height: FH, rx: 3, fill: 'none', stroke: 'currentColor', 'stroke-width': BARE_W }))
// the logo's three dots: on an arc as they sit on the logo, each moving out along its own radius
const WC = [MID, 43], WR = 26, WA = [-118, -90, -62], WDOT = 3, WOUT = 5

const BARE = {
  // a program window, a lit line scanning it top to bottom
  read: (g) => {
    frame(g)
    bareLine(g, `M${FX} ${FY + 5.5}H${FX + FW}`)
    for (const k of [0, 1, 2]) g.append(svgEl('circle', { cx: FX + 3.5 + k * 3, cy: FY + 2.8, r: .9, fill: 'currentColor' }))
    const scan = bareLine(g, `M${FX + 4} ${FY + 9}H${FX + FW - 4}`)
    loop(scan, [{ transform: 'translateY(0px)', opacity: 0 }, { opacity: 1, offset: .15 }, { opacity: 1, offset: .85 }, { transform: `translateY(${FH - 12}px)`, opacity: 0 }], 1800, { easing: 'linear' })
  },
  // a console: rows rise one after the other, the cursor blinks
  edit: (g, defs) => {
    const id = 'sk' + (++uid)
    frame(g)
    defs.insertAdjacentHTML('beforeend', `<clipPath id="${id}"><rect x="${FX + 1.5}" y="${FY + 1.5}" width="${FW - 3}" height="${FH - 7}"/></clipPath>`)
    const clip = svgEl('g', { 'clip-path': `url(#${id})` }), rows = svgEl('g')
    ;[13, 8, 16, 6, 11, 14].forEach((len, i) => bareLine(rows, `M${FX + 4} ${FY + 4.5 + i * 4.5}H${FX + 4 + len}`))
    clip.append(rows); g.append(clip)
    loop(rows, [{ transform: 'translateY(0px)' }, { transform: 'translateY(-9px)' }], 1400, { easing: 'steps(2, end)' })
    const cur = bareLine(g, `M${FX + 4} ${FY + FH - 3.5}H${FX + 8.5}`)
    loop(cur, [{ opacity: 1 }, { opacity: 1, offset: .5 }, { opacity: 0, offset: .5 }, { opacity: 0 }], 900, { easing: 'linear' })
  },
  // a wire cube turning; redrawn each frame, timed by a stand-in animation
  run: (g) => {
    const s = 7.5, tilt = rad(24), p = svgEl('path', { fill: 'none', stroke: 'currentColor', 'stroke-width': BARE_W, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' })
    g.append(p)
    const V = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1], [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]]
    const E = [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]]
    const draw = (t) => {
      const th = t * Math.PI * 2
      const q = V.map(([x, y, z]) => { const x1 = x * Math.cos(th) + z * Math.sin(th), z1 = -x * Math.sin(th) + z * Math.cos(th); return [MID + x1 * s, MID + (y * Math.cos(tilt) - z1 * Math.sin(tilt)) * s] })
      p.setAttribute('d', E.map(([i, j]) => `M${f(q[i][0])} ${f(q[i][1])}L${f(q[j][0])} ${f(q[j][1])}`).join(''))
    }
    draw(0)
    const clock = loop(g, [{ opacity: 1 }, { opacity: 1 }], 4000, { easing: 'linear' })
    // One frame loop at most, and none while the clock is paused (reduced motion), the page is hidden or the
    // mark is out of the page (otherwise it goes on redrawing one frame while paused). `wake`
    // starts it again from the clock as it is now; nothing to catch up.
    let frame = 0
    const live = () => clock.playState === 'running' && g.isConnected && !document.hidden
    const cubeTick = () => { frame = 0; if (!live()) return; draw(((clock.currentTime || 0) % 4000) / 4000); frame = requestAnimationFrame(cubeTick) }
    const wake = () => { if (!frame && live()) frame = requestAnimationFrame(cubeTick) }
    document.addEventListener('visibilitychange', wake)
    return { wake, stop: () => { cancelAnimationFrame(frame); frame = 0; document.removeEventListener('visibilitychange', wake) } }
  },
  // the three dots go out and back one after the other
  wait: (g) => WA.forEach((a, i) => {
    const o = svgEl('g'), [ux, uy] = [Math.cos(rad(a)), Math.sin(rad(a))]
    o.append(svgEl('circle', { cx: f(WC[0] + WR * ux), cy: f(WC[1] + WR * uy), r: WDOT, fill: 'currentColor' }))
    g.append(o)
    const by = (k) => ({ transform: `translate(${f(ux * k)}px, ${f(uy * k)}px)` })
    loop(o, [by(0), by(WOUT), by(0), by(0)], 1800, { delay: i * 200 })
  }),
}

/* The sign beside a conversation in the list:
     work -- the status line's grains going round (statusline.js);
     wait -- the logo drawn for icon size, its three dots going out and back, in the colour that asks them.
   The list is drawn again on every event, so each sign keeps one clock with the page's: a new one picks up where
   the last was instead of starting over. Still under reduced motion. */
const GRAIN_MS = { g1: 1400, g2: 2100, g3: 2900 }
const SR = 9, SC = 12, SGAP = -24, SHALF = 55, SDOTS = [SGAP - 27, SGAP, SGAP + 27]
const spt = (a) => [SC + SR * Math.cos(rad(a)), SC + SR * Math.sin(rad(a))]
export function listMark(kind, grains) {
  const quiet = !!globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
  const now = globalThis.performance?.now() ?? 0
  if (kind === 'work') {
    const svg = grains()
    svg.classList.add('ef-list-mark')
    for (const g of svg.querySelectorAll('.status-grain')) {
      const ms = GRAIN_MS[[...g.classList].find((c) => GRAIN_MS[c])] || 1400
      g.style.animationDelay = `-${Math.round(now % ms)}ms`
    }
    return svg
  }
  if (kind !== 'wait') return null
  const svg = svgEl('svg', { viewBox: '0 0 24 24', width: 16, height: 16, 'aria-hidden': 'true', class: 'ef-list-mark' })
  svg.append(svgEl('path', { d: `M${spt(SGAP - SHALF).map(f).join(' ')}A${SR} ${SR} 0 1 0 ${spt(SGAP + SHALF).map(f).join(' ')}`, fill: 'none', stroke: 'currentColor', 'stroke-width': 2.4, 'stroke-linecap': 'round' }))
  SDOTS.forEach((a, i) => {
    const g = svgEl('g'), [x, y] = spt(a)
    g.append(svgEl('circle', { cx: f(x), cy: f(y), r: 1.5, fill: 'currentColor' }))
    svg.append(g)
    if (quiet) return
    const by = (k) => ({ transform: `translate(${f(Math.cos(rad(a)) * k)}px, ${f(Math.sin(rad(a)) * k)}px)` })
    loop(g, [by(0), by(2.2), by(0), by(0)], 1800, { delay: i * 200 }).startTime = 0
  })
  return svg
}
export const BARE_KINDS = Object.keys(BARE)

export const LOGO_D = 'M2.5 50a25.5 25.5 0 1 1 51 0a25.5 25.5 0 1 1 -51 0M11.5 50a16.5 16.5 0 1 0 33 0a16.5 16.5 0 1 0 -33 0M46.5 50a25.5 25.5 0 1 1 51 0a25.5 25.5 0 1 1 -51 0M55.5 50a16.5 16.5 0 1 0 33 0a16.5 16.5 0 1 0 -33 0M25 55a8 8 0 1 1 16 0a8 8 0 1 1 -16 0M69 55a8 8 0 1 1 16 0a8 8 0 1 1 -16 0'
export const SIZE = 34

/* Going from one mark to the next:
   - the new one comes in over the old, and only then the old goes: what the two share (the window frame of
     read and edit, the logo of find · web · bg) stays still instead of dimming through the swap;
   - marks that share nothing also grow in and shrink out, from the middle;
   - each stays at least DWELL ms: a minion going through five tools in a second shows the last one, not a flicker;
   - with reduced motion: straight to the new one. */
const IN = 200, OUT = 220, OUT_AFTER = 90, DWELL = 450
const FAMILY = { read: 'frame', edit: 'frame', think: 'logo', find: 'logo', web: 'logo', bg: 'logo' }
const swap = 'cubic-bezier(.2, .8, .2, 1)'
const ORIGIN_BOX = `${MID}px ${MID}px`

/* The mark: one svg; each kind is a layer in it, faded over the one before. */
export function makeMarks({ thin = LOGO_D, size = SIZE } = {}) {
  const svg = svgEl('svg', { viewBox: `0 0 ${BOX} ${BOX}`, width: size, height: size, 'aria-hidden': 'true', class: 'status-mark ef-mark' })
  const quiet = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')
  const still = () => !!quiet?.matches
  const clock = () => globalThis.performance?.now() ?? Date.now()
  let now = null, want = null, shownAt = -Infinity, timer = 0, layer = null
  const ctls = new WeakMap()                       // a layer -> its frame loop's { wake, stop } (the cube's)

  const draw = (kind) => {
    const g = svgEl('g'), inner = svgEl('svg', { width: BOX, height: BOX, overflow: 'visible' })
    inner.style.overflow = 'visible'
    g.append(inner)
    if (BARE[kind]) {
      inner.setAttribute('viewBox', `0 0 ${BOX} ${BOX}`)
      const defs = svgEl('defs'), parts = svgEl('g')
      inner.append(defs, parts)
      const ctl = BARE[kind](parts, defs)
      if (ctl) ctls.set(g, ctl)
    } else {
      inner.setAttribute('viewBox', kind === 'think' ? '-6 -18 140 124' : '-6 -6 112 112')
      // the logo's dots are r 2.81; at 40 px and under a little bigger: 3.3 is the most
      // that keeps a pixel between them (they sit 9.9 apart)
      MOTIONS[kind](logo(inner, thin, thin ? 112 / size * 1.1 : 0, thin && size <= 40 ? 3.3 : 2.81))
    }
    return g
  }
  // Reduced motion turned on or off while a mark shows: its endless motions pause or go on then, not at the next `set`.
  const endless = (g) => g.getAnimations({ subtree: true }).filter((a) => a.effect?.getTiming().iterations === Infinity)
  const hush = () => {
    if (!layer) return
    for (const a of endless(layer)) { if (still()) a.pause(); else a.play() }
    ctls.get(layer)?.wake()
  }
  const leave = (g, shrink) => {
    if (!g) return
    const gone = () => { ctls.get(g)?.stop(); for (const a of g.getAnimations({ subtree: true })) a.cancel(); g.remove() }
    if (still()) return gone()
    g.animate([{ opacity: 1, transform: 'scale(1)', transformOrigin: ORIGIN_BOX },
      { opacity: 0, transform: `scale(${shrink ? .72 : 1})`, transformOrigin: ORIGIN_BOX }],
    { duration: OUT, delay: OUT_AFTER, easing: swap, fill: 'forwards' }).finished.then(gone, gone)
  }
  const show = (kind) => {
    if (kind === now) return
    const before = now
    now = kind
    shownAt = clock()
    svg.dataset.kind = kind || ''
    const old = layer
    layer = null
    const apart = !before || !kind || !FAMILY[before] || FAMILY[before] !== FAMILY[kind]
    leave(old, apart)
    if (!kind) { quiet?.removeEventListener?.('change', hush); return }
    layer = draw(kind)
    svg.append(layer)
    quiet?.addEventListener?.('change', hush)
    if (still()) { for (const a of svg.getAnimations({ subtree: true })) a.pause(); return }
    ctls.get(layer)?.wake()
    layer.animate([{ opacity: 0, transform: `scale(${apart ? .72 : 1})`, transformOrigin: ORIGIN_BOX },
      { opacity: 1, transform: 'scale(1)', transformOrigin: ORIGIN_BOX }], { duration: IN, easing: swap })
  }
  return {
    el: svg,
    get kind() { return now },
    set(kind) {
      ctls.get(layer)?.wake()                      // put back in the page after it was taken out: drawn again
      kind = kind || ''
      if (kind && !MOTIONS[kind] && !BARE[kind]) kind = 'think'
      if (kind === want && (timer || kind === (now || ''))) return
      want = kind
      clearTimeout(timer)
      timer = 0
      const left = shownAt + DWELL - clock()
      if (left > 0 && now && kind && !still()) { timer = setTimeout(() => { timer = 0; show(want) }, left); return }
      show(kind)
    },
  }
}
