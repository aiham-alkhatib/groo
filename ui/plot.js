/* The board's drawings: bars, a line, a ring, a table and one big number, from what the
   program computed (charts.py). Nothing here adds or averages a value: the only arithmetic is where a
   value sits on the drawing and which round numbers mark the scale.

   Each function returns SVG or HTML as text, every word in it escaped (a column's name is the user's).
   The SVG keeps its own left-to-right on the Arabic page (`direction="ltr"`), as the markets chart does:
   the first label sits where the file's first row is. Colour is the agent's own (--tint) and steps of it;
   "the rest" of a ring is grey. */

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

/* A number as the page shows it: the reader's language, Latin digits, every decimal the program gave
   (up to six), so the drawing never shows less than was computed. `short` is for the scale only. */
export function fmt(n, lang = 'en', { short = false } = {}) {
  if (n == null || !Number.isFinite(n)) return '–'
  const locale = lang === 'ar' ? 'ar' : 'en-GB'
  const opts = short ? { notation: 'compact', maximumFractionDigits: 1 } : { maximumFractionDigits: 6 }
  return new Intl.NumberFormat(locale, { ...opts, numberingSystem: 'latn' }).format(n)
}

/* Round marks for a scale from lo to hi: 1, 2 or 5 times a power of ten, zero always on it. */
export function ticks(values, count = 4) {
  const vs = values.filter((v) => v != null && Number.isFinite(v))
  let lo = Math.min(0, ...vs), hi = Math.max(0, ...vs)
  if (lo === hi) hi = lo + 1
  const raw = (hi - lo) / count
  const pow = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map((m) => m * pow).find((s) => s >= raw)
  // whole steps counted, then each mark rounded to the step's own digits: 3 × 0.1 is 0.3 here, not 0.30000000000000004
  const clean = (k) => Number((k * step).toPrecision(12))
  const from = Math.floor(lo / step), to = Math.ceil(hi / step)
  const marks = []
  for (let k = from; k <= to; k++) marks.push(clean(k))
  return { lo: clean(from), hi: clean(to), marks }
}

const SHADES = [1, 0.62, 0.4, 0.26]
export const seriesColor = (i) => i === 0 ? 'var(--tint)' : `color-mix(in oklab, var(--tint) ${Math.round(SHADES[i % SHADES.length] * 100)}%, rgb(var(--glint)))`

/* Which labels to write under the axis: all when they fit, else every k-th and the last. */
function shownLabels(n, room) {
  const every = Math.max(1, Math.ceil(n / Math.max(1, room)))
  return (i) => i % every === 0 || i === n - 1
}

function frame(width, height, body, label) {
  return `<svg class="pl" viewBox="0 0 ${width} ${height}" direction="ltr" role="img" aria-label="${esc(label)}">${body}</svg>`
}

function axis({ width, height, pad, scale, lang, small }) {
  const y = (v) => pad.t + (1 - (v - scale.lo) / (scale.hi - scale.lo)) * (height - pad.t - pad.b)
  let out = ''
  for (const m of scale.marks) {
    out += `<line class="pl-grid${m === 0 ? ' pl-zero' : ''}" x1="${pad.l}" x2="${width - pad.r}" y1="${y(m)}" y2="${y(m)}"/>`
    if (!small) out += `<text class="pl-tick" x="${width - pad.r + 6}" y="${y(m) + 4}">${esc(fmt(m, lang, { short: true }))}</text>`
  }
  return { out, y }
}

/* Bars, side by side for each label when there are several columns. */
export function barSvg(labels, sets, { width = 640, height = 260, lang = 'en', small = false, title = '' } = {}) {
  const pad = small ? { t: 6, r: 6, b: 6, l: 6 } : { t: 12, r: 52, b: 34, l: 8 }
  const scale = ticks(sets.flatMap((s) => s.values))
  const { out: grid, y } = axis({ width, height, pad, scale, lang, small })
  const band = (width - pad.l - pad.r) / Math.max(1, labels.length)
  const inner = band * (labels.length > 24 ? 0.86 : 0.7)
  const bw = inner / Math.max(1, sets.length)
  const show = shownLabels(labels.length, Math.floor((width - pad.l - pad.r) / 64))
  let bars = '', names = ''
  labels.forEach((label, i) => {
    const x0 = pad.l + band * i + (band - inner) / 2
    sets.forEach((s, j) => {
      const v = s.values[i]
      if (v == null) return
      const top = y(Math.max(v, 0)), bottom = y(Math.min(v, 0))
      bars += `<rect class="pl-bar" style="--i:${i};fill:${seriesColor(j)}" x="${x0 + bw * j}" y="${top}" width="${Math.max(1, bw - 2)}" height="${Math.max(0.5, bottom - top)}" rx="${Math.min(3, bw / 4)}"><title>${esc(label)}${sets.length > 1 ? ' · ' + esc(s.name) : ''}: ${esc(fmt(v, lang))}</title></rect>`
    })
    if (!small && show(i)) names += `<text class="pl-name" x="${x0 + inner / 2}" y="${height - pad.b + 18}" text-anchor="middle">${esc(cut(label, 12))}</text>`
  })
  return frame(width, height, grid + bars + names, title)
}

