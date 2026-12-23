/* The notices: what is working, what finished, what is asked of them and what is due, at the top centre.

   1. A user who leaves a minion mid-work for another has no other way to know it is still at it, or
      when it is done -- so the top centre says it.
   2. Several at once are all up there.
   3. Shaped like a phone's notification stack: one card in front, the others showing behind it; they
      take turns, the front one pulling back behind the rest; the pointer on the stack stops the turns;
      a press opens the full list. And more goes into it: a minion asking for permission, a date in theirs
      calendar today or tomorrow, what a minion said or wrote while the user was elsewhere.

   THE STACK. Cards share one grid cell and each has a place (--pos 0, 1, 2; the rest hidden). Only the
   front card's contents are drawn; the ones behind show their edge. A turn moves the front card to the
   back: its z-index drops at once and its transform eases to the back place, so it reads as pulling
   back while the next one comes forward. Transitions, not keyframes: a turn during an entrance is
   retargeted, not restarted. Cards are kept element by element and updated in place.

   WHAT STAYS UP. Running work stays while it runs. A permission request stays in front, and the stack
   does not turn away from it, until it is answered. A finish, a reminder or a message stays until it
   has been in front for FRONT_MS (so it cannot turn past unseen), then leaves; it is still in the list.

   About the minion on screen. It already shows its own work and its own permission bar, so nothing
   about it is repeated here -- except a calendar reminder, which is about their day, not the screen.

   What feeds it: the event stream (turn state, tool activity, said, permission, tasks, long
   jobs) and reminders the page reads from the calendars (app.js). In memory, per page.

   The list opens and shuts the way every window does (ui/windows.js). */

import { showWindow, hideWindow } from './windows.js'
import { t } from './i18n.js'

const ENGINE_KEY = { claude: 'notices.engine-claude', codex: 'notices.engine-codex' }
function engineName(engine) { return ENGINE_KEY[engine] ? t(ENGINE_KEY[engine]) : engine }

/* When a waiting version installs on its own: in hours, or "when it's quiet" once due. */
function dueText(due) {
  const hours = Math.ceil((Number(due) * 1000 - Date.now()) / 3600000)
  return hours > 0 ? t('notices.update-auto-in', { hours }) : t('notices.update-auto-quiet')
}
// Two arrows round a circle: "on its own, from now on". Same family as the settings icons.
const ALWAYS = 'M15.4 8.2A5.6 5.6 0 0 0 5 7M4.6 11.8A5.6 5.6 0 0 0 15 13M5 3.8V7h3.2M15 16.2V13h-3.2'
// A pen on a line: "go on and edit it now", the second answer of.
const EDIT_NOW = 'M4 16h3.2L15.6 7.6a1.8 1.8 0 0 0-2.6-2.6L4.6 13.4 4 16ZM11.8 6.2l2.6 2.6'
const ICONS = { always: ALWAYS, edit: EDIT_NOW }
function alwaysIcon(which = 'always') {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', '0 0 20 20')
  svg.setAttribute('width', '15')
  svg.setAttribute('height', '15')
  svg.setAttribute('aria-hidden', 'true')
  svg.setAttribute('data-icon', ICONS[which] ? which : 'always')
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path')
  path.setAttribute('d', ICONS[which] || ALWAYS)
  for (const [k, v] of [['fill', 'none'], ['stroke', 'currentColor'], ['stroke-width', '1.5'], ['stroke-linecap', 'round'], ['stroke-linejoin', 'round']]) path.setAttribute(k, v)
  svg.append(path)
  return svg
}

const KEEP = 20                 // finished rows kept in the list
const FRONT_MS = 5000           // how long a finished card is in front before it may leave
const TURN_MS = 4000            // how long each card is in front before the next one comes
const LEAVE_MS = 220
const BEHIND = 2                // cards drawn behind the front one

function ago(at) {
  const s = Math.max(0, Math.round((Date.now() - at) / 1000))
  if (s < 10) return t('notices.now')
  if (s < 60) return t('notices.seconds-ago', { s })
  const m = Math.round(s / 60)
  return m < 60 ? t('notices.minutes-ago', { m }) : t('notices.hours-ago', { h: Math.round(m / 60) })
}

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text != null) node.textContent = text
  return node
}

