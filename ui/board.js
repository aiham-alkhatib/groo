/* The board on Work: the agent's charts, every number computed by the program (charts.py).

   A wall of pins, and one chart opened big beside the file's columns and the program's sums; a
   chart in the conversation pins here. The page is the agent's sandbox: charts first, plans and
   pictures after.

   The page reads; only the agent writes the request (charts.json), so nothing here can change a number.
   The switch between bar, line and table only redraws the same computed values. A file the agent writes
   redraws the board at once ('work-step', as the browser reloads). */
import { emptyState, errorPage } from './emptystate.js'
import { lang, t, tn } from './i18n.js'
import { barSvg, fmt, lineSvg, pieLegend, pieSvg, seriesColor, tableHtml } from './plot.js'

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}
const ICON = {
  back: '<path d="M12 5l-5 5 5 5"/>',
  bar: '<path d="M4 16V9M8.5 16V5M13 16v-5M17 16V7"/>',
  line: '<path d="M3.5 14l4-4.5 3.5 3 5.5-7"/>',
  pie: '<circle cx="10" cy="10" r="6.5"/><path d="M10 3.5V10l5 4"/>',
  table: '<rect x="3.5" y="4.5" width="13" height="11" rx="2"/><path d="M3.5 8.5h13M8 8.5v7"/>',
  file: '<path d="M6 3.5h5.5L15 7v9.5H6z"/><path d="M11.5 3.5V7H15"/>',
  bad: '<path d="M10 4l6.5 11.5h-13z"/><path d="M10 9v3M10 14.2v.1"/>',
  done: '<path d="M5 10.5l3 3 7-7"/>',
  pin: '<path d="M7.5 3.5h5l-.6 4.2 2.6 2.6v1.4h-9.5v-1.4l2.6-2.6z"/><path d="M10 11.7v4.8"/>',
  off: '<path d="M6 6l8 8M14 6l-8 8"/>',
}
const svg = (k, size = 15) => `<svg viewBox="0 0 20 20" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[k]}</svg>`
const WRITES = new Set(['Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'file_change'])
const KEY = (who) => `groo.board.${who}`

/* How wide a pin is on the six-column wall: what it holds decides it. */
export function spanOf(chart) {
  if (chart.error) return 2
  if (chart.kind === 'number' || chart.kind === 'pie') return 2
  if (chart.kind === 'table') return 3
  return (chart.labels || []).length > 10 ? 4 : 3
}

/* The kinds a chart may be switched to: the same values, drawn another way. A ring takes one column. */
export function kindsFor(chart) {
  if (chart.error || chart.kind === 'number') return []
  const out = ['bar', 'line', 'table']
  if ((chart.sets || []).length === 1 && !chart.by && (chart.labels || []).length > 1) out.splice(2, 0, 'pie')
  return out
}

/* Where the chart's numbers came from, in their words: "sales.xlsx · 2025". */
const source = (c) => [c.file, c.sheet].filter(Boolean).join(' · ')

function errorLine(c) {
  return t(`board.error.${c.error}`, { name: c.detail || c.file || '' })
}

/* One read of the charts, shared by the board and every chart under an answer: a conversation that
   reopens with ten of them asks the server once. A pin, or a file the agent wrote, drops it. */
const reads = new Map()
export function boardData(api, who, fresh = false) {
  const held = reads.get(who)
  if (held && !fresh && held.api === api && Date.now() - held.at < 1500) return held.p
  const p = api(`/api/charts?minion=${encodeURIComponent(who)}`)
  reads.set(who, { at: Date.now(), p, api })
  p.catch(() => { if (reads.get(who)?.p === p) reads.delete(who) })
  return p
}

/* Their pin or unpin: only the chart's `pinned` in the agent's request, against the list as it was read. The
   board and the charts under answers redraw on 'board-changed'. Throws when the list changed under them. */
export async function pinChart(api, who, id, on, seen) {
  reads.delete(who)
  try {
    return await api('/api/charts', { method: 'POST', body: JSON.stringify({ minion: who, id, on, seen }) })
  } finally {
    reads.delete(who)
    document.dispatchEvent(new CustomEvent('board-changed', { detail: { minion: who } }))
  }
}

function pinButton(c, onPress) {
  const b = el('button', 'bd-pin-btn')
  b.type = 'button'
  const on = c.pinned !== false
  b.innerHTML = svg('pin', 14)
  b.classList.toggle('on', on)
  b.setAttribute('aria-pressed', String(on))
  b.title = b.ariaLabel = t(on ? 'board.unpin' : 'board.pin')
  b.addEventListener('click', (e) => { e.stopPropagation(); onPress(b, !on) })
  return b
}

/* The charts the agent drew for one answer (hub: the reply's [[chart: id]] line), under that answer, each
   with its pin. The numbers are the program's, read now -- the same the board shows. */
export function chatCharts(api, who, ids) {
  const box = el('div', 'bd-chat')
  let drawn = false, failed = false
  function onChange(event) {
    if (drawn && !box.isConnected) { document.removeEventListener('board-changed', onChange); return }
    if (event.detail?.minion === who) paint()
  }
  document.addEventListener('board-changed', onChange)

  async function paint() {
    let got
    try { got = await boardData(api, who) } catch { got = { error: 'unreadable' } }
    drawn = true
    const list = Array.isArray(got.charts) ? got.charts : []
    const said = el('p', 'bd-err bd-chat-err', failed ? t('board.pin-failed') : '')
    said.hidden = !failed
    box.replaceChildren(...ids.map((id) => {
      const c = list.find((x) => x.id === id)
      const fig = el('figure', 'bd-said')
      if (!c) {
        fig.classList.add('bd-gone')
        fig.append(el('figcaption', null, got.error ? t(`board.error.${got.error}`) : t('board.gone')))
        return fig
      }
      const head = el('figcaption', 'bd-pin-head')
      head.append(el('h3', null, c.title || c.id))
      const src = el('span', 'bd-src', source(c))
      src.dir = 'ltr'
      head.append(src, pinButton(c, async (b, on) => {
        b.disabled = true
        failed = false
        // 'board-changed' redraws from the list as it is now; a refusal draws again, saying so, whichever lands first.
        try { await pinChart(api, who, c.id, on, got.seen || '') } catch { failed = true; paint() }
      }))
      fig.append(head)
      if (c.error) {
        const bad = el('p', 'bd-err')
        bad.innerHTML = svg('bad', 14)
        bad.append(el('span', null, errorLine(c)))
        fig.append(bad)
      } else {
        fig.append(drawing(c))
      }
      return fig
    }), said)
  }
  paint()
  return box
}

/* One chart drawn into a box at a size: the pin's small one or the open one's big one. */
export function drawing(c, { kind = c.kind, big = false } = {}) {
  const box = el('div', `bd-draw bd-${kind}`)
  const sets = (c.sets || []).map((s) => ({ ...s, name: s.name || t('board.rows') }))
  if (kind === 'number') {
    for (const s of sets) {
      const one = el('div', 'bd-num')
      one.append(el('b', null, fmt(s.values?.[0], lang)), el('span', null, s.name))
      box.append(one)
    }
    return box
  }
  if (kind === 'table') {
    box.innerHTML = tableHtml({ ...c, sets }, { lang, totalLabel: t('board.total') })
    return box
  }
  if (kind === 'pie') {
    const restLabel = c.rest ? t('board.rest', { n: c.rest.count }) : ''
    box.innerHTML = pieSvg(c.labels, sets[0]?.values || [], { rest: c.rest, size: big ? 260 : 150, title: c.title, lang }) +
      (big || (c.labels || []).length <= 4 ? pieLegend(c.labels, sets[0]?.values || [], { rest: c.rest, restLabel, lang }) : '')
    return box
  }
  const draw = kind === 'line' ? lineSvg : barSvg
  box.innerHTML = draw(c.labels || [], sets, big ? { width: 760, height: 320, lang, title: c.title }
                                                 : { width: 320, height: 120, lang, small: true, title: c.title })
  if (sets.length > 1) {
    const key = el('div', 'bd-key')
    sets.forEach((s, j) => { const k = el('span', null, s.name); k.style.setProperty('--c', seriesColor(j)); key.append(k) })
    box.append(key)
  }
  return box
}

export function boardView(api, who) {
  const wrap = el('div', 'bd')
  wrap.dataset.minion = who
  let charts = [], failed = '', open = null, seen = ''
  const onBoard = () => charts.filter((c) => c.pinned !== false)   // a chart made for one answer waits for their pin
  try { open = localStorage.getItem(KEY(who)) } catch { /* the wall */ }
  const shown = {}                                   // id -> the kind the user switched it to, this visit only

  function remember(id) {
    open = id
    try { id ? localStorage.setItem(KEY(who), id) : localStorage.removeItem(KEY(who)) } catch { /* not kept */ }
  }

  function pin(c, i) {
    const p = el('article', `bd-pin w${spanOf(c)}`)
    p.style.setProperty('--i', i)
    p.tabIndex = 0
    p.setAttribute('role', 'button')
    p.ariaLabel = `${t('board.open')}: ${c.title || c.id}`
    const head = el('header', 'bd-pin-head')
    head.append(el('h3', null, c.title || c.id))
    const src = el('span', 'bd-src', source(c))
    src.dir = 'ltr'
    const off = el('button', 'bd-off icon-btn')
    off.type = 'button'
    off.innerHTML = svg('off', 13)
    off.title = off.ariaLabel = t('board.unpin')
    off.addEventListener('click', (e) => {
      e.stopPropagation()
      off.disabled = true
      pinChart(api, who, c.id, false, seen).catch(() => { unpinFailed = true })
    })
    off.addEventListener('keydown', (e) => e.stopPropagation())
    head.append(src, off)
    p.append(head)
    if (c.error) {
      p.classList.add('bd-bad')
      const say = el('p', 'bd-err')
      say.innerHTML = svg('bad', 14)
      say.append(el('span', null, errorLine(c)))
      p.append(say)
    } else {
      p.append(drawing(c))
    }
    const go = () => { remember(c.id); paint() }
    p.addEventListener('click', go)
    p.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go() } })
    return p
  }

  function wall() {
    const w = el('div', 'bd-wall')
    onBoard().forEach((c, i) => w.append(pin(c, i)))
    return w
  }

  function sums(c) {
    const box = el('section', 'bd-sums')
    const h = el('h4')
    h.innerHTML = svg('done', 13)
    h.append(el('span', null, t('board.sums')))
    box.append(h)
    for (const s of c.sums || []) {
      const one = el('dl', 'bd-sum')
      one.append(el('dt', 'bd-sum-name', s.name))
      for (const k of ['total', 'mean', 'min', 'max', 'count']) {
        const row = el('div')
        row.append(el('dt', null, t(`board.${k}`)), el('dd', null, fmt(s[k], lang)))
        one.append(row)
      }
      box.append(one)
    }
    if (!(c.sums || []).length) {
      const one = el('dl', 'bd-sum')
      const row = el('div')
      row.append(el('dt', null, t('board.rows')), el('dd', null, fmt(c.used, lang)))
      one.append(row)
      box.append(one)
    }
    return box
  }

  function mapping(c) {
    const box = el('section', 'bd-map')
    const file = el('div', 'bd-file')
    file.innerHTML = svg('file', 15)
    const name = el('span', null, source(c))
    name.dir = 'ltr'
    file.append(name)
    box.append(file)
    const rows = [['x', c.x], ['y', (c.y || []).join(', ') || t('board.rows')]]
    if (c.by) rows.push(['by', t(`board.by.${c.by}`)])
    rows.push(['agg', t(`board.agg.${c.agg}`)])
    const list = el('dl', 'bd-axes')
    for (const [k, v] of rows) {
      if (!v) continue
      const row = el('div')
      const col = el('dd', 'bd-col', v)
      col.dir = 'auto'
      row.append(el('dt', null, t(`board.axis.${k}`)), col)
      list.append(row)
    }
    box.append(list)
    return box
  }

  function one(c) {
    const page = el('div', 'bd-one')
    const stage = el('div', 'bd-stage')
    const top = el('div', 'bd-top')
    const back = el('button', 'bd-back')
    back.type = 'button'
    back.innerHTML = svg('back')
    back.title = back.ariaLabel = t('board.back')
    back.addEventListener('click', () => { remember(null); paint() })
    top.append(back, el('h2', null, c.title || c.id))
    const kinds = kindsFor(c)
    if (kinds.length) {
      const seg = el('div', 'bd-kinds')
      seg.setAttribute('role', 'radiogroup')
      for (const k of kinds) {
        const b = el('button', 'bd-kind')
        b.type = 'button'
        b.innerHTML = svg(k)
        b.title = b.ariaLabel = t(`board.kind.${k}`)
        b.setAttribute('role', 'radio')
        b.setAttribute('aria-checked', String((shown[c.id] || c.kind) === k))
        b.classList.toggle('on', (shown[c.id] || c.kind) === k)
        b.addEventListener('click', () => { shown[c.id] = k; paint() })
        seg.append(b)
      }
      top.append(seg)
    }
    stage.append(top)
    if (c.error) {
      stage.append(errorPage({ title: errorLine(c) }))
      if (c.columns?.length) {
        const cols = el('p', 'bd-cols', c.columns.join(' · '))
        cols.dir = 'auto'
        stage.append(cols)
      }
    } else {
      stage.append(drawing(c, { kind: shown[c.id] || c.kind, big: true }))
      const notes = el('p', 'bd-notes')
      if (c.skipped) {
        const first = c.skipped_rows?.[0]
        notes.append(el('span', null, tn('board.skipped', c.skipped) + (first ? ` ${t('board.skipped-first', { row: first.row, column: first.column })}` : '')))
      }
      if (c.cut) notes.append(el('span', null, tn('board.cut', c.cut)))
      if (notes.childElementCount) stage.append(notes)
    }
    const rail = el('aside', 'bd-rail')
    rail.append(mapping(c))
    if (!c.error) rail.append(sums(c))
    page.append(stage, rail)
    return page
  }

  function paint() {
    if (failed) {
      wrap.replaceChildren(errorPage({ title: t(`board.error.${failed}`), onRetry: load }))
      return
    }
    const pinned = onBoard()
    if (!pinned.length) {
      wrap.replaceChildren(emptyState({ kind: 'overview', title: t(charts.length ? 'board.none-pinned' : 'board.empty'), plus: false }))
      return
    }
    const chosen = open && pinned.find((c) => c.id === open)
    wrap.replaceChildren(chosen ? one(chosen) : wall())
    if (!chosen && unpinFailed) wrap.prepend(el('p', 'bd-err bd-chat-err', t('board.pin-failed')))
    unpinFailed = false
  }

  let busy = null, again = false, unpinFailed = false
  async function load(fresh = false) {
    if (busy) { again ||= fresh; return busy }
    busy = (async () => {
      try {
        const got = await boardData(api, who, fresh)
        failed = got.error || ''
        seen = got.seen || ''
        charts = Array.isArray(got.charts) ? got.charts : []
      } catch {
        failed = 'unreadable'
      }
      paint()
    })().finally(() => {
      busy = null
      if (again) { again = false; load(true) }
    })
    return busy
  }

  // Their pin from under an answer, or their unpin here: read again, so the wall is what the file says.
  function onPinned(event) {
    if (!wrap.isConnected) { document.removeEventListener('board-changed', onPinned); return }
    if (event.detail?.minion === who) load(true)
  }
  document.addEventListener('board-changed', onPinned)

  // A file the agent wrote: the request or a file a chart reads. Redrawn once the write landed.
  const writes = new Map()
  let soon = null
  function onStep(event) {
    const e = event.detail || {}
    if (!wrap.isConnected) { document.removeEventListener('work-step', onStep); return }
    if (e.minion !== who || !e.id) return
    if (e.type === 'activity' && WRITES.has(e.tool)) { writes.set(e.id, true); return }
    if (e.type === 'tool-result' && writes.delete(e.id) && e.ok !== false) {
      clearTimeout(soon)
      soon = setTimeout(() => load(true), 250)
    }
  }
  document.addEventListener('work-step', onStep)

  wrap.reload = load
  wrap.opened = load
  load()                                             // nothing drawn before the answer: no "no charts" flash
  return wrap
}