/* A line for each column; a period with no value is a gap, never a fall to zero. */
export function lineSvg(labels, sets, { width = 640, height = 260, lang = 'en', small = false, title = '' } = {}) {
  const pad = small ? { t: 8, r: 8, b: 8, l: 8 } : { t: 12, r: 52, b: 34, l: 14 }
  const scale = ticks(sets.flatMap((s) => s.values))
  const { out: grid, y } = axis({ width, height, pad, scale, lang, small })
  const x = (i) => pad.l + (labels.length < 2 ? (width - pad.l - pad.r) / 2 : (i / (labels.length - 1)) * (width - pad.l - pad.r))
  let lines = '', names = ''
  sets.forEach((s, j) => {
    let d = '', pen = false
    s.values.forEach((v, i) => {
      if (v == null) { pen = false; return }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`
      pen = true
    })
    lines += `<path class="pl-line" style="--i:${j};stroke:${seriesColor(j)}" d="${d}" pathLength="1"/>`
    if (!small) s.values.forEach((v, i) => {
      if (v != null) lines += `<circle class="pl-dot" style="fill:${seriesColor(j)}" cx="${x(i)}" cy="${y(v)}" r="3"><title>${esc(labels[i])}${sets.length > 1 ? ' · ' + esc(s.name) : ''}: ${esc(fmt(v, lang))}</title></circle>`
    })
  })
  const show = shownLabels(labels.length, Math.floor((width - pad.l - pad.r) / 72))
  if (!small) labels.forEach((label, i) => { if (show(i)) names += `<text class="pl-name" x="${x(i)}" y="${height - pad.b + 18}" text-anchor="middle">${esc(cut(label, 12))}</text>` })
  return frame(width, height, grid + lines + names, title)
}

/* A ring: one column's share per label, the largest first; `rest` is what the program summed beyond them. */
export function pieSvg(labels, values, { rest = null, size = 220, title = '', lang = 'en' } = {}) {
  const parts = labels.map((l, i) => ({ label: l, value: values[i] ?? 0 })).filter((p) => p.value > 0)
  if (rest?.value > 0) parts.push({ label: null, value: rest.value, rest: true })
  const total = parts.reduce((a, p) => a + p.value, 0)
  const r = size / 2 - 14, c = size / 2
  let at = 0, arcs = ''
  parts.forEach((p, i) => {
    const share = total ? p.value / total : 0
    const colour = p.rest ? 'var(--ink-3)' : `color-mix(in oklab, var(--tint) ${Math.round(100 - i * (70 / Math.max(1, parts.length)))}%, rgb(var(--night)))`
    // a circle's stroke, cut by a dash to its share: one round end of the ring per part, no path arithmetic
    arcs += `<circle class="pl-arc" style="--i:${i};stroke:${colour}" cx="${c}" cy="${c}" r="${r}" pathLength="1" stroke-dasharray="${Math.max(0, share - 0.004)} 1" stroke-dashoffset="${-at}" transform="rotate(-90 ${c} ${c})"><title>${esc(p.label ?? '')}: ${esc(fmt(p.value, lang))}</title></circle>`
    at += share
  })
  return frame(size, size, arcs, title)
}

/* The legend under a ring: each label with its value, the program's numbers as they came. */
export function pieLegend(labels, values, { rest = null, restLabel = '', lang = 'en' } = {}) {
  const rows = labels.map((l, i) => [l, values[i], i])
  if (rest?.value > 0) rows.push([restLabel, rest.value, -1])
  return `<ul class="pl-legend">${rows.map(([l, v, i]) => `<li><i style="background:${i < 0 ? 'var(--ink-3)' : `color-mix(in oklab, var(--tint) ${Math.round(100 - i * (70 / Math.max(1, rows.length)))}%, rgb(var(--night)))`}"></i><span>${esc(l)}</span><b>${esc(fmt(v, lang))}</b></li>`).join('')}</ul>`
}

/* A table: a row per label, a column per measured column; the totals row only where the program's
   total means the sum of what is shown (sum and count). */
export function tableHtml(chart, { lang = 'en', totalLabel = '' } = {}) {
  const sets = chart.sets || []
  const head = `<tr><th>${esc(chart.x || '')}</th>${sets.map((s) => `<th>${esc(s.name || '')}</th>`).join('')}</tr>`
  const body = (chart.labels || []).map((l, i) => `<tr><td>${esc(l)}</td>${sets.map((s) => `<td>${esc(fmt(s.values[i], lang))}</td>`).join('')}</tr>`).join('')
  let foot = ''
  if (!chart.cut && chart.agg === 'sum' && chart.sums?.length) foot = `<tr class="pl-tot"><td>${esc(totalLabel)}</td>${chart.sums.map((s) => `<td>${esc(fmt(s.total, lang))}</td>`).join('')}</tr>`
  else if (!chart.cut && chart.agg === 'count' && !(chart.y || []).length) foot = `<tr class="pl-tot"><td>${esc(totalLabel)}</td><td>${esc(fmt(chart.used, lang))}</td></tr>`
  return `<table class="pl-table">${head}${body}${foot}</table>`
}

function cut(s, n) {
  const t = String(s ?? '')
  return t.length > n ? t.slice(0, n - 1) + '…' : t
}