// The word a permission ask names, per tool: one sentence per key, never glued from separate pieces.
const WANTS_KEY = { Read: 'notices.wants-read', Edit: 'notices.wants-edit', Write: 'notices.wants-write',
                    Bash: 'notices.wants-bash', Grep: 'notices.wants-search', Glob: 'notices.wants-search',
                    WebSearch: 'notices.wants-websearch', WebFetch: 'notices.wants-webfetch' }
// The word an activity names, per tool: a verb plus the raw detail (a filename, a command) -- the
// detail itself is data from the tool call, not translated text.
const DOING_KEY = { Read: 'notices.doing-read', Edit: 'notices.doing-edit', Write: 'notices.doing-write',
                    Bash: 'notices.doing-bash', Grep: 'notices.doing-search', Glob: 'notices.doing-search',
                    WebSearch: 'notices.doing-websearch', WebFetch: 'notices.doing-webfetch' }

export function makeNotices({ nameOf = (id) => id, colorOf = () => '', currentOf = () => null, onGo,
                              onAction = null, now = () => Date.now() } = {}) {
  const root = el('div', 'notices')
  root.hidden = true

  const stack = el('div', 'notices-stack')
  stack.setAttribute('role', 'button')
  stack.setAttribute('tabindex', '0')
  stack.setAttribute('aria-label', t('notices.open-aria'))

  const pill = el('button', 'notices-pill')
  pill.type = 'button'
  pill.setAttribute('aria-haspopup', 'true')
  pill.setAttribute('aria-expanded', 'false')
  const count = el('span', 'notices-count')
  const dot = el('span', 'notices-dot')
  pill.append(dot, el('span', 'notices-said', t('notices.title')), count)

  const panel = el('div', 'notices-panel win')
  panel.hidden = true
  panel.setAttribute('role', 'region')
  panel.setAttribute('aria-label', t('notices.title'))
  const head = el('div', 'notices-head')
  const clear = el('button', 'notices-clear', t('notices.clear-all'))
  clear.type = 'button'
  head.append(el('b', '', t('notices.title')), clear)
  const list = el('div', 'notices-list')
  panel.append(head, list)
  root.append(stack, pill, panel)

  const items = new Map()        // key -> notice
  const cards = new Map()        // key -> card element
  let order = []                 // keys on the stack, front first
  let open = false
  let hovering = false
  let turnedAt = now()
  let lastBeat = now()

  function setOpen(next) {
    open = next
    if (next) showWindow(panel)
    else hideWindow(panel)
    pill.setAttribute('aria-expanded', String(next))
    stack.setAttribute('aria-expanded', String(next))
    root.classList.toggle('open', next)
    paint()
  }
  pill.addEventListener('click', () => setOpen(!open))
  stack.addEventListener('click', (event) => {
    if (event?.target?.closest?.('button')) return
    setOpen(!open)
  })
  stack.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault?.(); setOpen(!open) }
  })
  clear.addEventListener('click', () => {
    for (const [key, n] of items) if (!n.running && !n.asking) items.delete(key)
    paint()
  })
  document.addEventListener('pointerdown', (event) => {
    if (open && !root.contains(event.target)) setOpen(false)
  })
  addEventListener('keydown', (event) => { if (event.key === 'Escape' && open) setOpen(false) })
  stack.addEventListener('pointerenter', () => { hovering = true; root.classList.add('held') })
  // With the pointer on the stack the wheel walks it: up brings the next one to the
  // front, down the one before. One step per notch, and not faster than the eye follows a turn.
  let wheeledAt = 0
  stack.addEventListener('wheel', (event) => {
    if (order.length < 2) return
    event.preventDefault?.()
    if (now() - wheeledAt < 160) return
    wheeledAt = now()
    order = event.deltaY < 0 ? [...order.slice(1), order[0]] : [order[order.length - 1], ...order.slice(0, -1)]
    turnedAt = now()
    paint()
  }, { passive: false })
  stack.addEventListener('pointerleave', () => { hovering = false; root.classList.remove('held'); turnedAt = now(); paint() })

  /* The press on a notice's own button: handed to the page, which says how it went by a later event. */
  function runAction(key) {
    const n = items.get(key)
    if (!n?.action || n.action.busy || !onAction) return
    n.action = { ...n.action, busy: true, label: n.action.busyLabel || n.action.label }
    paint()
    onAction(n.action.payload, (failed) => {
      const held = items.get(key)
      if (held?.action && failed) { held.action = { ...held.action, busy: false, label: held.action.idleLabel }; held.detail = failed; paint() }
    })
  }

  /* The notice's second, quieter choice, an icon (the update's). */
  function runAlso(key) {
    const n = items.get(key)
    if (!n?.also || n.also.busy || !onAction) return
    n.also = { ...n.also, busy: true }
    paint()
    onAction(n.also.payload, (failed) => {
      const held = items.get(key)
      if (held?.also && failed) { held.also = { ...held.also, busy: false }; held.detail = failed; paint() }
    })
  }

  function upsert(key, change) {
    const held = items.get(key) || { key, since: now() }
    const next = { ...held, ...change, at: now() }
    items.set(key, next)
    return next
  }

  // Up as a card until seen in front. `watching`: about the minion on screen, so already seen.
  function land(key, change, { always = false } = {}) {
    const held = items.get(key)
    const watching = !always && (change.minion ?? held?.minion) && (change.minion ?? held?.minion) === currentOf()
    upsert(key, { ...change, running: false, asking: false, live: !watching, unread: !watching, shown: 0 })
    const done = [...items.values()].filter((n) => !n.running && !n.asking).sort((a, b) => b.at - a.at)
    for (const n of done.slice(KEEP)) items.delete(n.key)
  }

  function finish(key, change) {
    const held = items.get(key)
    if (!held || !held.running) return
    land(key, change)
  }

  function dismiss(key) {
    const n = items.get(key)
    if (n && !n.running && !n.asking) { n.live = false; n.unread = false }
    paint()
  }

  function onScreen(n) {
    return !n.always && n.minion && n.minion === currentOf()
  }

  function paint() {
    const shown = [...items.values()].filter((n) => !onScreen(n))
    const live = shown.filter((n) => n.running || n.asking || n.live)
    const keys = new Set(live.map((n) => n.key))

    // Keep the stack's order; new ones come in at the front. A request for permission is always first.
    order = order.filter((k) => keys.has(k))
    const fresh = live.filter((n) => !order.includes(n.key)).sort((a, b) => a.since - b.since).map((n) => n.key)
    order = [...fresh.reverse(), ...order]
    if (fresh.length) turnedAt = now()          // a card that just came in gets its full turn in front
    // While the user holds the stack the user decides what is in front; the request comes back first when the user lets go.
    if (!hovering) {
      const asks = order.filter((k) => items.get(k)?.asking)
      order = [...asks, ...order.filter((k) => !items.get(k)?.asking)]
    }

    for (const [key, card] of cards) {
      if (keys.has(key)) continue
      cards.delete(key)
      card.classList.add('leaving')
      const gone = setTimeout(() => card.remove?.(), LEAVE_MS)
      gone?.unref?.()
    }
    order.forEach((key, pos) => {
      const n = items.get(key)
      let card = cards.get(key)
      if (!card) {
        card = makeCard(key)
        cards.set(key, card)
        stack.append(card)
      }
      fill(card, n, pos)
    })
    stack.dataset && (stack.dataset.count = String(order.length))
    root.classList.toggle('many', order.length > 1)
    stack.hidden = !order.length

    const history = shown.filter((n) => !n.running && !n.asking)
    const unread = history.filter((n) => n.unread).length
    pill.hidden = order.length > 0 || !history.length
    // The dot belongs to the minion the newest notice is about, not to the one on screen.
    const newest = [...history].sort((a, b) => b.at - a.at).find((n) => n.unread) || [...history].sort((a, b) => b.at - a.at)[0]
    dot.style?.setProperty?.('--notice-tint', (newest && colorOf(newest.minion)) || 'var(--tint)')
    count.textContent = unread ? String(unread) : ''
    count.hidden = !unread
    root.hidden = !order.length && !history.length

    if (open) {
      for (const n of history) n.unread = false
      const rows = [...shown.filter((n) => n.asking), ...shown.filter((n) => n.running),
                    ...history.sort((a, b) => b.at - a.at)]
      list.replaceChildren(...rows.map(row))
    }
    if (root.hidden && open) { open = false; hideWindow(panel); root.classList.toggle('open', false) }
  }

  function makeCard(key) {
    const card = el('div', 'notice-card')
    const face = el('span', 'notice-face')
    const text = el('div', 'notice-text')
    const top = el('div', 'notice-top')
    const title = el('b', 'notice-title')
    const when = el('span', 'notice-when')
    top.append(title, when)
    const detail = el('span', 'notice-detail')
    text.append(top, detail)
    // No "Go to it" on the card: it is in the list, which a press on the stack opens.
    const actions = el('div', 'notice-actions')
    // A notice that asks for a decision the page can carry out: a newer engine.
    const act = el('button', 'notice-act')
    act.type = 'button'
    act.addEventListener('click', (e) => { e.stopPropagation(); runAction(key) })
    const also = el('button', 'notice-also')
    also.type = 'button'
    also.append(alwaysIcon())
    also.addEventListener('click', (e) => { e.stopPropagation(); runAlso(key) })
    actions.append(also, act)
    const close = el('button', 'notice-close', '×')
    close.type = 'button'
    close.setAttribute('aria-label', t('notices.close-aria'))
    close.addEventListener('click', () => dismiss(key))
    actions.append(close)
    const bar = el('span', 'notice-bar')
    const fillBar = el('span', 'notice-bar-fill')
    bar.append(fillBar)
    card.append(face, text, actions, bar)
    card._parts = { face, title, when, detail, close, bar, fillBar, act, also }
    return card
  }

  function kindClass(n) {
    if (n.asking) return 'notice-ask'
    if (n.running) return 'notice-running'
    return `notice-${n.outcome || 'done'}`
  }

  function fill(card, n, pos) {
    const p = card._parts
    card.className = `notice-card ${kindClass(n)}${pos === 0 ? ' front' : ''}`
    card.style.setProperty('--notice-tint', colorOf(n.minion) || 'var(--tint)')
    card.style.setProperty('--pos', String(Math.min(pos, BEHIND + 1)))
    card.style.zIndex = String(50 - pos)
    card.setAttribute('aria-hidden', pos === 0 ? 'false' : 'true')
    p.face.textContent = n.face || (n.minion ? String(nameOf(n.minion) || '').trim().charAt(0) : '•')
    p.title.textContent = n.title
    p.when.textContent = n.whenText || (n.running ? ago(n.since) : ago(n.at))
    p.detail.textContent = [n.progress, n.detail].filter(Boolean).join(' · ')
    p.detail.hidden = !p.detail.textContent
    p.close.hidden = Boolean(n.running || n.asking)
    p.act.hidden = !n.action
    p.act.textContent = n.action?.label || ''
    p.act.disabled = Boolean(n.action?.busy)
    p.also.hidden = !n.also
    p.also.disabled = Boolean(n.also?.busy)
    p.also.title = n.also?.label || ''
    p.also.setAttribute('aria-label', n.also?.label || '')
    if (n.also && p.also.firstChild?.getAttribute?.('data-icon') !== (n.also.icon || 'always')) {
      p.also.replaceChildren(alwaysIcon(n.also.icon))     // one card, reused: the update's or the conflict's
    }
    const share = n.total ? Math.min(1, (n.finished || 0) / n.total) : 0
    p.bar.hidden = !(n.running && (n.total || n.sweep))
    p.bar.classList.toggle('sweep', Boolean(n.running && n.sweep && !n.total))
    p.fillBar.style.transform = n.total ? `scaleX(${share})` : ''
  }

  function row(n) {
    const line = el('div', `notice ${kindClass(n)}`)
    line.style.setProperty('--notice-tint', colorOf(n.minion) || 'var(--tint)')
    const text = el('div', 'notice-text')
    text.append(el('b', '', n.title), el('span', 'notice-detail', [n.progress, n.detail].filter(Boolean).join(' · ')),
                el('span', 'notice-when', n.whenText || (n.running ? t('notices.started-ago', { ago: ago(n.since) }) : ago(n.at))))
    line.append(el('span', 'notice-mark'), text)
    if (n.action) {
      const act = el('button', 'notice-go', n.action.label)
      act.type = 'button'
      act.disabled = Boolean(n.action.busy)
      act.addEventListener('click', () => runAction(n.key))
      line.append(act)
    }
    if (n.also) {
      const also = el('button', 'notice-also')
      also.type = 'button'
      also.title = n.also.label
      also.setAttribute('aria-label', n.also.label)
      also.disabled = Boolean(n.also.busy)
      also.append(alwaysIcon(n.also.icon))
      also.addEventListener('click', () => runAlso(n.key))
      line.append(also)
    }
    if (n.minion && onGo && (n.minion !== currentOf() || n.tab === 'calendar')) {
      const go = el('button', 'notice-go', n.asking ? t('notices.answer') : (n.tab === 'calendar' ? t('notices.open-calendar') : t('notices.go-to')))
      go.type = 'button'
      go.addEventListener('click', () => { setOpen(false); onGo(n.minion, n.tab) })
      line.append(go)
    }
    return line
  }

  /* One beat a second: the front card's turn, and finished cards that have been seen leaving. The
     pointer on the stack, or the list open, holds both. */
  function beat() {
    const step = now() - lastBeat
    lastBeat = now()
    if (!order.length || hovering || open) return
    const front = items.get(order[0])
    let changed = false
    // Time in front is counted only while it is really in front and nothing holds the stack: a card
    // that came in and was pushed back a moment later has not been seen.
    if (front && !front.running && !front.asking) front.shown = (front.shown || 0) + step
    if (front && !front.running && !front.asking && front.shown >= FRONT_MS) {
      front.live = false
      changed = true
    }
    const turning = order.filter((k) => !items.get(k)?.asking)
    if (!changed && !front?.asking && turning.length > 1 && now() - turnedAt >= TURN_MS) {
      order = [...order.slice(1), order[0]]
      changed = true
    }
    if (changed) { turnedAt = now(); paint() }
  }
  const ticker = setInterval(beat, 1000)
  ticker?.unref?.()

  return {
    el: root,
    beat,
    /* One event off the stream, or from the page. Anything it does not know about is ignored. */
    event(e) {
      if (!e || typeof e !== 'object') return
      if (e.type === 'state' && !e.minion && e.state === 'idle') {
        for (const n of [...items.values()]) {
          if (n.kind === 'turn' && n.running) finish(n.key, { title: t('notices.finished', { name: nameOf(n.minion) }), outcome: 'done', detail: n.said || n.detail })
        }
      } else if (e.type === 'state' && e.minion) {
        const key = `turn:${e.minion}`
        if (['thinking', 'speaking'].includes(e.state)) {
          const held = items.get(key)
          upsert(key, { minion: e.minion, kind: 'turn', running: true, live: true, tab: 'book', outcome: null,
                        title: t('notices.working', { name: nameOf(e.minion) }), said: held?.running ? held.said : '',
                        detail: e.waiting ? t('notices.waiting-reply')
                          : held?.running ? held.detail : (e.state === 'speaking' ? t('notices.speaking') : t('notices.thinking')),
                        since: held?.running ? held.since : now() })
        } else if (e.state === 'idle') {
          const held = items.get(key)
          finish(key, { title: t('notices.finished', { name: nameOf(e.minion) }), outcome: 'done', detail: held?.said || held?.detail || '' })
        }
        if (e.state !== 'thinking') items.delete(`ask:${e.minion}`)
      } else if (e.type === 'activity' && e.minion) {
        const key = `turn:${e.minion}`
        if (items.get(key)?.running) {
          upsert(key, { detail: e.tool
            ? (DOING_KEY[e.tool] ? t(DOING_KEY[e.tool], { detail: e.detail || '' }).trim() : `${e.tool} ${e.detail || ''}`.trim()).slice(0, 90)
            : String(e.detail || '').slice(0, 90) })
        }
      } else if (e.type === 'said' && e.minion && e.who && e.who !== 'you') {
        // What the user answered, while the user was elsewhere: the finish card carries it.
        const key = `turn:${e.minion}`
        const text = String(e.text || '').replace(/\s+/g, ' ').trim().slice(0, 110)
        if (!text) return
        if (items.get(key)?.running) upsert(key, { said: text })
        else if (e.minion !== currentOf()) {
          land(`said:${e.minion}:${now()}`, { minion: e.minion, kind: 'said', tab: 'book', outcome: 'message',
                                              title: t('notices.wrote-to-you', { name: nameOf(e.minion) }), detail: text })
        }
      } else if (e.type === 'permission' && e.minion) {
        const detail = WANTS_KEY[e.tool] ? t(WANTS_KEY[e.tool]) : (e.tool ? t('notices.wants-tool', { tool: e.tool }) : t('notices.wants-something'))
        upsert(`ask:${e.minion}`, { minion: e.minion, kind: 'ask', asking: true, running: false, live: true, tab: 'book',
                                    title: t('notices.wants-permission', { name: nameOf(e.minion) }), detail, outcome: null })
      } else if (e.type === 'conflict' && e.id && e.seat) {
        // A session stopped on a file another one is editing in its running turn. Waiting is the word (the safe answer); going on is the icon.
        // Of another minion the card names it and nothing of its conversation. Shown for the minion on
        // screen too (`always`): a stopped edit is a question the work waits on, wherever the user is.
        const waiting = e.answer === 'wait'
        upsert(`conflict:${e.id}`, { minion: e.seat, kind: 'conflict', asking: true, running: false, live: true,
                                     outcome: null, tab: 'book', file: e.file, always: true,
                                     title: t('notices.conflict-title', { name: nameOf(e.seat), file: e.file }),
                                     detail: e.other_name ? t('notices.conflict-other', { name: e.other_name })
                                       : t('notices.conflict-own', { title: e.other_title || '' }),
                                     also: e.answer ? null : { label: t('notices.conflict-go'), icon: 'edit',
                                                               payload: { conflict: e.id, choice: 'go' } },
                                     action: { label: waiting ? t('notices.conflict-waiting') : t('notices.conflict-wait'),
                                               idleLabel: t('notices.conflict-wait'), busyLabel: t('notices.conflict-waiting'),
                                               busy: Boolean(e.answer), payload: { conflict: e.id, choice: 'wait' } } })
      } else if (e.type === 'conflict-done' && e.id) {
        const key = `conflict:${e.id}`
        const held = items.get(key)
        const went = ['go', 'freed', 'waited'].includes(e.outcome)
        if (!held || !['go', 'freed', 'waited', 'still', 'unanswered'].includes(e.outcome)) items.delete(key)  // stopped: their own stop said it
        else land(key, { kind: 'conflict', action: null, also: null, outcome: went ? 'done' : 'failed',
                         title: t(went ? 'notices.conflict-went' : 'notices.conflict-left', { name: nameOf(held.minion), file: held.file }),
                         detail: went ? t(e.outcome === 'go' ? 'notices.conflict-went-go' : 'notices.conflict-went-free')
                           : t('notices.conflict-left-detail') }, { always: true })
      } else if (e.type === 'update' && e.engine && e.latest) {
        // A newer engine: the press is the permission, for this version only.
        // Once the user said yes to updates on their own, the notice says when; until the user has
        // answered at all, it carries the one question as an icon beside.
        if (items.get(`update:${e.engine}`)?.running) return      // installing: the offer is not asked again
        const name = engineName(e.engine)
        const versions = t('notices.update-versions', { installed: e.installed, latest: e.latest, source: e.source })
        upsert(`update:${e.engine}`, { kind: 'update', asking: true, running: false, live: true, outcome: null,
                                       face: '↑', title: t('notices.update-available', { name }),
                                       detail: e.auto === true && e.due && !e.held ? `${versions} · ${dueText(e.due)}` : versions,
                                       also: e.auto == null ? { label: t('notices.update-always'), payload: { auto: true } } : null,
                                       action: { label: t('notices.update-action'), idleLabel: t('notices.update-action'), busyLabel: t('notices.update-busy'),
                                                 payload: { engine: e.engine, version: e.latest } } })
      } else if (e.type === 'update-progress' && e.engine) {
        // The way the install goes, as a bar.
        // Bytes only where pip counts them; npm's download, the install and the check move without a share.
        const key = `update:${e.engine}`
        const held = items.get(key)
        const counted = e.stage !== 'install' && e.stage !== 'check' && e.total > 0
        const mb = (bytes) => (bytes / 1048576).toFixed(1)
        const STEP_KEY = { download: 'notices.update-step-download', install: 'notices.update-step-install',
                           check: 'notices.update-step-check', back: 'notices.update-step-back' }
        const stage = STEP_KEY[e.stage] ? t(STEP_KEY[e.stage]) : ''
        upsert(key, { kind: 'update', face: '↑', running: true, asking: false, live: true, outcome: null,
                      action: null, also: null, sweep: true,
                      title: t('notices.update-running', { name: engineName(e.engine), version: e.version || held?.latest || '' }),
                      progress: stage,
                      detail: counted ? t('notices.update-step-bytes', { done: mb(e.done), total: mb(e.total),
                                                                         share: Math.floor(Math.min(1, e.done / e.total) * 100) })
                                      : '',
                      total: counted ? e.total : 0, finished: counted ? e.done : 0,
                      since: held?.running ? held.since : now() })
      } else if (e.type === 'update-done' && e.engine) {
        const name = engineName(e.engine)
        land(`update:${e.engine}`, { kind: 'update', face: '↑', action: null, also: null, progress: '', total: 0, sweep: false,
                                     outcome: e.ok ? 'done' : 'failed',
                                     title: e.ok ? t(e.by === 'auto' ? 'notices.update-done-auto' : 'notices.update-done', { name, version: e.version })
                                       : e.back ? t('notices.update-back', { name, version: e.back }) : t('notices.update-failed', { name }),
                                     detail: e.ok ? t('notices.update-done-detail')
                                       : e.back ? t(e.stayed ? 'notices.update-back-detail' : 'notices.update-back-failed', { version: e.version })
                                       : (e.error || '') }, { always: true })
      } else if (e.type === 'permission-done') {
        for (const key of [...items.keys()]) if (key.startsWith('ask:') && (!e.minion || key === `ask:${e.minion}`)) items.delete(key)
      } else if (e.type === 'reminder' && e.title) {
        // From the calendars, by app.js: once per date and title.
        land(`reminder:${e.minion || ''}:${e.date}:${e.title}`,
             { minion: e.minion, kind: 'reminder', tab: 'calendar', outcome: 'reminder', face: e.when === 'today' ? '◷' : '◔',
               title: e.when === 'today' ? t('notices.reminder-today', { title: e.title }) : t('notices.reminder-tomorrow', { title: e.title }),
               detail: [e.minionName, e.kind === 'deadline' ? t('notices.deadline') : ''].filter(Boolean).join(' · '),
               whenText: e.when === 'today' ? t('notices.today') : t('notices.tomorrow'), always: true }, { always: true })
      } else if (e.type === 'task' && e.task?.minion) {
        const key = `turn:${e.task.minion}`
        const state = e.task.state
        if (['completed', 'failed', 'cancelled', 'interrupted'].includes(state)) {
          const TASK_TITLE_KEY = { completed: 'notices.finished', failed: 'notices.task-failed',
                                    cancelled: 'notices.task-cancelled', interrupted: 'notices.task-interrupted' }
          const held = items.get(key)
          finish(key, { title: t(TASK_TITLE_KEY[state], { name: nameOf(e.task.minion) }),
                        outcome: state === 'completed' ? 'done' : 'bad',
                        detail: String(e.task.detail || held?.said || e.task.prompt || '').slice(0, 90) })
        }
      } else if (e.type === 'job' && e.job) {
        const key = `${e.job}:${e.minion || 'panel'}:${e.key || ''}`
        const who = e.minion ? nameOf(e.minion) : t('notices.the-panel')
        const JOB_WHAT_KEY = { sort: 'notices.job-sort', extract: 'notices.job-extract', shape: 'notices.job-shape' }
        const what = JOB_WHAT_KEY[e.job] ? t(JOB_WHAT_KEY[e.job]) : t('notices.job-generic')
        if (e.running) {
          const held = items.get(key)
          upsert(key, { minion: e.minion, kind: e.job, running: true, live: true, tab: e.job === 'shape' ? null : 'files',
                        outcome: null, title: t('notices.job-running', { who, what }), detail: e.detail || '',
                        progress: e.total ? t('notices.progress', { finished: e.finished || 0, total: e.total }) : '',
                        total: e.total || 0, finished: e.finished || 0,
                        since: held?.running ? held.since : now() })
        } else {
          const JOB_DONE_KEY = { sort: 'notices.job-done-sort', extract: 'notices.job-done-extract', shape: 'notices.job-done-shape' }
          const done = JOB_DONE_KEY[e.job] ? t(JOB_DONE_KEY[e.job]) : t('notices.job-done-generic')
          finish(key, { title: e.error ? t('notices.job-error', { who })
                              : (e.stopped ? t('notices.job-stopped', { who })
                              : t('notices.job-done', { who, done })),
                        outcome: e.error ? 'bad' : 'done', detail: e.error || e.detail || '', progress: '', total: 0 })
        }
      } else {
        return
      }
      paint()
    },
    /* The minion on screen changed. */
    refresh() { paint() },
  }
}
