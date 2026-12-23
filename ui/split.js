/* Two or three conversations side by side.

   Their choices, all made before this file: equal columns with the menu thinned to icons (split-lab
), a box to write in under every conversation, the voice with whichever one the user wrote to last,
   and a ball of its own on each -- one is thinking and its ball thinks, one is
   quiet and its ball is still, the one the user listens to is the one whose ball talks.

   The page keeps one minion on screen (`current` in app.js). Here that is the conversation the voice
   is with, and nothing else about the page changes meaning. The server knows nothing of the split:
   it streams every minion's events as it always has, and each pane takes the ones with its minion's
   name on them. The voice's loudness carries no name (hub.py), so it goes to the pane whose minion
   is speaking; their own voice goes to the pane the voice is with.

   Kept in this browser (localStorage) so a reload comes back to the same panes, like the minion on
   screen is. A convenience of this window, nothing in a file.

   One minion twice: a pane is a SEAT -- the minion's own id for the
   conversation it is in, or `<minion>@<conversation>` for a second session of it, which the server
   opens (/api/seat) and keeps in memory only. Everything a pane does to the server goes by its seat
   (`pane.id`); who the minion is -- its name, colour, files -- by `pane.minion`. A face pressed for a
   minion already beside offers a new conversation or an old one. */

import { makeNotebook } from '/notebook.js'
import { mount as mountGlass } from '/glass.js'
import { moodFor } from '/facts.js'
import { t } from '/i18n.js'
import { composerIcon } from '/layout.js'
import { makeOverflow } from '/overflow.js'

const KEY = 'split-panes'
export const MOST = 3
const ENGINES = { claude: 'Claude', codex: 'Codex' }

/* `alpha@3f2a…` -> `alpha`; a minion's own id is its own minion. */
export const minionOf = (key) => String(key || '').split('@')[0]
const isSeat = (key) => String(key || '').includes('@')

/* When a conversation was last touched, as the conversations list says it (layout.js). */
function when(seconds) {
  const d = new Date((seconds || 0) * 1000)
  const pad = (n) => String(n).padStart(2, '0')
  return d.toDateString() === new Date().toDateString()
    ? `${pad(d.getHours())}:${pad(d.getMinutes())}` : `${pad(d.getDate())}.${pad(d.getMonth() + 1)}`
}

const icon = (paths) => `<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor"
  stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`
const ICONS = {
  close: icon('<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>'),
  send: icon('<path d="M10.5 3.5L5.5 8l5 4.5"/>'),
  fresh: icon('<path d="M8 3.5v9M3.5 8h9"/>'),
  beside: icon('<rect x="2.5" y="3" width="11" height="10" rx="2"/><path d="M8 3v10"/><path d="M10.2 8h1.6M11 7.2v1.6"/>'),
}

function button(cls, label, svg) {
  const b = document.createElement('button')
  b.type = 'button'
  b.className = cls
  b.setAttribute('aria-label', label)
  b.title = label
  b.innerHTML = svg
  return b
}

const remembered = () => {
  try { return JSON.parse(localStorage.getItem(KEY) || '[]') } catch { return [] }
}
const remember = (ids) => {
  try { ids.length ? localStorage.setItem(KEY, JSON.stringify(ids)) : localStorage.removeItem(KEY) } catch {}
}

/* `family()` -- the minions by id · `voiceId()` -- the pane (seat) the voice is with · `onVoice(id)` -- the user
   wrote to that one, so it has the voice now ·`onEnter()` / `onLeave(id)` -- the page around the
   panes, put away and brought back · `bookOptions` -- the notebook's handlers, the same ones the
   big notebook has (they all take the minion) · `taskEnd` -- how a turn that did not finish is
   named · `ball()` -- the look for the small balls, or null for none. */
