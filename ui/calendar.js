import { t } from './i18n.js'
import { emptyState } from './emptystate.js'

/* The calendar tab.

   The language tutor's first job is to build a study plan, and a plan that only exists in
   a spoken line does not exist. This is where it becomes something the user can
   look at: a month, the days that have something on them, and what that
   something is.

   It shows; it does not keep. Every entry here is a line the language tutor wrote in its
   own folder in the vault, found by calendar_source.py and handed over. The
   panel owns no dates of its own, which is why there is nothing to lose when
   it is closed and nothing to reconcile when the user edits the file by hand.

   Week starts Monday, which in a right-to-left grid means the
   first column is the rightmost one -- the browser does that for us as long
   as the cells are appended in order and the container is `dir="rtl"`. */

const MONTHS = [
  t('calendar.month.1'), t('calendar.month.2'), t('calendar.month.3'), t('calendar.month.4'),
  t('calendar.month.5'), t('calendar.month.6'), t('calendar.month.7'), t('calendar.month.8'),
  t('calendar.month.9'), t('calendar.month.10'), t('calendar.month.11'), t('calendar.month.12'),
]
// Two letters rather than one: in Arabic, one letter each (ث for Tuesday, ح for Sunday)
// is a puzzle in a header you read at a glance. The full name is the title.
const DAYS = [
  [t('calendar.day.mon.short'), t('calendar.day.mon.long')],
  [t('calendar.day.tue.short'), t('calendar.day.tue.long')],
  [t('calendar.day.wed.short'), t('calendar.day.wed.long')],
  [t('calendar.day.thu.short'), t('calendar.day.thu.long')],
  [t('calendar.day.fri.short'), t('calendar.day.fri.long')],
  [t('calendar.day.sat.short'), t('calendar.day.sat.long')],
  [t('calendar.day.sun.short'), t('calendar.day.sun.long')],
]

/* Local, not UTC. `new Date('')` is midnight UTC, which in any
   timezone east of London is already the 24th and in any timezone west of it
   is still the 23rd -- the day would be drawn in the wrong box for half the
   world and, worse, only sometimes. Everything here is built from year,
   month and day as numbers and never parsed out of a string. */
const key = (year, month, day) =>
  `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`

// Monday = 0. getDay() is Sunday = 0, and the whole grid hangs off this.
const mondayFirst = (jsDay) => (jsDay + 6) % 7

const WARN = `<svg viewBox="0 0 20 20" width="12" height="12" fill="none"
  stroke="currentColor" stroke-width="1.6" stroke-linecap="round"
  stroke-linejoin="round" aria-hidden="true"><path d="M10 3.6 2.9 16h14.2z"/>
  <path d="M10 8.4v3.2M10 13.9v.1"/></svg>`

/* One colour per phase, all of them out of the minion's own.

   Each phase has a distinct colour. Inventing a palette would put
   a second colour system inside one panel, so the hues are rotated off
   --tint: same saturation, same lightness, a step around the wheel each time.
   They read as a family because they are one. */
function tintHsl() {
  const raw = getComputedStyle(document.documentElement).getPropertyValue('--tint').trim()
  let r = 226, g = 160, b = 63
  const hex = raw.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i)
  if (hex) {
    const digits = hex[1].length === 3 ? [...hex[1]].map((c) => c + c).join('') : hex[1]
    r = parseInt(digits.slice(0, 2), 16)
    g = parseInt(digits.slice(2, 4), 16)
    b = parseInt(digits.slice(4, 6), 16)
  } else {
    const rgb = raw.match(/(\d+)[,\s]+(\d+)[,\s]+(\d+)/)
    if (rgb) [, r, g, b] = rgb.map(Number)
  }
  const [rr, gg, bb] = [r / 255, g / 255, b / 255]
  const max = Math.max(rr, gg, bb), min = Math.min(rr, gg, bb)
  const l = (max + min) / 2
  const d = max - min
  const sat = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1))
  let h = 0
  if (d !== 0) {
    if (max === rr) h = ((gg - bb) / d) % 6
    else if (max === gg) h = (bb - rr) / d + 2
    else h = (rr - gg) / d + 4
  }
  return { h: (h * 60 + 360) % 360, s: Math.max(0.45, sat), l }
}

// Far enough apart that three or four phases never read as the same colour,
// and not a multiple of 360 by any small number, so the fifth does not land
// back on the first.
const STEP = 47

function phaseColour(index, base, alpha = 1) {
  const h = (base.h + index * STEP) % 360
  const s = Math.round(base.s * 100)
  const l = Math.round(Math.min(0.72, Math.max(0.52, base.l + 0.08)) * 100)
  return `hsl(${h} ${s}% ${l}%${alpha < 1 ? ` / ${alpha}` : ''})`
}

