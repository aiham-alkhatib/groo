/* "Work": what the agent is doing, one step at a time, with what each step gave back.

   One stream. Every agent has it: every agent can run commands, and that is shown, not hidden.

   The steps are the conversation's own tool lines, so the page shows the same thing after a reload. A
   command's output and a fetched page's text ride on their line (hub.WORK_OUTPUT); a file it read shows
   only that it was read -- their file is not copied into the conversation. Live steps arrive as a
   document event that app.js forwards ('work-step').

   Everything goes in as text (textContent). */
import { emptyState } from './emptystate.js'
import { kindOf, step } from './activity.js'
import { lang, t } from './i18n.js'

const SHOWN_LINES = 14          // the end of a long output: a build's last lines say whether it worked
const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}
const ICON = {
  read: '<path d="M4 5.5h5v10H4zM11 5.5h5v10h-5z"/>',
  write: '<path d="M4 16h3l8.5-8.5-3-3L4 13z"/>',
  run: '<rect x="3" y="4" width="14" height="12" rx="2.5"/><path d="M6.5 8l2.5 2-2.5 2M10.5 12.5h3"/>',
  web: '<circle cx="10" cy="10" r="6.5"/><path d="M3.5 10h13M10 3.5c2 2 2 11 0 13M10 3.5c-2 2-2 11 0 13"/>',
  plan: '<path d="M5 6h10M5 10h10M5 14h6"/>',
}
const WEB = new Set(['WebFetch', 'WebSearch'])
const icon = (kind) => `<svg viewBox="0 0 20 20" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[kind] || ICON.run}</svg>`
const clock = (at) => {
  const d = new Date((Number(at) || Date.now() / 1000) * 1000)
  return d.toLocaleTimeString(lang === 'ar' ? 'ar' : 'en-GB', { hour: '2-digit', minute: '2-digit', numberingSystem: 'latn' })
}

export function workPage(api, who) {
  const wrap = el('div', 'wk')
  wrap.dataset.minion = who
  const say = el('p', 'wk-say')
  say.setAttribute('role', 'status')
  const col = el('ol', 'wk-col')
  wrap.append(say, col)
  const rows = new Map()          // note id -> its row, so a result finds where to land
  let request = 0

  function outBlock(row, out, ok) {
    row.querySelector('.wk-out')?.remove()
    row.classList.toggle('wk-bad', ok === false)
    row.classList.toggle('wk-done', ok !== undefined)
    if (!out) return
    const box = el('div', 'wk-out')
    const lines = out.split('\n')
    const pre = el('pre', 'wk-pre')
    pre.dir = 'ltr'
    const cut = lines.length > SHOWN_LINES
    pre.textContent = cut ? lines.slice(-SHOWN_LINES).join('\n') : out
    box.append(pre)
    if (cut) {
      const more = el('button', 'wk-more', t('work.more', { n: lines.length }))
      more.type = 'button'
      more.addEventListener('click', () => {
        const open = !box.classList.toggle('wk-open')
        pre.textContent = open ? lines.slice(-SHOWN_LINES).join('\n') : out
        more.textContent = open ? t('work.more', { n: lines.length }) : t('work.less')
      })
      box.append(more)
    }
    row.append(box)
  }

  function stepRow(note, { live = false } = {}) {
    const tool = String(note.tool || '')
    const kind = WEB.has(tool) ? 'web' : kindOf(tool)
    const row = el('li', `wk-row wk-${kind}`)
    if (live) row.classList.add('wk-live')
    const time = el('span', 'wk-t', clock(note.at))
    const mark = el('span', 'wk-k')
    mark.innerHTML = icon(kind)
    // Codex names a command by its item type; the words are a command's either way.
    const what = el('span', 'wk-what', step(tool === 'command_execution' ? 'Bash' : tool, note.text ?? note.detail))
    what.dir = 'auto'
    row.append(time, mark, what)
    if ('ok' in note || note.out) outBlock(row, note.out || '', note.ok !== false)
    if (note.id) rows.set(note.id, row)
    return row
  }

  function askedRow(note) {
    const row = el('li', 'wk-asked')
    const words = String(note.text || '').replace(/\s+/g, ' ').trim()
    const line = el('span', 'wk-asked-words', words.length > 140 ? `${words.slice(0, 139)}…` : words)
    line.dir = 'auto'
    row.append(el('span', 'wk-t', clock(note.at)), line)
    return row
  }

  function draw(notes) {
    rows.clear()
    col.replaceChildren()
    // A request opens its group only when something was done for it; talk alone is not work.
    let asked = null
    for (const note of notes) {
      if (note.who === 'you') asked = note
      else if (note.who === 'tool') {
        if (asked) { col.append(askedRow(asked)); asked = null }
        col.append(stepRow(note))
      }
    }
    if (!col.children.length) {
      col.replaceChildren()
      wrap.querySelector('.es')?.remove()
      wrap.append(emptyState({ kind: 'files', title: t('work.empty') }))
    } else {
      wrap.querySelector('.es')?.remove()
      col.lastElementChild?.scrollIntoView?.({ block: 'end' })
    }
  }

  async function load() {
    const mine = ++request
    try {
      const got = await api(`/api/notes?minion=${encodeURIComponent(who)}`)
      if (mine !== request) return
      say.textContent = ''
      draw(Array.isArray(got.notes) ? got.notes : [])
    } catch {
      if (mine === request) { say.textContent = t('work.load-failed'); say.classList.add('err') }
    }
  }

  function onStep(event) {
    const e = event.detail || {}
    if (!wrap.isConnected) { document.removeEventListener('work-step', onStep); return }
    if (e.minion !== who || !e.id) return
    if (e.type === 'tool-result') {
      const row = rows.get(e.id)
      if (row) { row.classList.remove('wk-live'); outBlock(row, e.out || '', e.ok !== false) }
      return
    }
    if (rows.has(e.id)) return
    wrap.querySelector('.es')?.remove()
    const row = stepRow({ id: e.id, tool: e.tool, text: e.detail, at: Date.now() / 1000 }, { live: true })
    col.append(row)
    row.scrollIntoView?.({ block: 'end', behavior: 'smooth' })
  }
  document.addEventListener('work-step', onStep)

  wrap.reload = load
  load()
  return wrap
}
