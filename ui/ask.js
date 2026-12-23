import { t } from './i18n.js'
/* A yes/no over a page (moved here from layout.js when the accounts page needed it too).
   Resolves true only on yes; Escape, "no" and a press outside all say no. `danger` paints yes red, for the risky act alone. */
import { showWindow, hideWindow } from './windows.js'

function el(tag, cls, text) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text != null) node.textContent = text
  return node
}

/* What a help button opens:
   a small window over everything, the settings included, with the name on top and the words under it.
   It was a line that dropped open under the name. `said` is the full explanation (the help.* keys): paragraphs split by a blank line, and a paragraph whose lines start with "- " is a
   list. A list of strings is a list too. Long ones scroll inside the window, never past the screen.
   Escape, the ✕ and a press outside close it, and the focus goes back to the button that opened it. */
export function explainIn(name, said, from) {
  const veil = el('div', 'skill-veil help-veil win-veil')
  const box = el('section', 'skill-ask help-box win-box')
  box.setAttribute('role', 'dialog')
  box.setAttribute('aria-modal', 'true')
  const head = el('header', 'help-head')
  const title = el('b', 'help-title', name)
  title.id = `help-${Math.random().toString(36).slice(2)}`
  box.setAttribute('aria-labelledby', title.id)
  const shut = el('button', 'center-page-close')
  shut.type = 'button'
  shut.setAttribute('aria-label', t('layout.close'))
  shut.innerHTML = '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l8 8M14 6l-8 8"/></svg>'
  head.append(title, shut)
  const body = el('div', 'help-body')
  const blocks = Array.isArray(said) ? [said.map((line) => `- ${line}`).join('\n')] : String(said).split(/\n{2,}/)
  // The first sentence is the answer and reads first (help-lead); a list item's name, before its colon,
  // is what the eye scans down for.
  for (const [at, block] of blocks.entries()) {
    const lines = block.split('\n').filter(Boolean)
    if (lines.length && lines.every((line) => line.startsWith('- '))) {
      const list = el('ul', 'help-list')
      for (const line of lines) {
        const item = el('li')
        const text = line.slice(2)
        const cut = text.indexOf(': ')
        if (cut > 0 && cut <= 32) item.append(el('b', 'help-term', text.slice(0, cut)), text.slice(cut))
        else item.textContent = text
        list.append(item)
      }
      body.append(list)
    } else {
      body.append(el('p', at === 0 ? 'help-said help-lead' : 'help-said', block))
    }
  }
  box.append(head, body)
  veil.append(box)
  const close = () => {
    hideWindow(veil, () => veil.remove())
    window.removeEventListener('keydown', onKey, true)
    from?.setAttribute('aria-expanded', 'false')
    from?.focus()
  }
  // On the window, so it runs before a sheet's own Escape on the document: over a markets sheet,
  // Escape shuts the explanation and leaves the sheet (listeners on one node all run, in order).
  const onKey = (event) => { if (event.key === 'Escape') { event.stopPropagation(); close() } }
  shut.addEventListener('click', close)
  veil.addEventListener('mousedown', (event) => { if (event.target === veil) close() })
  window.addEventListener('keydown', onKey, true)
  document.body.append(veil)
  from?.setAttribute('aria-expanded', 'true')
  showWindow(veil)
  shut.focus()
}

/* A beside a name (rule): the pages say nothing under a control, and what needs
   explaining opens in a small window on a press. Here and not in layout.js since the markets page
   needed it too, and layout.js imports that page. */
export function helpTip(name, said) {
  const ask = el('button', 'settings-help', '?')
  ask.type = 'button'
  ask.setAttribute('aria-label', t('settings.help', { name }))
  ask.setAttribute('aria-haspopup', 'dialog')
  ask.setAttribute('aria-expanded', 'false')
  ask.addEventListener('click', (event) => {
    event.preventDefault()              // inside a label, the press is not the field's
    event.stopPropagation()             // inside a card, the press is the 's and not the card's
    explainIn(name, typeof said === 'function' ? said() : said, ask)
  })
  return ask
}