export function makeSplit({ api, family, factsOf, voiceId, onVoice, onEnter, onLeave, bookOptions = {},
                            taskEnd = {}, ball = () => ({}), tools = null, tell = () => {} }) {
  const host = document.createElement('div')
  host.className = 'split-panes'
  host.hidden = true
  document.body.append(host)

  /* The second sessions open now, by seat: a copy of the minion as it was when the seat opened, with
     the seat's own id, engine and model (hub.open_seat). The pickers change these copies, so a model
     picked for the second session is not the first one's. */
  const seats = {}
  // Everyone a pane or a notebook line can name: the family, and the seats beside them. A new map
  // each time, so nothing here ever adds a seat to the family itself.
  const all = () => ({ ...family(), ...seats })
  const kin = (key) => all()[key] || null
  function seated(out) {
    const base = family()[out.minion]
    if (!base || !out.seat) return null
    seats[out.seat] = { ...base, id: out.seat, minion: base.id, seat: true, conversation: out.id,
                        title: out.title || '', driver: out.driver || base.driver, model: out.model ?? base.model,
                        effort: out.effort ?? '', broker_mode: out.broker_mode ?? base.broker_mode }
    return seats[out.seat]
  }
  async function openSeat(minion, conversation) {
    const out = await api('/api/seat', { method: 'POST', body: JSON.stringify({ minion, act: 'open', ...(conversation ? { id: conversation } : {}) }) })
    return out?.ok ? seated(out) : null
  }
  function shutSeat(key) {
    if (!isSeat(key)) return
    delete seats[key]
    // Its turn, if one is going, ends by itself and the seat goes then (hub.close_seat).
    api('/api/seat', { method: 'POST', body: JSON.stringify({ minion: key, act: 'close' }) }).catch(() => {})
  }

  /* ---- the way in: one mark beside the row, then a face ---- */
  const beside = button('split-beside', t('split.beside'), ICONS.beside)
  let picking = false
  function pick(on) {
    picking = Boolean(on) && panes.length < MOST
    beside.setAttribute('aria-pressed', String(picking))
    document.body.classList.toggle('split-picking', picking)
  }
  beside.setAttribute('aria-pressed', 'false')
  beside.addEventListener('click', () => pick(!picking))
  addEventListener('keydown', (event) => { if (event.key === 'Escape' && picking) pick(false) })

  /** @type {{id: string, el: HTMLElement, book: any, ball: any, field: HTMLTextAreaElement,
   * state: HTMLElement, loading: object[] | null, lastSaid: string | null}[]} */
  let panes = []
  const paneOf = (id) => panes.find((p) => p.id === id) || null

  function makePane(id) {
    const m = kin(id)
    const el = document.createElement('section')
    el.className = 'pane'
    el.dataset.id = id
    el.style.setProperty('--tint', m.color)

    const head = document.createElement('header')
    head.className = 'pane-head'
    const ballHost = document.createElement('span')
    ballHost.className = 'pane-ball'
    const name = document.createElement('b')
    name.className = 'pane-name'
    name.textContent = m.name
    name.dir = 'auto'
    // Which conversation: with one minion twice, the name alone does not say which is which.
    const title = document.createElement('span')
    title.className = 'pane-title'
    title.dir = 'auto'
    const state = document.createElement('span')
    state.className = 'pane-state'
    state.setAttribute('role', 'status')
    const shut = button('pane-shut', t('split.close', { name: m.name }), ICONS.close)
    shut.addEventListener('click', () => close(id))
    head.append(ballHost, name, title, state, shut)

    // Only the conversation: its other tabs (calendar, files) are the big notebook's.
    const book = makeNotebook({ ...bookOptions, onPanel() {}, onRefresh() {}, onClose() {} })

    const form = document.createElement('form')
    form.className = 'pane-say'
    form.autocomplete = 'off'
    const field = document.createElement('textarea')
    field.className = 'pane-field'
    field.rows = 1
    field.placeholder = t('app.composer.placeholder', { name: m.name })
    field.setAttribute('aria-label', t('app.composer.placeholder', { name: m.name }))
    const send = button('pane-send', t('split.send'), ICONS.send)
    send.type = 'submit'
    // Its own row under the box: the everyday ones in it -- send, the model, how
    // hard it thinks (a mark only), the mic -- and the rest in: the engine, the speaker, files.
    // If the pane gets narrower still, the model and the thinking go into too (overflow.js).
    const row = document.createElement('div')
    row.className = 'composer-row pane-row'
    row.append(send)
    let picks = null, mic = null, stop = () => {}
    if (tools) {
      picks = tools.pickers(id, () => kin(id))
      const spacer = document.createElement('span')
      spacer.className = 'composer-spacer'
      mic = button('composer-btn composer-mic pane-mic', t('app.listen.start'), composerIcon('mic'))
      mic.setAttribute('aria-pressed', 'false')
      mic.addEventListener('click', () => {
        // One microphone for the whole panel: while another minion holds it, this one waits.
        if (mic.getAttribute('aria-disabled') === 'true') return
        if (voiceId() !== id) onVoice(id)
        paintVoice()
        tools.listen(id)
      })
      // Its usage ring too: the plan of this minion's engine, the same card on hover.
      const usage = tools.usage ? tools.usage(id, () => kin(id)) : null
      row.append(picks.model, picks.effort, ...(usage ? [usage.el] : []), spacer, mic)
      const attach = button('composer-btn pane-attach', t('layout.composer.attach'), composerIcon('attach'))
      attach.addEventListener('click', () => tools.attach(id))
      const pinned = [picks.driver]
      const main = tools.speaker
      if (main) {
        // One switch for the panel (app.js voiceMode): this one presses it and wears what it says.
        const speaker = button('composer-btn composer-reply pane-speaker', main.getAttribute('aria-label') || '', main.innerHTML)
        const wear = () => {
          for (const name of ['aria-pressed', 'aria-label', 'title']) {
            const v = main.getAttribute(name)
            if (v != null) speaker.setAttribute(name, v)
          }
        }
        wear()
        const watch = new MutationObserver(wear)
        watch.observe(main, { attributes: true, attributeFilter: ['aria-pressed', 'aria-label', 'title'] })
        stop = () => { watch.disconnect(); usage?.stop() }
        speaker.addEventListener('click', () => main.click())
        pinned.push(speaker)
      }
      pinned.push(attach)
      if (!main) stop = () => usage?.stop()
      makeOverflow({ row, before: spacer, movable: [picks.model, usage?.el, picks.effort].filter(Boolean), pinned })
    }
    form.append(field, row)
    const fit = () => {
      field.style.height = 'auto'
      field.style.height = `${Math.min(140, Math.max(24, field.scrollHeight))}px`
    }
    field.addEventListener('input', () => { fit(); form.classList.toggle('ready', Boolean(field.value.trim())) })
    field.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); form.requestSubmit() }
    })
    form.addEventListener('submit', (event) => { event.preventDefault(); ask(id) })

    el.append(head, book.el, form)
    // Any touch on a conversation gives it the voice: its box,, a click
    // anywhere in it -- not only writing to it, which left silent in the others. Capture, so
    // the pane has the voice before the button's own click asks the server for anything. Shutting
    // it is not choosing it, and a greyed mic is another minion's.
    const take = (event) => {
      if (event.target.closest?.('.pane-shut, [aria-disabled="true"]')) return
      if (voiceId() !== id) { onVoice(id); paintVoice() }
    }
    el.addEventListener('pointerdown', take, true)
    el.addEventListener('focusin', take)
    const pane = { id, minion: minionOf(id), el, book, ball: null, ballHost, field, fit, form, state, picks, mic, stop,
                   loading: [], lastSaid: null, titleEl: title, conversation: m.conversation || null }
    entitle(pane, m.title || '')
    return pane
  }

  /* The conversation's title beside the name. A second session with nothing said yet is named as
     new, so the two panes of one minion never read the same. */
  function entitle(pane, words) {
    const text = words || (isSeat(pane.id) ? t('split.seat.fresh') : '')
    pane.titleEl.textContent = text
    pane.titleEl.title = text
    pane.titleEl.hidden = !text
    pane.title = words
    if (seats[pane.id]) seats[pane.id].title = words
  }
  /* A conversation takes its title from their first message (conversations.py), so a pane with none
     asks again once the user has written. */
  async function retitle(pane) {
    if (!pane.conversation) return
    try {
      const data = await api(`/api/conversations?minion=${encodeURIComponent(pane.id)}`)
      const found = (data.conversations || []).find((c) => c.id === pane.conversation)
      if (found?.title && paneOf(pane.id) === pane) entitle(pane, found.title)
    } catch {}
  }

  /* A ball of its own, small, beside the name. Each is a WebGL context and compiles its shader the
     first time, so it arrives a moment after the pane; without WebGL the dot in the CSS stays. */
  function giveBall(pane) {
    const look = ball()
    if (!look) return
    try {
      pane.ball = mountGlass(pane.ballHost, { color: kin(pane.id)?.color, alone: true, capped: true,
                                             quietFps: 10, ...look })
      pane.ball.setFollow(false)
      const size = pane.ballHost.clientWidth || 30
      pane.ball.flyTo({ x: size / 2, y: size / 2, d: size * 0.92 }, true)
      pane.ballHost.classList.add('lit')
    } catch (why) { console.error(why); pane.ball = null }
  }

  async function load(pane) {
    pane.book.show(pane.id, all(), ['book'])
    pane.book.message(t('app.book.loading'))
    try {
      const data = await api(`/api/notes?minion=${encodeURIComponent(pane.id)}`)
      if (paneOf(pane.id) !== pane) return
      if (!Array.isArray(data.notes)) throw new Error('Invalid notebook response')
      const seen = new Set(data.notes.filter((e) => e.id).map((e) => e.id))
      const extra = (pane.loading || []).filter((e) => !e.id || !seen.has(e.id))
      pane.loading = null
      pane.conversation = data.conversation || pane.conversation
      entitle(pane, data.title || '')
      pane.book.live?.(liveRun(pane.id))
      pane.book.fill([...data.notes, ...extra], all())
      pane.book.stalled?.(data.stalled)
    } catch {
      if (paneOf(pane.id) !== pane) return
      pane.loading = null
      pane.book.message(t('app.book.loadFailed'), () => { pane.loading = []; load(pane) })
    }
  }

  const liveRun = (id) => (factsOf(id).working && factsOf(id).run_id) || null

  /* What the pane says it is doing: the ball's mood, and a word beside the name. */
  function paint(pane) {
    const facts = factsOf(pane.id)
    pane.ball?.setMood(moodFor(facts))
    const word = facts.waiting ? t('split.state.waiting') : facts.speaking ? t('split.state.speaking')
      : facts.listening ? t('split.state.listening') : facts.working ? t('split.state.working') : ''
    pane.state.textContent = word
    pane.picks?.refresh()
    pane.el.dataset.doing = facts.waiting ? 'waiting' : facts.working ? 'working' : ''
    pane.book.live?.(liveRun(pane.id))
    if (facts.speaking && pane.lastSaid) pane.book.setReading?.(pane.lastSaid, true)
    else if (!facts.speaking) pane.book.setReading?.(null, false)
  }

  /* The mic, in every pane at once: one microphone for the panel (hub.hear refuses a second), so while
     one minion holds it the others' are greyed, and say who has it. */
  function paintMics() {
    // A second session can hold it too: its state is under its seat, not under the minion.
    const everyone = new Set([...Object.keys(family()), ...panes.map((p) => p.id)])
    const holder = [...everyone].find((m) => factsOf(m).listening) || null
    for (const pane of panes) {
      if (!pane.mic) continue
      const mine = holder === pane.id
      const words = mine ? t('app.listen.stop')
        : holder ? t('split.mic.taken', { name: kin(holder)?.name || holder }) : t('app.listen.start')
      pane.mic.setAttribute('aria-pressed', String(mine))
      pane.mic.setAttribute('aria-disabled', String(Boolean(holder) && !mine))
      pane.mic.setAttribute('aria-label', words)
      pane.mic.title = words
    }
  }

  function paintVoice() {
    const id = voiceId()
    for (const pane of panes) pane.el.classList.toggle('voice', pane.id === id)
  }

  async function ask(id) {
    const pane = paneOf(id)
    const text = pane?.field.value.trim()
    if (!text) return
    pane.field.value = ''
    pane.fit()
    pane.form.classList.remove('ready')
    // The voice goes with the last one the user wrote to.
    if (voiceId() !== id) onVoice(id)
    paintVoice()
    try {
      await api('/api/ask', { method: 'POST', body: JSON.stringify({ minion: id, text, request_id: crypto.randomUUID() }) })
    } catch (error) {
      if (paneOf(id) !== pane) return
      if (!pane.field.value) { pane.field.value = text; pane.fit(); pane.form.classList.add('ready') }
      // In the conversation, as a red line -- the way the one-minion view says it (app.js toNotebook),
      // not in the word beside the name: a sentence there pushed the head off the screen.
      const why = error?.status ? t('app.ask.failedWhy', { why: error.message }) : t('app.ask.unreachable')
      try { pane.book.add({ who: 'tool', tool: '✕', text: why, err: true }, all()) } catch {}
    }
  }

  function draw() {
    host.replaceChildren(...panes.map((p) => p.el))
    host.dataset.count = String(panes.length)
    beside.disabled = panes.length >= MOST
    remember(panes.map((p) => p.id))
    paintVoice()
  }

  /* ---- opening, closing ---- */
  function open(ids) {
    const known = all()
    const wanted = [...new Set(ids)].filter((id) => known[id] && !known[id].draft).slice(0, MOST)
    if (wanted.length < 2) return false
    const was = panes.length > 0
    for (const pane of panes.filter((p) => !wanted.includes(p.id))) { drop(pane); shutSeat(pane.id) }
    panes = wanted.map((id) => paneOf(id) || makePane(id))
    host.hidden = false
    if (!was) { document.body.classList.add('split'); onEnter() }
    draw()
    placeNotices()
    for (const pane of panes) {
      if (pane.loading && !pane.book.open) load(pane)
      if (!pane.ball && !pane.ballHost.classList.contains('lit')) giveBall(pane)
      paint(pane)
      pane.fit()
    }
    // The one the voice is with is always one of the panes.
    if (!wanted.includes(voiceId())) onVoice(wanted[0])
    paintVoice()
    paintMics()
    pick(false)
    return true
  }

  function drop(pane) {
    pane.stop()
    pane.ball?.destroy()
    pane.ball = null
    pane.el.remove()
  }

  /* A face pressed after the mark beside the row. A minion not beside yet joins as it always did; one
     that is (or the one on screen, before there are panes) is asked which conversation. */
  function add(id, anchor = null) {
    const now = voiceId()
    const twice = panes.length ? panes.some((p) => p.minion === id) : minionOf(now) === id
    if (twice) { if (panes.length >= MOST) return false; choose(id, anchor); return true }
    if (!panes.length) return open([now, id])
    if (panes.length >= MOST) return false
    return open([...panes.map((p) => p.id), id])
  }

  /* ---- a second session: a new conversation, or an old one ----
     The same list the panel's menus drop (menu-panel), under the face that was pressed. The
     conversations already on screen are not in it: one conversation is one engine session. */
  let chooser = null
  function unchoose() {
    chooser?.remove()
    chooser = null
    removeEventListener('pointerdown', outside, true)
  }
  function outside(event) { if (chooser && !chooser.contains(event.target)) { unchoose(); pick(false) } }
  async function choose(minion, anchor) {
    unchoose()
    const m = family()[minion]
    if (!m) return pick(false)
    const list = document.createElement('ul')
    list.className = 'menu-panel seat-chooser'
    list.setAttribute('role', 'menu')
    list.setAttribute('aria-label', t('split.seat.pick', { name: m.name }))
    list.style.setProperty('--tint', m.color)
    const row = (label, hint, run, mark = '') => {
      const li = document.createElement('li')
      li.className = 'menu-option'
      li.setAttribute('role', 'menuitem')
      li.tabIndex = -1
      const name = document.createElement('span')
      name.className = 'menu-name'
      name.dir = 'auto'
      if (mark) name.innerHTML = mark
      name.append(label)
      li.append(name)
      if (hint) { const h = document.createElement('span'); h.className = 'menu-hint'; h.textContent = hint; li.append(h) }
      li.addEventListener('click', run)
      li.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); run() } })
      return li
    }
    list.append(row(t('split.seat.new'), '', () => seat(minion, null), ICONS.fresh))
    list.addEventListener('keydown', (event) => {
      const rows = [...list.querySelectorAll('.menu-option')]
      const at = rows.indexOf(document.activeElement)
      if (event.key === 'Escape') { event.preventDefault(); unchoose(); pick(false); anchor?.focus?.() }
      else if (event.key === 'ArrowDown') { event.preventDefault(); rows[(at + 1) % rows.length]?.focus() }
      else if (event.key === 'ArrowUp') { event.preventDefault(); rows[(at - 1 + rows.length) % rows.length]?.focus() }
    })
    document.body.append(list)
    chooser = list
    place(list, anchor)
    list.querySelector('.menu-option')?.focus()
    addEventListener('pointerdown', outside, true)
    try {
      const data = await api(`/api/conversations?minion=${encodeURIComponent(minion)}`)
      if (chooser !== list) return
      const shown = new Set(panes.filter((p) => p.minion === minion).map((p) => p.conversation))
      for (const c of data.conversations || []) {
        if (c.active || shown.has(c.id)) continue
        list.append(row(c.title || t('layout.chats.untitled'), [ENGINES[c.driver] || c.driver, when(c.updated)].filter(Boolean).join(' · '),
                        () => seat(minion, c.id)))
      }
      place(list, anchor)
    } catch {}
  }
  function place(list, anchor) {
    const at = anchor?.getBoundingClientRect?.()
    const width = list.offsetWidth
    const x = at ? at.left + at.width / 2 - width / 2 : (innerWidth - width) / 2
    list.style.left = `${Math.max(12, Math.min(innerWidth - width - 12, x))}px`
    list.style.top = `${at ? at.bottom + 8 : 80}px`
  }
  async function seat(minion, conversation) {
    unchoose()
    pick(false)
    let made = null
    try { made = await openSeat(minion, conversation) } catch (why) {
      // Said, not swallowed: a conversation opened elsewhere meanwhile, or the panel away.
      tell(why?.serverMessage || t('split.seat.failed'))
    }
    if (!made) return
    const now = panes.length ? panes.map((p) => p.id) : [voiceId()]
    if (now.length >= MOST) { shutSeat(made.id); return }
    onVoice(made.id)
    open([...now, made.id])
  }

  function close(id) {
    const pane = paneOf(id)
    if (!pane) return
    if (panes.length <= 2) return leave(panes.find((p) => p.id !== id)?.id)
    drop(pane)
    shutSeat(id)
    panes = panes.filter((p) => p !== pane)
    // Shutting the one with the voice hands it to the one beside it.
    if (voiceId() === id) onVoice(panes[0].id)
    draw()
    pick(false)
  }

  function leave(keep = voiceId()) {
    if (!panes.length) return
    // The page's one conversation is the minion's own: a second session left on its own is shut.
    for (const pane of panes) { drop(pane); shutSeat(pane.id) }
    panes = []
    host.hidden = true
    host.replaceChildren()
    remember([])
    pick(false)
    document.body.classList.remove('split')
    placeNotices()
    onLeave(keep)
  }

  /* ---- the notices, in the empty space right of the row ----
     At the top centre they lay on the row of faces, and lower down on the middle pane's head. The
     row is centred over the panes, so the strip beside it is half the panes less half the row --
     measured and not assumed, because the row is as wide as the family. Too narrow for a capsule
     (a small window, a big family): they stay where they always were. split.css places them. */
  const STRIP_MIN = 272
  function placeNotices() {
    const row = document.querySelector('.family-row')
    const strip = panes.length && row && !matchMedia('(max-width: 900px)').matches
      ? (host.getBoundingClientRect().width - row.offsetWidth) / 2 : 0
    const fits = strip >= STRIP_MIN
    document.body.classList.toggle('notices-beside', fits)
    if (fits) document.body.style.setProperty('--notice-strip', `${Math.floor(strip)}px`)
    else document.body.style.removeProperty('--notice-strip')
  }
  // The panes' width moves with the window and the menu; the row's with the family.
  const measure = new ResizeObserver(() => placeNotices())
  measure.observe(host)
  const familyRow = document.querySelector('.family-row')
  if (familyRow) measure.observe(familyRow)

  /* ---- the event stream, for the panes ---- */
  function event(e) {
    if (!panes.length) return
    if (e.type === 'level') {
      for (const pane of panes) if (factsOf(pane.id).speaking) pane.ball?.setLevel(e.value)
      return
    }
    if (e.type === 'mic') { paneOf(voiceId())?.ball?.setMic(e.value); return }
    if (e.type === 'state') paintMics()
    const pane = paneOf(e.minion || (e.type === 'task' ? e.task?.minion : null))
    if (!pane) return
    const book = pane.book
    const put = (entry) => { if (pane.loading) pane.loading.push(entry); else book.add(entry, all()) }
    if (e.type === 'state') paint(pane)
    else if (e.type === 'said') {
      if ((e.who || 'you') !== 'you' && e.id) {
        pane.lastSaid = e.id
        if (factsOf(pane.id).speaking) book.setReading?.(e.id, true)
      }
      if ((e.who || 'you') === 'you' && !pane.title) retitle(pane)
      put({ id: e.id, who: e.who || 'you', text: e.text, questions: e.questions, answers: e.answers,
            answer_to: e.answer_to, at: e.at, queued: e.queued, guidance_id: e.guidance_id, run_id: e.run_id })
    } else if (e.type === 'task' && e.task) {
      if (e.task.state !== 'running') { book.unwrite(); book.live?.(null, e.task.id) }
      const word = taskEnd[e.task.state]
      if (word) put({ who: 'tool', plain: true, tool: word, text: String(e.task.detail || '').slice(0, 240) })
    } else if (e.type === 'activity' && e.tool) {
      const entry = { id: e.id, who: 'tool', tool: e.tool, text: e.detail || '' }
      if (e.view) entry.view = e.view
      put(entry)
    } else if (e.type === 'unsaid') {
      book.unsaid(e.id)
      if (e.text) { pane.field.value = [pane.field.value, e.text].filter(Boolean).join('\n'); pane.fit(); pane.form.classList.add('ready') }
    } else if (e.type === 'sent') book.sent(e.id)
    else if (e.type === 'writing' && !pane.loading) book.writing(e.minion, e.text, all())
    else if (e.type === 'answered') book.answered(e.id, e.answers || [], all())
    else if (e.type === 'stalled') {
      book.stalled(e)
      if (e.returned && !pane.field.value.trim()) { pane.field.value = e.returned; pane.fit(); pane.form.classList.add('ready') }
    }
    else if (e.type === 'reading') book.setReading?.(e.id || null, Boolean(e.on))
  }

  /* The family changed (a minion made, or taken away): a pane whose minion is gone shuts. `present`
     is the ids the server lists now -- the page's own map keeps the ones it has seen. */
  function prune(present) {
    for (const pane of [...panes]) if (!present.has(pane.minion)) close(pane.id)
  }

  /* The second sessions on screen, opened again on the server: it keeps them in memory only, so
     after a restart of the panel (or on the way back to a reload) they are asked for once more.
     Opening one that is open is harmless (hub.open_seat). The ones that cannot be had -- a
     conversation deleted meanwhile -- are left out. */
  async function reseat(keys) {
    const out = []
    for (const key of keys) {
      if (!isSeat(key)) { out.push(key); continue }
      const [minion, conversation] = [minionOf(key), key.slice(key.indexOf('@') + 1)]
      if (!family()[minion]) continue
      try { if (await openSeat(minion, conversation)) out.push(key) } catch {}
    }
    return out
  }

  return {
    get on() { return panes.length > 0 },
    get picking() { return picking },
    get ids() { return panes.map((p) => p.id) },
    has: (id) => Boolean(paneOf(id)),
    /* A second session as the page's pickers and meters see it, or null. */
    kin: (key) => seats[key] || null,
    beside,
    add, close, leave, event, prune, paintVoice,
    pick,
    /* Every pane's state again -- after the stream came back, or the family was redrawn. */
    repaint() { for (const pane of panes) paint(pane); paintMics() },
    /* Back to the panes the user had before the reload, if they are still there to have. */
    async restore() {
      const ids = await reseat(remembered())
      return ids.length >= 2 ? open(ids) : false
    },
    /* The stream came back: the panel may have restarted and forgotten the second sessions. */
    async reopen() { if (panes.some((p) => isSeat(p.id))) await reseat(panes.map((p) => p.id)) },
    /* A face in the row pressed while the panes are up: the row is still the switch. Already a
       pane -- it takes the voice (the one of its sessions that has it, or its first); room for one
       more -- it joins; three already -- it takes the place of the one the voice was with. */
    bring(id) {
      if (!family()[id] || family()[id].draft) return false
      const mine = panes.filter((p) => p.minion === id)
      if (mine.length) {
        const to = mine.find((p) => p.id === voiceId()) || mine[0]
        if (voiceId() !== to.id) onVoice(to.id)
        paintVoice()
        return true
      }
      const ids = panes.map((p) => p.id)
      if (ids.length < MOST) ids.push(id)
      else ids[Math.max(0, ids.indexOf(voiceId()))] = id
      onVoice(id)
      return open(ids)
    },
  }
}
