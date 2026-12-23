/* The notebook: everything a minion has said, on the left, per minion.

   With one line of text and a voice, a user could ask a minion something, get
   half an answer, be told it wanted to search, and never hear the rest --
   with nowhere to look, because the line had already been replaced
   and the voice was the only copy. The voice is the fragile part: when it
   fails there is no second attempt at the words.

   So the words are written down. Long answers, links, tables, code -- the
   things a voice cannot carry at all -- live here instead of being lost in
   the gap between what a minion says and what it can say out loud.

   One notebook per minion, because two minions sharing a page would be two
   conversations in one, and the whole design of this program is that they do
   not share anything. */

import { makeCalendar } from '/calendar.js'
import { makeFiles } from '/files.js'
import { makeFocus } from '/focus.js'
import { render, commonRoot } from '/markdown.js'
import { TOOL_WORDS, kindOf, arabicNumber } from '/activity.js'
import { viewCard, placeTasks } from '/views.js'
import { findAll, countLine } from '/transcript.js'
import { rtl, t } from '/i18n.js'
import { copyText } from '/copy.js'
import { splitFiles, fileUrl, isPicture } from './attached.js'
import ar from './lang/ar.js'
import { cleanQuestion, cleanOptionLabel } from './questions.js'

/* Icons, not words, on the buttons under a message. The words stay as the label a screen reader says and the tip on hover. */
const icon = (paths, size = 15) => `<svg viewBox="0 0 20 20" width="${size}" height="${size}" fill="none"
  stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`
const COPY_ICON = icon('<rect x="7" y="7" width="9.5" height="9.5" rx="2"/><path d="M13 7V5.5A2 2 0 0 0 11 3.5H5.5a2 2 0 0 0-2 2V11a2 2 0 0 0 2 2H7"/>')
const DONE_ICON = icon('<path d="M4.5 10.5 L8.3 14 L15.5 6.5"/>')
const FAIL_ICON = icon('<path d="M6 6 L14 14 M14 6 L6 14"/>')
const LISTEN_ICON = icon('<path d="M3.5 8v4h3l4 3.5v-11L6.5 8z"/><path d="M13.5 7.5a3.5 3.5 0 0 1 0 5M15.8 5.5a6.5 6.5 0 0 1 0 9"/>')

function copyButton(className, text, label = t('notebook.copy')) {
  const button = document.createElement('button')
  button.type = 'button'
  button.className = `${className} icon-btn`
  button.innerHTML = COPY_ICON
  button.setAttribute('aria-label', label)
  button.title = label
  let back = 0
  button.addEventListener('click', async () => {
    const ok = await copyText(typeof text === 'function' ? text() : text)
    button.innerHTML = ok ? DONE_ICON : FAIL_ICON
    button.classList.toggle('done', ok)
    button.title = ok ? t('notebook.copy.done') : t('notebook.copy.failed')
    clearTimeout(back)
    back = setTimeout(() => {
      button.innerHTML = COPY_ICON
      button.classList.remove('done')
      button.title = label
    }, 1400)
  })
  return button
}

/* Back to the box: a message still waiting to be sent, taken back to change or drop. */
const UNSEND_ICON = icon('<path d="M7.5 5 L4 8.5 L7.5 12"/><path d="M4 8.5h7.5a4.5 4.5 0 0 1 0 9H9.5"/>')
/* Down to what just arrived, when the user had scrolled up to read. */
const DOWN_ICON = icon('<path d="M10 4v11.5 M5.5 11 L10 15.5 L14.5 11"/>')

/* When a line was written, shown with its buttons. Today's lines say the time;
   older ones the day as well, since "10:42" alone is a lie about last week. */
function stamp(at) {
  if (!at) return ''
  const when = new Date(at * 1000)
  const time = when.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  return when.toDateString() === new Date().toDateString() ? time
    : `${when.toLocaleDateString([], { day: 'numeric', month: 'numeric' })} ${time}`
}

const SEARCH_ICON = icon('<circle cx="8.5" cy="8.5" r="5"/><path d="M12.3 12.3 L16.5 16.5"/>')
const EXPORT_ICON = icon('<path d="M10 3.5v9 M6.5 9 L10 12.5 L13.5 9 M4 14.5v2h12v-2"/>')

/* Which way a reply runs. A text-direction question, so it stays here with
   the element that has to be turned around, not with the renderer. */
const ARABIC = /[؀-ۿ]/


/* The panels a notebook can hold.

   One panel is the notebook itself; the rest are surfaces a minion needs to
   do its own work -- the language tutor's study plan has to be visible somewhere, and a
   spoken line is not somewhere. They live inside this panel rather than
   beside it because everything that makes it usable is already here: the
   place on screen, the drag handle, the open and shut, and the rule that it
   belongs to one minion at a time. A second floating panel would have to
   invent all four again and then disagree with this one.

   Which of them a minion offers is declared in minions.json, not here. Six
   of the seven have only the notebook, and their header does not change at
   all -- a single tab is not a choice, so it is not drawn. */
const PANELS = {
  book: {
    label: t('notebook.tab.chat'),
    tip: t('notebook.tab.chat.tip'),
    icon: `<path d="M4 4.5h5.2a1.6 1.6 0 0 1 1.6 1.6v9.4a1.2 1.2 0 0 0-1.2-1.2H4z"/>
           <path d="M16 4.5h-5.2a1.6 1.6 0 0 0-1.6 1.6v9.4a1.2 1.2 0 0 1 1.2-1.2H16z"/>`,
  },
  calendar: {
    label: t('notebook.tab.calendar'),
    tip: t('notebook.tab.calendar.tip'),
    icon: `<rect x="3" y="4.6" width="14" height="12" rx="2.2"/>
           <path d="M7 2.8v3.4M13 2.8v3.4M3 8.8h14"/>`,
  },
  files: {
    label: t('notebook.tab.files'),
    tip: t('notebook.tab.files.tip'),
    icon: `<rect x="3" y="4.6" width="14" height="11" rx="2.2"/>
           <path d="M3.4 12.4 6.9 9.2l3 2.4 2.9-3.4 3.8 3.9"/>
           <circle cx="7.4" cy="7.9" r="1.05"/>`,
  },
  focus: {
    label: t('notebook.tab.focus'),
    tip: t('notebook.tab.focus.tip'),
    icon: `<circle cx="10" cy="10" r="6.6"/><circle cx="10" cy="10" r="2.6"/>`,
  },
}

const ICON_WRAP = (paths) => `<svg viewBox="0 0 20 20" width="15" height="15"
  fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"
  stroke-linejoin="round" aria-hidden="true">${paths}</svg>`

const STOP_ICON = `<svg viewBox="0 0 16 16" width="10" height="10" fill="currentColor" aria-hidden="true"><rect x="3" y="3" width="10" height="10" rx="1.5"/></svg>`

function paintListenBtn(button, playing) {
  if (!button) return
  button.classList.add('icon-btn')
  if (playing) {
    button.classList.add('playing', 'on')
    button.setAttribute('aria-pressed', 'true')
    button.setAttribute('aria-label', t('notebook.listen.stop'))
    button.title = t('notebook.listen.stop')
    button.innerHTML = STOP_ICON
  } else {
    button.classList.remove('playing', 'on')
    button.setAttribute('aria-pressed', 'false')
    button.setAttribute('aria-label', t('notebook.listen.start'))
    button.title = t('notebook.listen.start')
    button.innerHTML = LISTEN_ICON
  }
}

