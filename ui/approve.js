/* The approval sheet.

   Every connector call the gate holds (action_gate.py) waits here for them: the real call, not a
   summary the agent wrote.

   Until this file the open edition had no face for the gate at all: a held call waited the gate's
   nine minutes with nothing on screen and was refused, so nothing "with their yes" could ever be done.

   The words are not edited here. The yes is bound to the exact input the agent gave (its
   fingerprint), so a changed letter is a different action; the way to change it is to refuse and say
   what to change in the chat, and the agent asks again with the new words.

   Everything shown came from the agent, so it goes in as text (textContent), never as markup. */
import { t } from './i18n.js'

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}
const bidi = (node) => { node.dir = 'auto'; return node }

// Hand-drawn, one stroke width, the panel's own family (project rule).
const ICON = {
  later: '<circle cx="10" cy="10" r="6.5"/><path d="M10 6.5V10l2.5 1.6"/>',
  talk: '<path d="M4 5.5h12v7.5H9l-3.5 2.5V13H4z"/><path d="M7.5 9.2h5"/>',
}
const icon = (name, label) => {
  const b = el('button', 'apr-icon')
  b.type = 'button'
  b.title = label
  b.setAttribute('aria-label', label)
  b.innerHTML = `<svg viewBox="0 0 20 20" aria-hidden="true">${ICON[name]}</svg>`
  return b
}

/* `names(id)`: an agent's name. `faces(id)`: its face, beside the title. `onTalk(minion)`: refused,
   and the chat is where the user says what to change. */
export function makeApproval({ api, post, names = (id) => id, faces = () => '', onTalk = () => {} }) {
  const waiting = new Map()           // id -> card, only the ones still pending and unexpired
  const listeners = new Set()
  let shown = null                    // the card on the sheet
  let tick = 0

  const sheet = el('aside', 'apr')
  sheet.setAttribute('aria-label', t('approve.title'))
  sheet.hidden = true
  const head = el('header', 'apr-head')
  const face = el('span', 'apr-face')
  const title = bidi(el('h2', 'apr-title'))
  const left = el('span', 'apr-left')
  head.append(face, title, left)
  const body = el('div', 'apr-body')
  const say = el('p', 'apr-say')
  say.setAttribute('role', 'status')
  const acts = el('div', 'apr-acts')
  const yes = el('button', 'apr-yes')
  yes.type = 'button'
  const later = icon('later', t('approve.later'))
  const talk = icon('talk', t('approve.talk'))
  const push = el('span', 'apr-push')
  acts.append(yes, later, push, talk)
  const honest = el('p', 'apr-honest')
  sheet.append(head, body, acts, say, honest)

  const live = (card) => card && card.state === 'pending' && (!card.expires || card.expires * 1000 > Date.now())
  const changed = () => { for (const fn of listeners) { try { fn() } catch { /* a page gone */ } } }

  function field(label, value, cls = '') {
    const row = el('div', `apr-field ${cls}`.trim())
    row.append(el('span', 'apr-label', label))
    const v = bidi(el('div', 'apr-value', value))
    row.append(v)
    return row
  }

  function minutesLeft(card) {
    // With the day's cap when the gate counts this tool (action_gate): "3 of 15 today".
    const today = card.today && Number.isInteger(card.today.limit)
      ? t('approve.today', { used: card.today.used, limit: card.today.limit }) : ''
    if (!card.expires) return today
    const m = Math.max(0, Math.ceil((card.expires * 1000 - Date.now()) / 60000))
    return [t('approve.left', { n: m }), today].filter(Boolean).join(' · ')
  }

  function paint() {
    if (!shown) return
    const card = shown
    const input = card.input && typeof card.input === 'object' ? card.input : {}
    face.textContent = faces(card.minion) || ''
    title.textContent = `${names(card.minion)} · ${card.tool}`
    left.textContent = minutesLeft(card)
    body.replaceChildren()
    body.append(field(t('approve.connector'), String(card.connector || '')))
    body.append(field(t('approve.input'), JSON.stringify(input, null, 2), 'apr-text apr-code'))
    yes.textContent = t('approve.yes')
    honest.textContent = t('approve.honest')
    talk.disabled = false
    yes.disabled = false
  }

  function show(card) {
    shown = card
    say.textContent = ''
    say.classList.remove('bad')
    paint()
    sheet.hidden = false
    document.body.classList.add('approving')
    clearInterval(tick)
    tick = setInterval(() => {
      if (!shown) return
      if (!live(shown)) return drop(shown.id, t('approve.expired'))
      left.textContent = minutesLeft(shown)
    }, 15000)
    yes.focus()
  }

  function close() {
    shown = null
    sheet.hidden = true
    document.body.classList.remove('approving')
    clearInterval(tick)
  }

  // The next one waiting, or the sheet goes away.
  function next() {
    const card = [...waiting.values()].find(live)
    if (card) show(card)
    else close()
  }

  function drop(id, note) {
    waiting.delete(id)
    changed()
    if (shown?.id !== id) return
    if (note) {
      say.textContent = note
      yes.disabled = talk.disabled = true
      setTimeout(() => { if (!shown || shown.id === id) next() }, 1600)
    } else next()
  }

  async function decide(approve) {
    if (!shown) return
    const card = shown
    yes.disabled = talk.disabled = true
    say.classList.remove('bad')
    say.textContent = ''
    try {
      const res = await post('/api/actions', { id: card.id, fingerprint: card.fingerprint, approve })
      const out = await res.json().catch(() => ({}))
      if (!res.ok || !out.ok) throw new Error(out.error || t('approve.failed'))
      waiting.delete(card.id)
      changed()
      if (!approve) { close(); onTalk(card.minion); return }
      next()
    } catch (why) {
      say.classList.add('bad')
      say.textContent = why?.message || t('approve.failed')
      yes.disabled = talk.disabled = false
    }
  }

  yes.addEventListener('click', () => decide(true))
  talk.addEventListener('click', () => decide(false))
  later.addEventListener('click', close)
  sheet.addEventListener('keydown', (event) => { if (event.key === 'Escape') close() })

  return {
    el: sheet,
    /* A gate event, or a card read at load. A new one opens the sheet unless one is already open. */
    take(card) {
      if (!card?.id) return
      if (live(card)) {
        const fresh = !waiting.has(card.id)
        waiting.set(card.id, card)
        changed()
        if (fresh && !shown) show(card)
      } else if (waiting.has(card.id)) {
        drop(card.id, shown?.id === card.id && card.state === 'expired' ? t('approve.expired') : '')
      }
    },
    async load() {
      try {
        const data = await api('/api/actions')
        for (const card of data.waiting || []) this.take(card)
      } catch { /* none waiting, or the panel is between tokens */ }
    },
    waiting: (minion) => [...waiting.values()].filter((c) => live(c) && (!minion || c.minion === minion)),
    open(id) { const card = waiting.get(id); if (live(card)) show(card) },
    listen(fn) { listeners.add(fn); return () => listeners.delete(fn) },
  }
}
