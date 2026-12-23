import { t } from './i18n.js'

/* The focus tab: what the minion has worked out about them.

   It is called "focus" and not "weak points": shorter, and it names the thing you do
   here rather than the feeling it gives.

   THE DECISION THAT SHAPES THIS FILE

   There is no list of sections in it. The language tutor finds new patterns in the user's
   German as the user goes and writes them into their own notes; the day the user adds a
   section called "listening sentences" it has to appear here without anyone editing a
   program. So the server reads the headings the minion actually wrote and
   this draws whatever comes back. Nothing here knows what a weak point is.

   One section open at a time, because the panel is 380px wide and three open
   sections are three unreadable ones. */

const CARET = `<svg viewBox="0 0 20 20" width="13" height="13" fill="none"
  stroke="currentColor" stroke-width="1.6" stroke-linecap="round"
  stroke-linejoin="round" aria-hidden="true"><path d="M7.6 4.8 12.4 10l-4.8 5.2"/></svg>`

export function makeFocus({ onAsk } = {}) {
  const root = document.createElement('div')
  root.className = 'book-page focus'
  root.hidden = true

  const body = document.createElement('div')
  body.className = 'focus-body'
  const note = document.createElement('p')
  note.className = 'focus-note'
  root.append(body, note)

  let data = null
  // Which section is open, as "file/index" -- open by name rather than by
  // position, so re-reading after a turn does not open a different section
  // because the minion added one above it.
  let open = null

  function section(group, part, index) {
    const id = `${group.file}#${part.title}`
    const box = document.createElement('div')
    box.className = 'focus-part' + (open === id ? ' focus-open' : '')

    const head = document.createElement('button')
    head.type = 'button'
    head.className = 'focus-head'
    head.setAttribute('aria-expanded', open === id ? 'true' : 'false')
    const caret = document.createElement('span')
    caret.className = 'focus-caret'
    caret.innerHTML = CARET
    const title = document.createElement('span')
    title.className = 'focus-title'
    title.textContent = part.title
    const count = document.createElement('span')
    count.className = 'focus-count'
    count.textContent = part.count
    head.append(caret, title, count)
    head.addEventListener('click', () => {
      open = open === id ? null : id
      draw()
    })
    box.append(head)

    if (open === id) {
      const list = document.createElement('div')
      list.className = 'focus-items'
      for (const item of part.items) {
        const line = document.createElement('div')
        line.className = 'focus-item'
        line.textContent = item.said
        list.append(line)
      }
      if (part.count > part.items.length) {
        const more = document.createElement('div')
        more.className = 'focus-more'
        more.textContent = t('focus.more', { n: part.count - part.items.length })
        list.append(more)
      }
      // The way to act on a section rather than only read it. It writes the
      // question and stops -- the same rule the calendar and the files tab
      // follow, because asking on their behalf is not the panel's to do.
      const ask = document.createElement('button')
      ask.type = 'button'
      ask.className = 'focus-ask'
      ask.textContent = t('focus.ask')
      ask.addEventListener('click', () =>
        onAsk?.(t('focus.ask-prompt', { part: part.title, group: group.title })))
      list.append(ask)
      box.append(list)
    }
    return box
  }

  function draw() {
    body.replaceChildren()
    const groups = data?.groups || []
    if (!groups.length) {
      const empty = document.createElement('p')
      empty.className = 'focus-empty'
      empty.textContent = t('focus.empty')
      body.append(empty)
      note.textContent = ''
      return
    }
    for (const group of groups) {
      const block = document.createElement('div')
      block.className = 'focus-group'
      const title = document.createElement('b')
      title.className = 'focus-file'
      title.textContent = group.title
      // No path on hover: no screen says how the machine is laid out.
      block.append(title)
      group.sections.forEach((part, index) => block.append(section(group, part, index)))
      body.append(block)
    }
    const parts = groups.reduce((n, g) => n + g.sections.length, 0)
    note.textContent = t('focus.note', { files: groups.length, parts })
  }

  return {
    el: root,
    fill(incoming) { data = incoming; draw() },
  }
}
