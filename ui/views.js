import { t } from '/i18n.js'
/* What a step looks like when a line is not enough: the change an edit made, the file a write
   wrote, the task list the minion keeps.

   WHY: the panel is to match Claude Code and Codex --. Both show these three. The notebook showed a file's name and nothing of it.

   A view arrives from the server already bounded (tool_views.py): a file's NAME, never a path, and
   at most a few thousand characters of text. It is drawn with textContent only -- a file's contents
   are never HTML.

   The comparison is in diff.js, pure and tested; this file builds nodes. */

import { arabicNumber } from '/activity.js'
import { lineDiff, trimContext } from '/diff.js'

/* How many lines show before the card asks to be opened. */
export const SHOWN = 14

function el(tag, cls, text) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text != null) node.textContent = text
  return node
}

/* A head that opens and closes the body under it -- closed until the user presses it (). The
   head alone says what changed and how much; the lines are one press away. `note` goes with the
   body: a remark about lines the user cannot see is noise. */
function foldable(card, head, body, rows, note = null) {
  const parts = [body, ...(note ? [note] : [])]
  let more = null
  if (rows > SHOWN) {
    body.classList.add('view-cut')
    more = el('button', 'view-more', t('views.more', { n: arabicNumber(rows) }))
    more.type = 'button'
    more.addEventListener('click', () => {
      const cut = body.classList.toggle('view-cut')
      more.textContent = cut ? t('views.more', { n: arabicNumber(rows) }) : t('views.less')
    })
    parts.splice(1, 0, more)
  }
  for (const part of parts) part.hidden = true
  head.classList.add('view-toggle')
  head.setAttribute('role', 'button')
  head.tabIndex = 0
  head.setAttribute('aria-expanded', 'false')
  const toggle = () => {
    const open = parts[0].hidden
    for (const part of parts) part.hidden = !open
    head.setAttribute('aria-expanded', String(open))
  }
  head.addEventListener('click', toggle)
  head.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' && event.key !== ' ') return
    event.preventDefault()
    toggle()
  })
  card.append(head, ...parts)
  return card
}

function code(lines) {
  const body = el('div', 'view-code')
  body.dir = 'ltr'
  for (const line of lines) {
    const row = el('div', line.op === '+' ? 'd-add' : line.op === '-' ? 'd-del' : line.op === '…' ? 'd-gap' : 'd-ctx')
    row.dataset.op = line.op === '…' ? '' : line.op
    row.dir = 'auto'          // an Arabic line reads right to left, a line of code left to right
    row.textContent = line.op === '…' ? '⋯' : (line.text || ' ')
    body.append(row)
  }
  return body
}

function diffCard(view) {
  const lines = trimContext((view.hunks || []).flatMap((h, at) =>
    [...(at ? [{ op: '…', text: '' }] : []), ...lineDiff(h.old, h.new)]))
  const added = lines.filter((l) => l.op === '+').length
  const gone = lines.filter((l) => l.op === '-').length
  const card = el('div', 'note note-view note-diff')
  const head = el('div', 'view-head')
  head.append(el('span', 'view-verb', t('views.edited')), el('b', 'view-file', view.file || ''))
  if (added) head.append(el('span', 'view-add', `+${arabicNumber(added)}`))
  if (gone) head.append(el('span', 'view-del', `−${arabicNumber(gone)}`))
  foldable(card, head, code(lines), lines.length,
    view.cut ? el('div', 'view-note', t('views.diff-cut')) : null)
  return card
}

function writeCard(view) {
  const lines = String(view.text || '').split('\n').map((text) => ({ op: ' ', text }))
  const card = el('div', 'note note-view note-write')
  const head = el('div', 'view-head')
  head.append(el('span', 'view-verb', t('views.wrote')), el('b', 'view-file', view.file || ''),
    el('span', 'view-count', t('views.lines', { n: arabicNumber(view.lines || lines.length) })))
  foldable(card, head, code(lines), lines.length,
    view.cut ? el('div', 'view-note', t('views.file-cut')) : null)
  return card
}

const TASK_MARK = { completed: '✓', in_progress: '◐', pending: '○' }

function tasksCard(view) {
  const items = view.items || []
  const done = items.filter((t) => t.state === 'completed').length
  const card = el('div', 'note note-view note-tasks')
  const head = el('div', 'view-head')
  head.append(el('span', 'view-verb', t('views.tasks')), el('span', 'view-count', `${arabicNumber(done)}/${arabicNumber(items.length)}`))
  const list = el('ul', 'view-tasks')
  for (const task of items) {
    const row = el('li', `task task-${task.state}`)
    row.append(el('span', 'task-mark', TASK_MARK[task.state] || '○'), el('span', 'task-text', task.text))
    row.dir = 'auto'
    list.append(row)
  }
  card.append(head, list)
  return card
}

/* The card for an entry's view, or null when there is none to draw. */
export function viewCard(entry) {
  const view = entry?.view
  if (!view || typeof view !== 'object') return null
  const card = view.type === 'diff' ? diffCard(view)
    : view.type === 'write' ? writeCard(view)
      : view.type === 'tasks' ? tasksCard(view) : null
  if (card && entry.id) card.dataset.id = entry.id
  return card
}

/* A task list is one list that changes, not a new list each time it does -- the way Claude Code
   and Codex redraw theirs. Within one turn (after their last words) the newer replaces the older. */
export function placeTasks(card, host) {
  const rows = [...host.children]
  for (let at = rows.length - 1; at >= 0; at -= 1) {
    const row = rows[at]
    if (row.classList?.contains('note-you')) break
    if (row.classList?.contains('note-tasks')) { row.replaceWith(card); return true }
  }
  return false
}