export function makeNotebook({ onClose, onPanel, onAsk, onPick, onMove, onUndo, onSortAll, onDiscard, onDismiss, onStopSort, onCalendarScope,
                              onFolder, onFile, onRefresh, onOpen, onExtract, onEntry, onStop, onInterrupt, onReadAloud, onAnswer,
                              onOpenNote, onExport, onUnsend, onTakeBack, onRefine, onCarryOn, chartsFor }) {
  const root = document.createElement('aside')
  root.className = 'book'
  root.hidden = true

  /* Hidden and shown are two states; arriving and leaving are two more.

     `hidden` cannot be transitioned -- the element is not laid out -- so the
     attribute goes off a frame before the class goes on, and on the way out
     the attribute waits for the class to finish. `open` is read off the class
     rather than the attribute, so a panel on its way out already counts as
     shut and pressing the button again brings it straight back. */
  const LEAVING_MS = 260
  let leaving = 0

  function reveal() {
    clearTimeout(leaving)
    root.hidden = false
    // Lay it out at the start state before the class goes on, or the browser
    // sees one style change and there is nothing to move from.
    //
    // Reading a layout property rather than waiting a frame, and that is not a
    // preference: requestAnimationFrame does not run in a tab that is not
    // painting, so the version that waited for one left the notebook open,
    // laid out, and invisible for anyone who opened it and looked away. A
    // forced reflow happens now, whoever is watching.
    void root.offsetWidth
    root.classList.add('book-in')
    document.body.classList.add('workspace-open')
  }

  function conceal() {
    clearTimeout(leaving)
    root.classList.remove('book-in')
    document.body.classList.remove('workspace-open')
    leaving = setTimeout(() => { root.hidden = true }, LEAVING_MS)
  }

  const head = document.createElement('header')
  head.className = 'book-head'
  const title = document.createElement('b')
  title.className = 'book-who'
  const shut = document.createElement('button')
  shut.type = 'button'
  shut.className = 'book-shut'
  shut.setAttribute('aria-label', t('notebook.close'))
  shut.textContent = '×'
  shut.addEventListener('click', () => { conceal(); onClose?.() })
  const bar = document.createElement('div')
  bar.className = 'book-bar'
  const actions = document.createElement('div')
  actions.className = 'workspace-actions'
  const silence = document.createElement('button')
  silence.type = 'button'
  silence.className = 'ask-btn'
  silence.textContent = t('notebook.mute')
  silence.onclick = () => onInterrupt?.()
  const stop = document.createElement('button')
  stop.type = 'button'
  stop.className = 'ask-btn'
  stop.textContent = t('notebook.task.stop')
  stop.onclick = () => onStop?.()
  actions.append(silence, stop)
  // Search and export: two quiet icons beside the close button.
  const tool = (label, icon, act) => {
    const b = document.createElement('button')
    b.type = 'button'
    b.className = 'book-icon'
    b.setAttribute('aria-label', label)
    b.title = label
    b.innerHTML = icon
    b.addEventListener('click', act)
    return b
  }
  const findBtn = tool(t('notebook.find.tool'), SEARCH_ICON, () => openSearch())
  bar.append(title, actions, shut)
  const tools = document.createElement('div')
  tools.className = 'book-tools'
  let developer = false
  findBtn.hidden = true
  tools.append(findBtn)

  /* Search in the conversation on screen. Every hit is marked with the CSS highlight API -- the text
     is not rewrapped, so nothing a reply drew (a link, a diff) is broken by being searched -- and the
     one the user is on is marked stronger and scrolled to. Starts at the newest and walks back, as a
     transcript is searched; a hit inside a folded stretch of work opens it. */
  const finder = document.createElement('div')
  finder.className = 'book-find'
  finder.hidden = true
  const findField = document.createElement('input')
  findField.type = 'search'
  findField.placeholder = t('notebook.find.placeholder')
  findField.setAttribute('aria-label', t('notebook.find.label'))
  const findCount = document.createElement('span')
  findCount.className = 'book-find-count'
  findCount.setAttribute('aria-live', 'polite')
  const step = (label, text, by) => {
    const b = document.createElement('button')
    b.type = 'button'
    b.className = 'book-find-step'
    b.textContent = text
    b.setAttribute('aria-label', label)
    b.addEventListener('click', () => move(by))
    return b
  }
  const findShut = document.createElement('button')
  findShut.type = 'button'
  findShut.className = 'book-find-step'
  findShut.textContent = '×'
  findShut.setAttribute('aria-label', t('notebook.find.close'))
  findShut.addEventListener('click', () => closeSearch())
  finder.append(findField, findCount, step(t('notebook.find.older'), '↑', -1), step(t('notebook.find.newer'), '↓', 1), findShut)
  const MARKS = typeof CSS !== 'undefined' && CSS.highlights && typeof Highlight !== 'undefined'
  let hits = []
  let hitAt = 0

  function runSearch(keep = false) {
    const words = findField.value
    const before = hits.length
    hits = []
    if (words.trim()) {
      const walk = document.createTreeWalker(page, NodeFilter.SHOW_TEXT, {
        acceptNode: (n) => (n.parentElement?.closest('button, .book-message') ? NodeFilter.FILTER_REJECT
          : NodeFilter.FILTER_ACCEPT) })
      for (let n = walk.nextNode(); n; n = walk.nextNode()) {
        for (const [from, to] of findAll(n.data, words)) {
          const range = new Range()
          range.setStart(n, from)
          range.setEnd(n, to)
          hits.push(range)
        }
      }
    }
    // A new search starts at the newest hit; the same search, refreshed by a new line, stays put.
    hitAt = keep && hits.length >= before ? Math.min(hitAt, hits.length - 1) : Math.max(0, hits.length - 1)
    paintSearch(!keep)
  }

  function paintSearch(scroll = true) {
    findCount.textContent = findField.value.trim() ? countLine(hitAt, hits.length) : ''
    finder.classList.toggle('none', Boolean(findField.value.trim()) && !hits.length)
    if (!MARKS) return
    CSS.highlights.set('book-hit', new Highlight(...hits))
    CSS.highlights.set('book-hit-now', new Highlight(...(hits[hitAt] ? [hits[hitAt]] : [])))
    const now = hits[hitAt]
    if (!now || !scroll) return
    const steps = now.startContainer.parentElement?.closest('.note-steps')
    if (steps?.hidden) {
      steps.hidden = false
      steps.previousElementSibling?.setAttribute('aria-expanded', 'true')
    }
    // A hit in the lines of a closed edit opens that edit too (edits start closed).
    const edit = now.startContainer.parentElement?.closest('.note-view')
    const closed = edit?.querySelector('.view-toggle[aria-expanded="false"]')
    if (closed && !closed.contains(now.startContainer)) closed.click()
    now.startContainer.parentElement?.scrollIntoView({ block: 'center' })
  }

  function move(by) {
    if (!hits.length) return
    hitAt = (hitAt + by + hits.length) % hits.length
    paintSearch()
  }

  function openSearch() {
    if (!developer) return
    finder.hidden = false
    findField.focus()
    findField.select()
    if (findField.value.trim()) runSearch()
  }

  function closeSearch() {
    finder.hidden = true
    hits = []
    if (MARKS) { CSS.highlights.delete('book-hit'); CSS.highlights.delete('book-hit-now') }
  }

  findField.addEventListener('input', () => runSearch())
  findField.addEventListener('keydown', (event) => {
    event.stopPropagation()          // the page's own keys (Enter sends, Escape stops) are not for this box
    if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); move(event.shiftKey ? 1 : -1) }
    if (event.key === 'Escape') { event.preventDefault(); closeSearch() }
  })

  // The strip is drawn only when there is more than one panel to reach, so a
  // minion with just a notebook keeps exactly the header it had.
  const tabs = document.createElement('div')
  tabs.className = 'book-tabs'
  tabs.setAttribute('role', 'tablist')
  tabs.hidden = true
  // The tabs and the two icons share one row: layout.js takes the rest of the bar away, and a
  // row of its own for two icons would push the conversation down for nothing.
  const top = document.createElement('div')
  top.className = 'book-top'
  top.append(tabs, tools)
  head.append(bar, top, finder)

  const page = document.createElement('div')
  page.className = 'book-page conversation-page'
  page.setAttribute('aria-label', t('notebook.tab.chat'))

  // Dragged from its inner edge. Written to a custom property rather than a
  // width so the layout rule stays in the stylesheet and this only supplies
  // the number.
  const grip = document.createElement('div')
  grip.className = 'book-grip'
  grip.setAttribute('role', 'separator')
  grip.setAttribute('aria-orientation', 'vertical')
  let dragging = false
  grip.addEventListener('pointerdown', (event) => {
    dragging = true
    grip.setPointerCapture(event.pointerId)
  })
  grip.addEventListener('pointermove', (event) => {
    if (!dragging) return
    // Its width is the distance from the edge it hangs from: the right, or -- since the
    // notebook can move -- the left, or both sides at once in the middle.
    const at = document.body.dataset.book
    const reach = at === 'left' ? event.clientX - 18
      : at === 'center' ? 2 * Math.abs(event.clientX - innerWidth / 2)
      : innerWidth - event.clientX - 18
    // As wide as the window; layout.js stops it at the menu, and joins them when it gets close.
    const wide = Math.min(Math.max(reach, 280), innerWidth - 28)
    document.documentElement.style.setProperty('--book-wide', `${Math.round(wide)}px`)
    dispatchEvent(new Event('book-wide'))
  })
  grip.addEventListener('pointerup', () => { dragging = false })

  // Every panel except the notebook is a placeholder until its own phase is
  // built. They are made once and kept, so switching costs nothing and each
  // one keeps where it was scrolled to.
  const views = { book: page }
  const holder = document.createElement('div')
  holder.className = 'book-body'
  holder.append(page)

  // Something arrived below while the user was reading higher up. Following them down is
  // wrong -- it drags them off what the user is reading -- so the page says so and waits for them.
  const below = document.createElement('button')
  below.type = 'button'
  below.className = 'book-below icon-btn'
  below.innerHTML = DOWN_ICON
  below.setAttribute('aria-label', t('notebook.jump_to_new'))
  below.title = t('notebook.jump_to_new')
  below.hidden = true
  holder.append(below)
  const nearEnd = () => page.scrollHeight - page.scrollTop - page.clientHeight < 60
  below.addEventListener('click', () => { page.scrollTop = page.scrollHeight; below.hidden = true })
  page.addEventListener('scroll', () => { if (nearEnd()) below.hidden = true }, { passive: true })
  // After a line lands: down with it if the user was at the end, or tell them there is more.
  const follow = (atEnd) => {
    if (atEnd) page.scrollTop = page.scrollHeight
    else if (panel === 'book') below.hidden = false
  }

  // The calendar is a built panel rather than a placeholder. It is made once
  // and kept, like the rest, so stepping to another tab and back does not
  // throw away the month the user had walked to.
  const calendar = makeCalendar({ onAsk, onRefresh, onEntry, onScope: onCalendarScope })
  views.calendar = calendar.el
  holder.append(calendar.el)

  const files = makeFiles({ onPick, onMove, onUndo, onAsk, onFolder, onFile,
                           onOpen, onExtract, onSortAll, onDiscard, onDismiss, onStopSort })
  views.files = files.el
  holder.append(files.el)

  const focus = makeFocus({ onAsk })
  views.focus = focus.el
  holder.append(focus.el)

  /* The reader: a file a minion linked to, over the conversation rather than instead of it.

     Over, because opening a file is a glance -- the user is reading a reply and wants to see the thing
     it names. Closing it puts them back exactly where the user was, with the conversation never having
     moved. Esc closes it, as it closes everything else here.

     It says the file's NAME and nothing else. Not the folder, not the path, not on hover: the
     panel knows where the file is, the page does not (notefile.py). */
  const reader = document.createElement('div')
  reader.className = 'book-reader'
  reader.hidden = true
  const readerBar = document.createElement('div')
  readerBar.className = 'book-reader-bar'
  const readerName = document.createElement('span')
  readerName.className = 'book-reader-name'
  const readerShut = document.createElement('button')
  readerShut.type = 'button'
  readerShut.className = 'book-reader-shut'
  readerShut.setAttribute('aria-label', t('notebook.reader.close'))
  readerShut.textContent = '×'
  readerBar.append(readerName, readerShut)
  const readerBody = document.createElement('div')
  readerBody.className = 'book-reader-body'
  reader.append(readerBar, readerBody)
  holder.append(reader)

  root.append(head, holder, grip)

  function shutReader() { reader.hidden = true; readerBody.replaceChildren() }
  readerShut.addEventListener('click', shutReader)
  reader.addEventListener('keydown', (event) => { if (event.key === 'Escape') shutReader() })

  /* Every link a minion wrote that points at a file it can reach. One listener on the page rather
     than one per link: a conversation has hundreds of them and they are redrawn constantly. */
  page.addEventListener('click', (event) => {
    const link = event.target.closest?.('.note-open')
    if (!link) return
    event.preventDefault()
    openNote(link.dataset.open || '', link.textContent || '')
  })

  async function openNote(path, label) {
    if (!onOpenNote) return
    reader.hidden = false
    readerName.textContent = label
    readerBody.replaceChildren(Object.assign(document.createElement('p'),
      { className: 'book-reader-note', textContent: t('notebook.reader.opening') }))
    readerShut.focus()
    let file
    try {
      file = await onOpenNote(showing, path)
    } catch (why) {
      readerBody.replaceChildren(Object.assign(document.createElement('p'),
        { className: 'book-reader-note', textContent: why?.message || t('notebook.reader.open_failed') }))
      return
    }
    readerName.textContent = file.name || label
    const body = document.createElement('div')
    // A note is read the way it was written; anything else is code, and code is read as it is.
    if (/\.(md|markdown)$/i.test(file.name || '')) {
      body.className = 'book-page book-reader-note-body'
      body.dir = ARABIC.test(file.text || '') ? 'rtl' : 'ltr'
      body.innerHTML = render(file.text, { cwd: minionsSeen?.[showing]?.cwd || '' })
    } else {
      body.className = 'book-reader-code'
      body.dir = 'ltr'
      const pre = document.createElement('pre')
      pre.textContent = file.text || ''
      body.append(pre)
    }
    readerBody.replaceChildren(body)
    if (file.clipped) {
      readerBody.append(Object.assign(document.createElement('p'),
        { className: 'book-reader-note', textContent: t('notebook.reader.truncated') }))
    }
  }

  let showing = null
  let liveRun = null          // the run going now for the minion shown: their lines in it can be taken back
  let minionsSeen = null
  let panel = 'book'
  let activeReadingId = null

  function setReadingState(entryId, on = true) {
    activeReadingId = on ? (entryId || activeReadingId) : null
    for (const btn of page.querySelectorAll('.note-listen:not(.note-copy)')) {
      const isThis = Boolean(on && (entryId ? btn.dataset.id === entryId : (activeReadingId ? btn.dataset.id === activeReadingId : true)))
      paintListenBtn(btn, isThis)
    }
  }

  // Where each minion was last reading. Coming back to a minion and landing
  // somewhere other than where you left is the panel forgetting, not helping.
  const lastPanel = {}
  const scrolled = {}

  function openPanel(id, { announce = true } = {}) {
    if (!views[id]) return
    scrolled[panel] = views[panel].scrollTop
    views[panel].hidden = true
    panel = id
    // One section at a time again: the conversation beside every tool made the page
    // too wide. The conversation is its own tab, like the rest.
    views[id].hidden = false
    views[id].scrollTop = scrolled[id] || 0
    if (showing) lastPanel[showing] = id
    for (const button of tabs.children) {
      const on = button.dataset.panel === id
      button.setAttribute('aria-selected', on ? 'true' : 'false')
      button.tabIndex = on ? 0 : -1
    }
    if (announce) onPanel?.(id)
  }

  function drawTabs(offered) {
    tabs.replaceChildren()
    tabs.hidden = offered.length < 2
    if (tabs.hidden) return
    for (const id of offered) {
      const spec = PANELS[id]
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'book-tab'
      button.dataset.panel = id
      button.setAttribute('role', 'tab')
      button.title = spec.tip
      button.innerHTML = `${ICON_WRAP(spec.icon)}<span>${spec.label}</span>`
      button.addEventListener('click', () => openPanel(id))
      tabs.append(button)
    }
    // Arrow keys walk the strip, which is what a tablist is expected to do
    // and the only way to reach a tab without a mouse.
    tabs.onkeydown = (event) => {
      // the strip reads with the page: on an Arabic page "next" is to the left
      const step = event.key === (rtl ? 'ArrowLeft' : 'ArrowRight') ? 1 : event.key === (rtl ? 'ArrowRight' : 'ArrowLeft') ? -1 : 0
      if (!step) return
      event.preventDefault()
      const at = offered.indexOf(panel)
      const next = offered[(at + step + offered.length) % offered.length]
      openPanel(next)
      tabs.querySelector(`[data-panel="${next}"]`)?.focus()
    }
  }

  /* A question with choices, as a line of the conversation: it stays when the user leaves and comes
     back, and once answered it shows the question and what the user chose -- nothing else. opens a
     box inside the card; the page's own text box is for something else. The minion wrote it as a
     marked line and hub.py cut it out (split_questions). */
  const el = (tag, cls, text) => {
    const n = document.createElement(tag)
    if (cls) n.className = cls
    if (text != null) n.textContent = text
    return n
  }

  function asked(entry) {
    const row = el('div', 'note note-ask')
    row.dataset.id = entry.id || ''
    const questions = Array.isArray(entry.questions) ? entry.questions.map(cleanQuestion) : []
    const arabic = questions.some((q) => /[\u0600-\u06ff]/.test(q.q))
    const qt = (key) => arabic ? (ar[key] || t(key)) : t(key)
    row.__questions = questions
    // SKIPPED is the wire value sent to the minion when a question is passed over -- kept as the
    // original word so the protocol does not change; `words()` swaps it for the shown text only.
    const SKIPPED = 'تخطّيت'
    const words = (a) => (a || []).map((x) => (x === SKIPPED ? qt('notebook.ask.skipped') : cleanOptionLabel(x))).join(qt('notebook.ask.separator'))
    if (Array.isArray(entry.answers)) {
      for (const [i, q] of questions.entries()) {
        const one = el('div', 'ask-done-row')
        one.append(el('span', 'ask-done-q', q.q),
                   el('b', `ask-done-a${(entry.answers[i] || [])[0] === SKIPPED ? ' ask-skipped' : ''}`,
                      words(entry.answers[i]) || '—'))
        one.dir = 'auto'
        row.append(one)
      }
      return row
    }
    // One answer per question, by position: undefined = not yet, SKIPPED = passed over. The user can go back
    // and forward, so nothing is sent until the review -- or at once with one question.
    const state = { at: 0, answers: questions.map(() => undefined), picked: new Set(), other: false, on: 0, sent: false }
    const single = questions.length === 1
    const card = el('div', 'ask-card')
    card.tabIndex = 0
    row.append(card)

    const reply = () => {
      const plain = state.answers.map(words)
      return single ? plain[0] : plain.map((a, i) => `${questions[i].q} ← ${a}`).join('\n')
    }
    const finish = () => {
      state.sent = true
      paint()
      onAnswer?.(showing, entry.id, state.answers, reply())
    }
    // Where the picks start when the user lands on a question: what the user chose there before, if anything.
    const land = (at) => {
      state.at = at
      state.other = false
      const q = questions[at]
      const had = q ? state.answers[at] : undefined
      state.picked = new Set(q && had ? had.map((l) => q.options.findIndex((o) => o.label === l)).filter((i) => i >= 0) : [])
      state.on = state.picked.size ? Math.min(...state.picked) : 0
      paint()
      card.focus({ preventScroll: true })
    }
    const answer = (labels) => {
      state.answers[state.at] = labels
      if (single) return finish()
      land(state.at + 1)
    }
    const pick = (index) => {
      if (state.sent) return
      const q = questions[state.at]
      if (index === q.options.length) {
        state.other = true
        state.on = index
        paint()
        card.querySelector('textarea')?.focus()
        return
      }
      if (q.multi) {
        state.picked.has(index) ? state.picked.delete(index) : state.picked.add(index)
        state.on = index
        return paint()
      }
      answer([q.options[index].label])
    }
    const multiDone = () => {
      const q = questions[state.at]
      if (state.picked.size) answer([...state.picked].sort((a, b) => a - b).map((i) => q.options[i].label))
    }

    const button = (cls, text, onClick, disabled = false) => {
      const b = el('button', cls, text)
      b.type = 'button'
      b.disabled = disabled
      b.addEventListener('click', onClick)
      return b
    }

    function review() {
      const head = el('header')
      head.append(el('b', 'ask-q', qt('notebook.ask.review_title')))
      const list = el('div', 'ask-review')
      questions.forEach((q, i) => {
        const one = el('button', 'ask-review-row')
        one.type = 'button'
        const a = state.answers[i]
        one.append(el('span', 'ask-done-q', q.q),
                   el('b', `ask-done-a${!a || a[0] === SKIPPED ? ' ask-skipped' : ''}`, a ? words(a) : qt('notebook.ask.unanswered')))
        one.dir = 'auto'
        one.title = qt('notebook.ask.change_answer')
        one.addEventListener('click', () => land(i))
        list.append(one)
      })
      const nav = el('div', 'ask-nav')
      nav.append(button('ask-nav-btn', qt('notebook.ask.back'), () => land(questions.length - 1)),
                 el('span', 'ask-nav-gap'),
                 button('ask-done', qt('notebook.ask.send'), finish, state.answers.some((a) => !a)))
      card.replaceChildren(head, list, nav)
    }

    function paint() {
      if (state.sent) {
        card.replaceChildren(el('p', 'ask-wait', qt('notebook.ask.sending')))
        return
      }
      if (state.at >= questions.length) return review()
      const q = questions[state.at]
      const head = el('header')
      if (!single) head.append(el('span', 'ask-step', `${state.at + 1}/${questions.length}`))
      head.append(el('b', 'ask-q', q.q))
      head.dir = 'auto'
      const list = el('ol', 'ask-opts')
      const had = state.answers[state.at]
      const typedBefore = had && had[0] !== SKIPPED && !q.options.some((o) => had.includes(o.label)) ? had[0] : ''
      const rows = [...q.options, { label: typedBefore || qt('notebook.ask.other_option'), desc: typedBefore ? qt('notebook.ask.written_answer') : qt('notebook.ask.write_own'), other: true }]
      rows.forEach((opt, i) => {
        const chosen = state.picked.has(i) || (opt.other && typedBefore)
        const b = el('button', `ask-opt${i === state.on ? ' on' : ''}${chosen ? ' picked' : ''}${opt.other ? ' other' : ''}`)
        b.type = 'button'
        const text = el('span')
        text.append(el('b', null, opt.label))
        if (opt.desc) text.append(el('small', null, opt.desc))
        text.dir = 'auto'
        const key = el('kbd', null, String(i + 1))
        if (opt.recommended) {
          b.classList.add('rec')
          key.title = qt('notebook.ask.recommended')
          key.setAttribute('aria-label', `${i + 1} · ${qt('notebook.ask.recommended')}`)
        }
        b.append(key, text)
        b.addEventListener('click', () => pick(i))
        const item = el('li')
        item.append(b)
        list.append(item)
      })
      card.replaceChildren(head, list)
      if (state.other) {
        const box = el('form', 'ask-own')
        const field = el('textarea')
        field.rows = 2
        field.placeholder = qt('notebook.ask.own_placeholder')
        field.dir = 'auto'
        field.value = typedBefore
        box.append(field, button('ask-done', single ? qt('notebook.ask.send') : qt('notebook.ask.done'), () => box.requestSubmit()))
        box.addEventListener('submit', (event) => {
          event.preventDefault()
          const typed = field.value.trim()
          if (typed) answer([typed])
        })
        field.addEventListener('keydown', (event) => {
          event.stopPropagation()
          if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); box.requestSubmit() }
          if (event.key === 'Escape') { state.other = false; paint(); card.focus() }
        })
        card.append(box)
      }
      // Back · skip · forward, and for a question with several answers.
      const nav = el('div', 'ask-nav')
      if (!single) nav.append(button('ask-nav-btn', qt('notebook.ask.back'), () => land(state.at - 1), state.at === 0))
      nav.append(button('ask-nav-btn', qt('notebook.ask.skip'), () => answer([SKIPPED])))
      nav.append(el('span', 'ask-nav-gap'))
      if (q.multi && !state.other) nav.append(button('ask-done', qt('notebook.ask.done'), multiDone, !state.picked.size))
      if (!single) nav.append(button('ask-nav-btn', qt('notebook.ask.forward'), () => land(state.at + 1), !state.answers[state.at]))
      card.append(nav)
    }

    card.addEventListener('keydown', (event) => {
      if (state.sent || state.other || event.target.closest('textarea') || state.at >= questions.length) return
      const q = questions[state.at]
      const count = q.options.length + 1
      const digit = Number(event.key)
      if (Number.isInteger(digit) && digit >= 1 && digit <= count) pick(digit - 1)
      else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        state.on = (state.on + (event.key === 'ArrowDown' ? 1 : -1) + count) % count
        paint()
      } else if (event.key === 'Enter' && event.ctrlKey && q.multi) multiDone()
      else if (event.key === 'Enter' && event.target === card) pick(state.on)
      else return
      event.preventDefault()
      event.stopPropagation()
    })
    paint()
    return row
  }

  /* Fold a tool step into the group above it, when there is one to fold into.

     Everything a minion did between one thing it said and the next is ONE row that opens -- not one
     row per file and not one row per kind of work.
     Measured on a real conversation: 400 entries, 377 of them tool steps, came
     back as 377 rows; by kind they were still 105, because reading and editing take turns. As one
     block per stretch they are 23 -- the shape of the conversation, with the work folded into it.

     The detail is not thrown away: it is under the head, one line per step with a count, and it
     opens when the user presses it.

     Returns true when it was folded and nothing new should be added. */
  const KIND_HEADS = {
    read: t('notebook.group.read'), write: t('notebook.group.write'), run: t('notebook.group.run'), plan: t('notebook.group.plan'),
    web: t('notebook.group.web'),
  }
  // What a stretch is called when it did more than one kind of thing.
  const MIXED_HEAD = t('notebook.group.mixed')
  const stepText = (entry) => `${TOOL_WORDS[entry.tool] || entry.tool || ''} ${entry.text || ''}`.trim()

  /* An empty closed group: a head that opens, and the steps under it. */
  function newGroup() {
    const group = document.createElement('div')
    group.className = 'note note-tool note-group'
    group.dataset.kinds = ''
    group.dataset.steps = '0'
    const head = document.createElement('button')
    head.type = 'button'
    head.className = 'note-group-head'
    const steps = document.createElement('div')
    steps.className = 'note-steps'
    steps.hidden = true
    head.addEventListener('click', () => {
      steps.hidden = !steps.hidden
      head.setAttribute('aria-expanded', String(!steps.hidden))
    })
    head.setAttribute('aria-expanded', 'false')
    group.append(head, steps)
    return group
  }

  /* A single step row becomes the first step of a new group, which takes its place. */
  function groupFrom(single) {
    const group = newGroup()
    group.dataset.kinds = single.dataset.kind || ''
    const first = document.createElement('div')
    first.className = 'note-step'
    // Carrying the text and the count across, not just the words on screen: without them the
    // very next identical step opened a second line instead of counting onto this one.
    first.dataset.text = single.dataset.text || single.textContent
    first.dataset.times = single.dataset.times || '1'
    first.textContent = single.textContent
    group.querySelector('.note-steps').append(first)
    group.dataset.steps = first.dataset.times
    single.replaceWith(group)
    return group
  }

  const isSingle = (row) => row?.classList?.contains('note-tool') && !row.classList.contains('note-group')

  function folded(entry, host = page) {
    const last = host.lastElementChild
    if (!last) return false
    // Straight after a single step: the two become a group, whatever the two were doing.
    if (isSingle(last)) return fold(groupFrom(last), kindOf(entry.tool), stepText(entry))
    if (last.classList?.contains('note-group')) return fold(last, kindOf(entry.tool), stepText(entry))
    return false
  }

  /* An edit's card (a diff, a written file) joins the same group as the steps around it -- one
     block for the stretch, its count going up and its head changing, with each change closed
     inside it. Returns true when folded. */
  function foldedCard(card, host = page) {
    const last = host.lastElementChild
    const group = last?.classList?.contains('note-group') ? last : isSingle(last) ? groupFrom(last) : null
    if (!group) return false
    addCard(group, card)
    return true
  }

  /* A card with nothing to fold into starts a group of its own, so the steps after it join it. */
  function groupOf(card) {
    const group = newGroup()
    addCard(group, card)
    if (batching) paintHead(group)
    return group
  }

  function addCard(group, card) {
    group.querySelector('.note-steps').append(card)
    group.dataset.steps = String(Number(group.dataset.steps || 0) + 1)
    const kinds = new Set((group.dataset.kinds || '').split(',').filter(Boolean))
    kinds.add('write')       // a diff or a written file is an edit, whatever tool made it
    group.dataset.kinds = [...kinds].join(',')
    if (!batching) paintHead(group)
  }

  function fold(group, kind, text) {
    const steps = group.querySelector('.note-steps')
    const last = steps.lastElementChild
    // The very same step again is a count on the line it already has -- never a second line.
    if (last && last.dataset.text === text) {
      last.dataset.times = String(Number(last.dataset.times || 1) + 1)
      last.textContent = `${text} ×${arabicNumber(last.dataset.times)}`
    } else {
      const step = document.createElement('div')
      step.className = 'note-step'
      step.dataset.text = text
      step.dataset.times = '1'
      step.textContent = text
      steps.append(step)
    }
    // The count is the steps taken, not the rows drawn: four reads of one file said "one step".
    // Kept on the group rather than counted from its children, so folding four hundred steps is
    // four hundred additions and not four hundred walks of a growing list.
    const count = Number(group.dataset.steps || 0) + 1
    group.dataset.steps = String(count)
    const kinds = new Set((group.dataset.kinds || '').split(',').filter(Boolean))
    kinds.add(kind)
    group.dataset.kinds = [...kinds].join(',')
    // While a whole conversation is being laid out, the head is written once at the end rather
    // than once per step: rewriting it 377 times on the way in was most of what the fold cost.
    if (!batching) paintHead(group)
    return true
  }

  /* What the closed row says: what kind of work it was, and how many steps are under it. */
  function paintHead(group) {
    const kinds = (group.dataset.kinds || '').split(',').filter(Boolean)
    const what = kinds.length === 1 ? (KIND_HEADS[kinds[0]] || MIXED_HEAD) : MIXED_HEAD
    group.querySelector('.note-group-head').textContent =
      `${what} (${arabicNumber(group.dataset.steps || 0)})`
  }
  let batching = false

  function paintTakeBack(row) {
    const want = Boolean(onTakeBack && row.dataset.run && row.dataset.run === liveRun
                         && !row.classList.contains('note-queued'))
    const has = row.querySelector('.note-takeback')
    if (want === Boolean(has)) return
    if (!want) return has.remove()
    const back = document.createElement('button')
    back.type = 'button'
    back.className = 'note-listen note-unsend note-takeback icon-btn'
    back.innerHTML = UNSEND_ICON
    back.setAttribute('aria-label', t('notebook.unsend.live'))
    back.title = t('notebook.unsend.live')
    back.addEventListener('click', () => {
      back.disabled = true
      onTakeBack(showing, row.dataset.id, () => { back.disabled = false })
    })
    const acts = row.querySelector('.note-actions')
    acts?.insertBefore(back, acts.querySelector('.note-time'))
  }

  /* Ways to reshape the text it just wrote (as ChatGPT has them). The minion makes them for this answer (hub.split_refinements). They are
     what gets sent, so they are words, not icons -- the words ARE the choice. Only under the latest
     reply, and gone once the user has said something after it: an old option would reshape the wrong text. */
  /* The pictures and files the user sent with a message: a picture as itself, a file as its name. */
  function filesStrip(paths) {
    const strip = document.createElement('div')
    strip.className = 'note-files'
    for (const path of paths) {
      const url = fileUrl(showing, path)
      const a = document.createElement('a')
      a.className = 'note-file'
      a.href = url
      a.target = '_blank'
      a.rel = 'noopener'
      const name = path.slice(path.lastIndexOf('/') + 1)
      a.title = name
      if (isPicture(path)) {
        const img = document.createElement('img')
        img.src = url
        img.alt = name
        img.loading = 'lazy'
        a.append(img)
      } else {
        a.classList.add('note-file-doc')
        a.textContent = name
        a.dir = 'auto'
      }
      strip.append(a)
    }
    return strip
  }

  function refineRow(options) {
    const offer = document.createElement('div')
    offer.className = 'note-refine'
    for (const text of options) {
      const chip = document.createElement('button')
      chip.type = 'button'
      chip.className = 'refine-chip'
      chip.textContent = text
      chip.addEventListener('click', () => {
        offer.hidden = true
        onRefine(showing, text)
      })
      offer.append(chip)
    }
    return offer
  }

  function lastRefineOnly() {
    const all = [...page.querySelectorAll('.note-refine')]
    const lastYou = [...page.querySelectorAll('.note-you:not(.note-draft)')].pop()
    all.forEach((offer, at) => {
      const after = lastYou && (offer.compareDocumentPosition(lastYou) & Node.DOCUMENT_POSITION_FOLLOWING)
      offer.hidden = at < all.length - 1 || Boolean(after)
    })
  }

  function line(entry, minions) {
    // The notebook belongs to one minion, so a relative path in it is
    // relative to that minion's folder -- not to whoever is on screen.
    const ctx = { cwd: minions?.[showing]?.cwd || '', vault: commonRoot(minions) }
    if (entry.who === 'ask') return asked(entry)
    const row = document.createElement('div')
    row.className = `note note-${entry.who === 'you' ? 'you' : entry.who === 'tool' ? 'tool' : 'them'}`
    if (entry.id) row.dataset.id = entry.id
    if (entry.who === 'tool') {
      if (entry.err) row.classList.add('note-err')   // an error the panel wrote here (app.js toNotebook)
      // The tool's name arrives as it is -- `Read`, `Edit` -- and is read in Arabic here, one
      // place for the live event and for the same line coming back out of the saved conversation.
      row.textContent = stepText(entry)
      row.dataset.text = row.textContent
      row.dataset.times = '1'
      row.dataset.kind = kindOf(entry.tool)
      return row
    }
    // Their pictures and files (ui/attached.js): their lines are drawn as the pictures, not as words.
    const [said, files] = entry.who === 'you' ? splitFiles(entry.text) : [entry.text, []]
    const body = document.createElement('div')
    body.className = 'note-body'
    body.innerHTML = render(said, ctx)
    // A reply is whatever language it is written in, and the two do not read
    // in the same direction. Judged per entry rather than set on the panel.
    body.dir = ARABIC.test(said || '') ? 'rtl' : 'ltr'
    const from = document.createElement('span')
    from.className = 'note-from'
    from.textContent = entry.who === 'you' ? t('notebook.you') : (minions?.[entry.who]?.name || '')
    row.append(from)
    if (said) row.append(body)
    if (files.length && showing) row.append(filesStrip(files))
    // A block of code copies on its own, as it does in Claude Code: the command, not the reply around it.
    for (const pre of body.querySelectorAll('pre')) {
      const code = pre.textContent
      pre.classList.add('has-copy')
      pre.append(copyButton('code-copy', code, pre.classList.contains('sendable') ? t('notebook.copy.text') : t('notebook.copy')))
    }
    // The reply as the user would paste it: the Markdown it was written in, not the page's drawing of it.
    // and share one row under the message.
    const acts = document.createElement('div')
    acts.className = 'note-actions'
    if (entry.text) acts.append(copyButton('note-listen note-copy', entry.text))
    if (entry.who === 'you') row.__text = entry.text
    // Still waiting for the minion to finish what it is on: their to take back.
    if (entry.who === 'you' && entry.queued && entry.guidance_id && onUnsend) {
      row.classList.add('note-queued')
      const back = document.createElement('button')
      back.type = 'button'
      back.className = 'note-listen note-unsend icon-btn'
      back.innerHTML = UNSEND_ICON
      back.setAttribute('aria-label', t('notebook.unsend.queued'))
      back.title = t('notebook.unsend.queued')
      back.addEventListener('click', () => { back.disabled = true; onUnsend(showing, entry.guidance_id, () => { back.disabled = false }) })
      acts.append(back)
    }
    // Already with the running turn: it cannot be unsent, so taking it back stops
    // the turn and the words come back to the box. Only while that run goes -- `live` adds and drops it.
    if (entry.who === 'you' && entry.run_id && !entry.queued) row.dataset.run = entry.run_id
    if (entry.at) {
      const time = document.createElement('span')
      time.className = 'note-time'
      time.textContent = stamp(entry.at)
      acts.append(time)
    }
    // The charts it drew for this answer (hub: the [[chart: id]] line), under its words, each with its pin.
    if (entry.who !== 'you' && Array.isArray(entry.charts) && entry.charts.length && chartsFor) row.append(chartsFor(showing, entry.charts))
    row.append(acts)
    if (entry.who !== 'you' && Array.isArray(entry.refine) && entry.refine.length && onRefine) row.append(refineRow(entry.refine))
    paintTakeBack(row)
    // A reply the user was not on screen for was written, not spoken: this is how the user hears it after.
    if (entry.who !== 'you' && entry.id && onReadAloud) {
      const listen = document.createElement('button')
      listen.type = 'button'
      listen.className = 'note-listen'
      listen.dataset.id = entry.id
      paintListenBtn(listen, activeReadingId === entry.id)
      listen.addEventListener('click', () => {
        if (listen.classList.contains('playing')) {
          setReadingState(null, false)
          onInterrupt?.()
        } else {
          setReadingState(entry.id, true)
          onReadAloud(showing, entry.id)
        }
      })
      acts.prepend(listen)
    }
    return row
  }

  return {
    el: root,
    get open() { return root.classList.contains('book-in') },
    get minion() { return showing },

    get panel() { return panel },
    get developer() { return developer },

    /* Open a named panel from outside -- a file dropped on the page has to
       land somewhere the user can see it, and that somewhere is the files tab. Does
       nothing for a minion that does not offer it. */
    go(id) { if (views[id]) openPanel(id) },

    show(minionId, minions, live) {
      // A file opened from one minion's conversation has no business staying on screen over
      // another's.
      if (showing !== minionId) { activeReadingId = null; liveRun = null; shutReader(); closeSearch() }
      showing = minionId
      minionsSeen = minions || minionsSeen
      title.textContent = minions?.[minionId]?.name || ''
      // The conversation only. The files view still lives here, but is shown on the Files page (layout.js).
      drawTabs(['book'])
      openPanel('book', { announce: false })
      reveal()
    },

    /* After the minion has been working. The conversation stays
       the only panel. */
    retab() {
      drawTabs(['book'])
      if (panel !== 'book') openPanel('book')
    },

    hide() { conceal() },

    /* Replace the whole page -- used when it opens and when the user changes
       minion, because each one has its own notebook. */
    message(text, retry) {
      const message = document.createElement('div')
      message.className = 'book-message'
      message.setAttribute('role', 'status')
      const words = document.createElement('p')
      words.textContent = text
      message.append(words)
      if (retry) {
        const button = document.createElement('button')
        button.type = 'button'
        button.textContent = t('notebook.retry')
        button.addEventListener('click', retry)
        message.append(button)
      }
      page.replaceChildren(message)
    },

    fill(entries, minions) {
      minionsSeen = minions || minionsSeen
      if (!entries.length) {
        this.message(t('notebook.empty'))
        return
      }
      // A reply that carried a question card's answers is on the card already.
      //
      // Built into a fragment and put in once. Two reasons, and they are the same reason: a
      // conversation that had gone four hundred rows was four hundred rows again on every reopen
      // (the steps arrived grouped and came back ungrouped), and four hundred
      // appends into a live page is four hundred chances to lay the panel out. The steps fold on
      // the way in, through the same `folded` the live line uses, so history and the moment it
      // happened read the same.
      const frag = document.createDocumentFragment()
      batching = true
      for (const entry of entries) {
        if (entry.answer_to) continue
        // A step with something to show (a diff, a written file, a task list) is its own card,
        // never folded: it is the part of the work the user opens a notebook to see.
        const card = entry.who === 'tool' && viewCard(entry)
        if (card && entry.view.type === 'tasks') {
          if (!placeTasks(card, frag)) frag.append(card)
          continue
        }
        // An edit's card folds into the stretch's group like any step.
        if (card) {
          if (!foldedCard(card, frag)) frag.append(groupOf(card))
          continue
        }
        if (entry.who === 'tool' && !entry.err && !entry.plain && folded(entry, frag)) continue
        frag.append(line(entry, minions))
      }
      batching = false
      for (const group of frag.querySelectorAll('.note-group')) paintHead(group)
      page.replaceChildren(frag)
      lastRefineOnly()
      page.scrollTop = page.scrollHeight
      below.hidden = true
      if (!finder.hidden) runSearch()
    },

    /* A question card was answered: it becomes the question and what the user chose. */
    answered(id, answers, minions) {
      const row = page.querySelector(`.note-ask[data-id="${CSS.escape(id)}"]`)
      if (!row) return
      const questions = row.__questions
      if (questions) row.replaceWith(line({ id, who: 'ask', questions, answers }, minions))
    },

    /* What the calendar tab shows. Handed in from outside for the same reason
       the notebook is: the panel asks the server, and the view draws. */
    fillCalendar(data, name) { calendar.fill(data, name) },
    calendar,

    /* The files tab is handed its listing the same way, and handed back so
       the page can drive one row at a time while an upload is in flight. */
    fillFiles(data) { files.fill(data) },
    fillFocus(data) { focus.fill(data) },
    get files() { return files },

    /* One more line, as it happens. Only scrolls when the user was already at the
       bottom: dragging them away from something the user is reading is worse than
       missing a line the user can reach in one gesture. */
    add(entry, minions) {
      minionsSeen = minions || minionsSeen
      if (entry.answer_to) {
        // The words are on the card; only their draft line, if any, goes.
        page.querySelector('.note-draft')?.remove()
        return
      }
      const atEnd = page.scrollHeight - page.scrollTop - page.clientHeight < 60
      page.querySelector('.book-message')?.remove()
      const draft = page.querySelector('.note-draft')
      if (entry.who === 'you') draft?.remove()
      // Steps of the same kind, one after another, are one row that opens:
      // the detail is kept, it just stops being twenty lines of "reading glass.js" in the middle
      // of a conversation.
      const card = entry.who === 'tool' && viewCard(entry)
      if (card && entry.view.type === 'tasks' && placeTasks(card, page)) {
        follow(atEnd)
        return
      }
      if (!card && entry.who === 'tool' && !entry.err && !entry.plain && folded(entry)) {
        follow(atEnd)
        return
      }
      const edit = card && entry.view.type !== 'tasks'
      if (edit && foldedCard(card)) {
        follow(atEnd)
        return
      }
      const row = edit ? groupOf(card) : card || line(entry, minions)
      // The minion's finished words take the place of the same words still being written, where
      // they already are -- not moved to the end under whatever landed meanwhile.
      const writing = page.querySelector('.note-writing')
      if (writing && entry.who !== 'you' && entry.who !== 'tool') writing.replaceWith(row)
      // A line that lands while the user is still talking goes above their words, not under them.
      else if (draft?.isConnected) page.insertBefore(row, draft)
      else page.append(row)
      lastRefineOnly()
      follow(atEnd)
      if (!finder.hidden && findField.value.trim()) runSearch(true)
    },

    /* Ctrl+F from the page, while the notebook is open. */
    search() { if (panel === 'book') openSearch() },
    setDeveloper(on) { developer = on === true; findBtn.hidden = !developer; if (!developer) closeSearch() },

    /* Their words while the user is still saying them: the streaming ear sends
       the sentence so far, again and again, so this is one row replaced in
       place -- and marked, because it is still being revised. The real line
       from `said` takes its place; `settle()` drops it when nothing came. */
    draft(text, minions) {
      const atEnd = page.scrollHeight - page.scrollTop - page.clientHeight < 60
      page.querySelector('.book-message')?.remove()
      const row = line({ who: 'you', text }, minions)
      row.classList.add('note-draft')
      const old = page.querySelector('.note-draft')
      if (old) old.replaceWith(row)
      else page.append(row)
      if (atEnd) page.scrollTop = page.scrollHeight
    },
    settle() { page.querySelector('.note-draft')?.remove() },

    /* The minion's reply while it is still being written ("here it is live, in
       the panel it gathers everything and writes it at once"). One row, redrawn in place as the
       words come; the finished line from `add` takes its place, and a turn that ends without one
       takes it away (`unwrite`) -- words that were never finished are not part of the record. */
    writing(who, text, minions) {
      const atEnd = page.scrollHeight - page.scrollTop - page.clientHeight < 60
      const row = line({ who, text }, minions || minionsSeen)
      row.classList.add('note-writing')
      const old = page.querySelector('.note-writing')
      const draft = page.querySelector('.note-draft')
      if (old) old.replaceWith(row)
      else if (draft?.isConnected) page.insertBefore(row, draft)
      else page.append(row)
      follow(atEnd)
    },
    unwrite() { page.querySelector('.note-writing')?.remove() },

    /* The allowance ran out in the middle of the job.
       One row at the end: when it comes back, and the button that has it carry on by itself then. Pressed,
       it says when it will, with a way to take that back. Gone when there is nothing waiting. */
    stalled(view) {
      page.querySelector('.note-stall')?.remove()
      if (!view?.stalled || !onCarryOn) return
      const atEnd = page.scrollHeight - page.scrollTop - page.clientHeight < 60
      // HH:MM, as the server's own sentence has it (allowance.clock) -- not "03:30 AM" inside Arabic.
      const when = (t) => (t ? new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }) : '')
      const row = document.createElement('div')
      row.className = 'note note-stall'
      const said = document.createElement('span')
      said.className = 'stall-said'
      const minion = showing
      const held = view.held ? String(view.held) : ''
      const cross = () => {
        const off = document.createElement('button')
        off.type = 'button'
        off.className = 'icon-btn stall-off'
        off.innerHTML = FAIL_ICON
        const offWords = held ? t('notebook.stall.held_off') : t('notebook.stall.no_auto')
        off.setAttribute('aria-label', offWords)
        off.title = offWords
        off.addEventListener('click', () => { off.disabled = true; onCarryOn(minion, false) })
        return off
      }
      if (held) {
        // Their own words, kept while the allowance is spent: shown, so the user decides
        // whether they go. The button in the minion's
        // colour sends them when it renews, the cross beside it takes them
        // back into the box.
        row.classList.add('note-held')
        const words = document.createElement('div')
        words.className = 'stall-held'
        words.dir = 'auto'
        words.textContent = held
        const back = when(view.resets_at)
        said.textContent = view.armed
          ? (view.at ? t('notebook.stall.held_at', { time: when(view.at) }) : t('notebook.stall.held_later'))
          : (back ? t('notebook.stall.held_waiting_at', { time: back }) : t('notebook.stall.held_waiting'))
        row.append(words, said)
        if (!view.armed) {
          const go = document.createElement('button')
          go.type = 'button'
          go.className = 'stall-go'
          go.textContent = t('notebook.stall.held_send')
          go.addEventListener('click', () => { go.disabled = true; onCarryOn(minion, true) })
          row.append(go)
        }
        row.append(cross())
      } else if (view.armed) {
        said.textContent = view.at ? t('notebook.stall.resume_at', { time: when(view.at) }) : t('notebook.stall.resume_later')
        row.append(said, cross())
      } else {
        const back = when(view.resets_at)
        said.textContent = back ? t('notebook.stall.ended_at', { time: back }) : t('notebook.stall.ended')
        const go = document.createElement('button')
        go.type = 'button'
        go.className = 'stall-go'
        go.textContent = t('notebook.stall.resume_button')
        go.addEventListener('click', () => { go.disabled = true; onCarryOn(minion, true) })
        row.append(said, go)
      }
      page.append(row)
      follow(atEnd)
    },

    /* A waiting message the user took back, or that its stopped run will never send. */
    unsaid(id) { page.querySelector(`.note[data-id="${CSS.escape(id)}"]`)?.remove() },
    /* A waiting message that went to the minion: no longer their to take back. */
    sent(id) {
      const row = page.querySelector(`.note[data-id="${CSS.escape(id)}"]`)
      row?.classList.remove('note-queued')
      row?.querySelector('.note-unsend')?.remove()
    },
    /* The run going now for the minion shown, or null. With `ended`, only that run
       stops counting -- a newer one that started in between keeps its buttons. */
    live(runId, ended) {
      if (ended && liveRun !== ended) return
      liveRun = runId || null
      for (const row of page.querySelectorAll('.note-you[data-run]')) paintTakeBack(row)
    },
    /* The last thing the user wrote here, for the arrow key in an empty box. */
    lastMine() {
      const rows = page.querySelectorAll('.note-you:not(.note-draft)')
      return rows.length ? rows[rows.length - 1].__text || '' : ''
    },
    setReading(entryId, on) { setReadingState(entryId, on) },
  }
}