// `careful`: a yes that is a promise of their (a real person's consent), not a risky act -- drawn plain, but
// Enter does not answer it and the focus starts on no, like a risky one.
export function confirmIn(wrap, said, yesLabel, opts = {}) {
  return askWindow(wrap, el('p', 'skill-ask-said', said), [], yesLabel, opts)
}

const MARK = {
  yes: '<path d="m3.5 8.5 3 3 6-7"/>',
  no: '<path d="m4.5 4.5 7 7M11.5 4.5l-7 7"/>',
  cloud: '<path d="M4.5 12.5h7a3 3 0 0 0 .3-6 4 4 0 0 0-7.6 1A2.5 2.5 0 0 0 4.5 12.5z"/>',
  maker: '<path d="M3 13.5V6l5-3 5 3v7.5z"/><path d="M6.5 13.5v-4h3v4"/>',
}
const mark = (name, cls = '') => {
  const s = el('span', `ask-mark ${cls}`.trim())
  s.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${MARK[name]}</svg>`
  return s
}

/* What is given, said in rows and not in a sentence. The title is the question; ✓ rows are what the agent may do, ✕ rows what it never
   does; `tag` is what leaves this computer, a dashed line with its own mark ({icon, text}); the full words
   wait behind (`help`). `face` and `tint` are the agent's: its face beside the title, its colour an edge. */
export function confirmLimits(wrap, { title, rows = [], tag = null, help = '', face = '', tint = '', yesLabel, ...opts }) {
  const head = el('div', 'ask-head')
  if (face) head.append(el('span', 'ask-face', face))
  head.append(el('b', 'ask-title', title))
  if (help) head.append(helpTip(title, help))
  const limits = el('div', 'ask-limits')
  for (const [at, row] of rows.entries()) {
    const line = el('div', `ask-lim ${row.can ? 'can' : 'never'}`)
    line.style.setProperty('--k', at)
    line.append(mark(row.can ? 'yes' : 'no'), el('span', null, row.text))
    limits.append(line)
  }
  const parts = [limits]
  if (tag) {
    const out = el('span', 'ask-tag')
    out.append(mark(tag.icon || 'cloud'), el('span', null, tag.text))
    parts.push(out)
  }
  return askWindow(wrap, head, parts, yesLabel, { ...opts, tint })
}

function askWindow(wrap, label, parts, yesLabel, { noLabel = t('ask.no'), danger = false, careful = danger, tint = '' } = {}) {
  return new Promise((done) => {
    const veil = el('div', 'skill-veil skill-veil-ask win-veil')
    const box = el('section', 'skill-ask win-box')
    box.setAttribute('role', 'alertdialog')
    box.setAttribute('aria-modal', 'true')
    if (tint) { box.classList.add('ask-edge'); box.style.setProperty('--ask-tint', tint) }
    const row = el('div', 'skill-ask-row')
    const yes = el('button', danger ? 'skill-get skill-get-danger' : 'skill-get', yesLabel)
    yes.type = 'button'
    const no = el('button', 'skill-chip', noLabel)
    no.type = 'button'
    row.append(yes, no)
    // The window is named by its question: the title when there is one, not the face or the beside it.
    const named = label.querySelector('.ask-title') || label
    named.id = `ask-${Math.random().toString(36).slice(2)}`
    box.setAttribute('aria-labelledby', named.id)
    box.append(label, ...parts, row)
    veil.append(box)
    const close = (answer) => { hideWindow(veil, () => veil.remove()); document.removeEventListener('keydown', onKey, true); done(answer) }
    const onKey = (event) => {
      if (event.key === 'Escape') { event.stopPropagation(); close(false) }
      // Enter means yes -- except on a risky one, where it presses the button that has the focus, and on
      // another button in the window (the), which Enter presses as it would anywhere else
      const other = event.target instanceof HTMLButtonElement && box.contains(event.target) && event.target !== yes
      if (event.key === 'Enter' && !careful && !other) { event.stopPropagation(); event.preventDefault(); close(true) }
    }
    yes.addEventListener('click', () => close(true))
    no.addEventListener('click', () => close(false))
    veil.addEventListener('mousedown', (event) => { if (event.target === veil) close(false) })
    document.addEventListener('keydown', onKey, true)
    wrap.append(veil)
    showWindow(veil)
    // a risky yes does not take the focus: Enter on a window that just opened should not log them out
    ;(careful ? no : yes).focus()
  })
}

/* The notice before a skill's programs leave the box (called from layout.js, kept here
   beside the other asking windows): the question as the title,
   three risks as marks, the full words behind, and a button held down for HOLD ms instead of a box to
   tick -- a press that cannot happen by accident, and no sentence to read first. Space holds it from the
   keyboard. Resolves true only once the hold is full; letting go early drains it.
   ⚠️ The responsibility line is a short draft: its final wording is a lawyer's before launch. */
export const HOLD = 1400
const RISK = {
  files: '<path d="M4 2.5h5l3 3v8H4z"/><path d="M9 2.5v3h3"/>',
  net: '<circle cx="8" cy="8" r="5.5"/><path d="M2.5 8h11M8 2.5c-2 2.6-2 8.4 0 11M8 2.5c2 2.6 2 8.4 0 11"/>',
  unchecked: '<path d="M8 2 3 4v4c0 3 2.2 5 5 6 2.8-1 5-3 5-6V4z"/><path d="M8 6v3M8 11h0"/>',
}
export function confirmOpen(wrap, name) {
  return new Promise((done) => {
    const veil = el('div', 'skill-veil skill-veil-ask win-veil')
    const box = el('section', 'skill-ask skill-ask-open win-box')
    box.setAttribute('role', 'alertdialog')
    box.setAttribute('aria-modal', 'true')
    const head = el('div', 'ask-head')
    const question = t('layout.skills.open-ask', { name })
    const title = el('b', 'ask-title', question)
    title.dir = 'auto'
    title.id = `ask-${Math.random().toString(36).slice(2)}`
    box.setAttribute('aria-labelledby', title.id)
    head.append(title, helpTip(question, t('help.skills.open')))
    const risks = el('div', 'open-risks')
    for (const [at, key] of ['files', 'net', 'unchecked'].entries()) {
      const line = el('div', 'open-risk')
      line.style.setProperty('--k', at)
      const mk = el('span', 'open-risk-mark')
      mk.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${RISK[key]}</svg>`
      line.append(mk, el('span', null, t(`layout.skills.risk-${key}`)))
      risks.append(line)
    }
    const row = el('div', 'skill-ask-row')
    const yes = el('button', 'open-hold')
    yes.type = 'button'
    yes.append(el('i'), el('span', null, t('layout.skills.open-hold')))
    yes.style.setProperty('--hold', `${HOLD}ms`)
    const no = el('button', 'skill-chip', t('layout.no'))
    no.type = 'button'
    row.append(yes, no)
    box.append(head, risks, el('p', 'skill-note', t('layout.skills.open-liability')), row)
    veil.append(box)
    let held = 0
    const close = (answer) => { clearTimeout(held); hideWindow(veil, () => veil.remove()); document.removeEventListener('keydown', onKey); done(answer) }
    const onKey = (event) => { if (event.key === 'Escape') { event.stopPropagation(); close(false) } }
    const press = () => {
      if (yes.classList.contains('on')) return
      yes.classList.add('on')
      held = setTimeout(() => close(true), HOLD)
    }
    const letGo = () => { yes.classList.remove('on'); clearTimeout(held) }
    yes.addEventListener('pointerdown', (event) => { if (event.button === 0) press() })
    for (const ev of ['pointerup', 'pointerleave', 'pointercancel', 'blur']) yes.addEventListener(ev, letGo)
    yes.addEventListener('keydown', (event) => { if (event.key === ' ' && !event.repeat) { event.preventDefault(); press() } })
    yes.addEventListener('keyup', (event) => { if (event.key === ' ') { event.preventDefault(); letGo() } })
    no.addEventListener('click', () => close(false))
    veil.addEventListener('mousedown', (event) => { if (event.target === veil) close(false) })
    document.addEventListener('keydown', onKey)
    wrap.append(veil)
    showWindow(veil)
    no.focus()                      // the safe answer holds the focus, not the risky one
  })
}