const between = (day, from, to) => day >= from && day <= to

/* In the all-minions calendar, a phase is painted in its own minion's colour rather than a hue off the one on screen. */
function spanColour(span, index, base, alpha = 1) {
  if (!span.color) return phaseColour(index, base, alpha)
  return alpha < 1 ? `color-mix(in oklab, ${span.color} ${Math.round(alpha * 100)}%, transparent)` : span.color
}

export function makeCalendar({ onAsk, onRefresh, onEntry, onScope } = {}) {
  // Whose calendar this is. The empty state used to name one minion to
  // every minion in the family, which is the panel calling one minion by another's
  // name -- and a button that names the wrong person is worse than one
  // that names nobody.
  let whose = ''
  const root = document.createElement('div')
  root.className = 'book-page cal'
  root.hidden = true

  const head = document.createElement('div')
  head.className = 'cal-head'
  const back = document.createElement('button')
  const label = document.createElement('b')
  const next = document.createElement('button')
  for (const [button, aria, glyph] of [[back, t('calendar.nav.prev-month'), '‹'], [next, t('calendar.nav.next-month'), '›']]) {
    button.type = 'button'
    button.className = 'cal-step'
    button.setAttribute('aria-label', aria)
    button.textContent = glyph
  }
  label.className = 'cal-month'
  label.setAttribute('aria-live', 'polite')

  /* The plan changes while the user is looking at it -- the minion edits the file
     mid-conversation. The panel re-reads on its own when a turn ends; this is
     for every other time, and for saying out loud that what is on screen came
     off disk rather than out of memory. */
  const again = document.createElement('button')
  again.type = 'button'
  again.className = 'cal-step cal-again'
  again.setAttribute('aria-label', t('calendar.refresh'))
  again.title = t('calendar.refresh')
  again.innerHTML = `<svg viewBox="0 0 20 20" width="14" height="14" fill="none"
    stroke="currentColor" stroke-width="1.5" stroke-linecap="round"
    stroke-linejoin="round" aria-hidden="true">
    <path d="M16.2 9.2a6.3 6.3 0 1 0-.7 4.4"/><path d="M16.6 4.8v4.6h-4.5"/></svg>`
  again.addEventListener('click', () => onRefresh?.())

  /* Whose dates: this minion's alone, or every minion's in one calendar. Their choice,
     remembered by the page. */
  const scopeBox = document.createElement('div')
  scopeBox.className = 'cal-scope'
  scopeBox.setAttribute('role', 'group')
  scopeBox.setAttribute('aria-label', t('calendar.scope.aria-label'))
  const scopes = {}
  for (const [value, text] of [['mine', t('calendar.scope.mine')], ['all', t('calendar.scope.all')]]) {
    const b = document.createElement('button')
    b.type = 'button'
    b.className = 'cal-scope-btn'
    b.textContent = text
    b.addEventListener('click', () => { if (scope !== value) { scope = value; paintScope(); onScope?.(value) } })
    scopes[value] = b
    scopeBox.append(b)
  }
  let scope = 'mine'
  function paintScope() {
    for (const [value, b] of Object.entries(scopes)) b.setAttribute('aria-pressed', String(value === scope))
    root.classList.toggle('cal-all', scope === 'all')
  }
  paintScope()
  head.append(back, label, next, scopeBox, again)

  const week = document.createElement('div')
  week.className = 'cal-week'
  week.setAttribute('aria-hidden', 'true')
  for (const [short, full] of DAYS) {
    const cell = document.createElement('span')
    cell.textContent = short
    cell.title = full
    week.append(cell)
  }

  const grid = document.createElement('div')
  grid.className = 'cal-grid'
  grid.setAttribute('role', 'grid')

  const list = document.createElement('div')
  list.className = 'cal-list'

  // What the colours on the grid mean. Without it a coloured band is
  // decoration; with it, it is the plan.
  const legend = document.createElement('div')
  legend.className = 'cal-legend'

  const note = document.createElement('p')
  note.className = 'cal-note'
  const nothing = document.createElement('div')

  root.append(head, week, grid, legend, list, nothing, note)

  let events = {}          // iso date -> entries
  let today = null         // iso, from the server: its clock is the vault's
  let cursor = new Date()  // the month on screen
  let picked = null        // iso, or null for "no day chosen yet"
  let read = []            // which files were scanned
  let spans = []           // the phases: a stretch of days each
  let base = null          // the minion's tint, as hue/sat/light

  function monthEntries() {
    const year = cursor.getFullYear(), month = cursor.getMonth()
    const prefix = `${year}-${String(month + 1).padStart(2, '0')}`
    return Object.keys(events).filter((iso) => iso.startsWith(prefix))
  }

  function drawList() {
    list.replaceChildren()
    const entries = picked ? (events[picked] || []) : []
    if (!picked) {
      // Nothing chosen is not the same as nothing there, and saying "no
      // appointments" when the user simply has not tapped a day would be a lie.
      const hint = document.createElement('p')
      hint.className = 'cal-hint'
      hint.textContent = monthEntries().length
        ? t('calendar.hint.pick-day')
        : ''
      list.append(hint)
      return
    }
    const [year, month, day] = picked.split('-').map(Number)
    const when = document.createElement('b')
    when.className = 'cal-when'
    when.textContent = `${day} ${MONTHS[month - 1]} ${year}`
    list.append(when)

    // Which phase the day belongs to, said in words as well as in colour.
    for (const [index, span] of spans.entries()) {
      if (!between(picked, span.from, span.to)) continue
      const badge = document.createElement('span')
      badge.className = 'cal-badge'
      badge.textContent = span.minionName && scope === 'all' ? `${span.minionName} · ${span.title}` : span.title
      badge.style.borderColor = spanColour(span, index, base, 0.55)
      badge.style.color = spanColour(span, index, base)
      list.append(badge)
    }
    if (!entries.length) {
      const empty = document.createElement('p')
      empty.className = 'cal-hint'
      empty.textContent = t('calendar.hint.day-empty')
      list.append(empty)
      return
    }
    for (const entry of entries) {
      // A button, because it does something. The row was a div that happened
      // to be clickable, which is a thing only a mouse can find.
      const row = document.createElement('button')
      row.type = 'button'
      row.className = `cal-entry cal-entry-${entry.kind === 'deadline' ? 'deadline' : 'plan'}`
      row.addEventListener('click', () => onEntry?.(picked, entry, row))
      // A deadline is marked by a shape as well as by its colour: colour alone
      // is nothing to anyone who cannot separate these two hues.
      if (entry.kind === 'deadline') {
        const mark = document.createElement('span')
        mark.className = 'cal-mark'
        mark.innerHTML = WARN
        mark.title = t('calendar.deadline')
        row.append(mark)
      }
      const text = document.createElement('span')
      text.className = 'cal-text'
      text.textContent = entry.title
      const from = document.createElement('span')
      from.className = 'cal-from'
      from.textContent = entry.file.replace(/\.md$/i, '')
      from.title = from.textContent
      if (scope === 'all' && entry.minionName) {
        const who = document.createElement('span')
        who.className = 'cal-who'
        who.style.setProperty('--who', entry.minionColor || 'var(--tint)')
        who.textContent = entry.minionName
        row.append(who)
      }
      row.append(text, from)
      list.append(row)
    }
  }

  function draw() {
    const year = cursor.getFullYear(), month = cursor.getMonth()
    label.textContent = `${MONTHS[month]} ${year}`

    const first = mondayFirst(new Date(year, month, 1).getDay())
    const length = new Date(year, month + 1, 0).getDate()
    grid.replaceChildren()

    // A fixed six rows. Five would be enough for most months and the panel
    // would then change height as the user steps through the year, which moves the
    // list underneath it out from under their eyes.
    for (let cell = 0; cell < 42; cell++) {
      const day = cell - first + 1
      const box = document.createElement('button')
      box.type = 'button'
      box.className = 'cal-day'
      box.setAttribute('role', 'gridcell')
      if (day < 1 || day > length) {
        box.className += ' cal-out'
        box.disabled = true
        box.tabIndex = -1
        grid.append(box)
        continue
      }
      const iso = key(year, month, day)
      const entries = events[iso] || []

      // Which phases this day falls in. A day can be in two -- the last day of
      // one and the first of the next -- so both are drawn rather than one
      // silently winning.
      const covering = spans
        .map((span, index) => ({ span, index }))
        .filter(({ span }) => between(iso, span.from, span.to))
      if (covering.length === 1) {
        box.style.background = spanColour(covering[0].span, covering[0].index, base, 0.2)
      } else if (covering.length > 1) {
        const stops = covering
          .map(({ span, index }, n) => `${spanColour(span, index, base, 0.22)} ${n * 100 / covering.length}%`
                               + ` ${(n + 1) * 100 / covering.length}%`)
        box.style.background = `linear-gradient(160deg, ${stops.join(', ')})`
      }
      if (covering.length) {
        box.classList.add('cal-in')
        // Only the ends are marked, so the eye can find where a phase starts
        // and stops without counting cells.
        if (covering.some(({ span }) => span.from === iso)) box.classList.add('cal-opens')
        if (covering.some(({ span }) => span.to === iso)) box.classList.add('cal-closes')
      }

      const number = document.createElement('span')
      number.className = 'cal-num'
      number.textContent = String(day)
      box.append(number)
      if (entries.length) {
        // A day with something on it is now readable at a glance rather than
        // by hunting for a five-pixel dot: the number goes bright and bold and
        // the mark under it is a bar the width of the cell.
        box.classList.add('cal-has')
        const dot = document.createElement('span')
        dot.className = 'cal-dot'
        if (entries.some((e) => e.kind === 'deadline')) dot.className += ' cal-dot-deadline'
        box.append(dot)
      }
      if (iso === today) box.classList.add('cal-today')
      if (iso === picked) box.classList.add('cal-picked')
      const phases = covering.map(({ span }) => span.title).join(' · ')
      box.setAttribute('aria-label',
        `${day} ${MONTHS[month]}${entries.length ? ` — ${entries.length}` : ''}`
        + (phases ? ` — ${phases}` : ''))
      if (phases) box.title = phases
      box.setAttribute('aria-selected', iso === picked ? 'true' : 'false')
      // Tapping a day chooses it and fills the list below. Opening one entry
      // out is the list's job, not the grid's: the grid is for finding the
      // day, and a cell 45px wide is the wrong thing to hang a dialog on.
      box.addEventListener('click', () => { picked = iso; draw() })
      grid.append(box)
    }

    // The phases that touch the month on screen, in the order they start.
    legend.replaceChildren()
    const prefix = `${year}-${String(month + 1).padStart(2, '0')}`
    const here = spans
      .map((span, index) => ({ span, index }))
      .filter(({ span }) => span.from.slice(0, 7) <= prefix && span.to.slice(0, 7) >= prefix)
    for (const { span, index } of here) {
      const item = document.createElement('span')
      item.className = 'cal-phase'
      const swatch = document.createElement('i')
      swatch.style.background = spanColour(span, index, base)
      const said = document.createElement('span')
      said.textContent = span.minionName && scope === 'all' ? `${span.minionName} · ${span.title}` : span.title
      item.append(swatch, said)
      item.title = `${span.from} → ${span.to}`
      legend.append(item)
    }

    drawList()

    // The empty state names the way out of it, and the button writes the
    // sentence into the box rather than sending it -- asking on their behalf is
    // not mine to do. Since the tour it is the drawing under the
    // month, with that button, in place of a grey line.
    note.replaceChildren()
    nothing.replaceChildren()
    if (!monthEntries().length) {
      const mine = onAsk && scope === 'mine'
      nothing.append(emptyState({ kind: 'calendar', title: scope === 'all' ? t('calendar.empty.all') : t('calendar.empty.mine'),
        go: mine ? (whose ? t('calendar.ask.delegate', { whose }) : t('calendar.ask.generic')) : '', plus: false,
        onGo: () => onAsk(t('calendar.ask.prompt-text')) }))
    }
    // What was read, said out loud: this line is how the user sees whether the calendar
    // found the right files.
    // There is no count of skipped dates: a number like 225 alarms without telling the user
    // anything they can act on. Whether the rule is right is a decision in calendar.json,
    // not a figure under the calendar.
  }

  back.addEventListener('click', () => {
    cursor = new Date(cursor.getFullYear(), cursor.getMonth() - 1, 1)
    draw()
  })
  next.addEventListener('click', () => {
    cursor = new Date(cursor.getFullYear(), cursor.getMonth() + 1, 1)
    draw()
  })

  return {
    el: root,

    /* Everything the server found, replacing whatever was there. Landing on
       the month that has today in it, unless the user has already stepped somewhere
       else and is still looking at it. */
    get scope() { return scope },
    setScope(value) { scope = value === 'all' ? 'all' : 'mine'; paintScope() },

    fill(data, name) {
      whose = name || whose
      const grouped = {}
      for (const entry of data?.events || []) {
        (grouped[entry.date] ||= []).push(entry)
      }
      events = grouped
      spans = data?.spans || []
      // Read here rather than at module load: the tint is the minion's, and
      // the minion changes while this panel stays alive.
      base = tintHsl()
      read = data?.files || []
      const stamp = data?.today
      if (stamp && stamp !== today) {
        today = stamp
        const [year, month] = stamp.split('-').map(Number)
        if (!picked) cursor = new Date(year, month - 1, 1)
      }
      draw()
    },
  }
}
