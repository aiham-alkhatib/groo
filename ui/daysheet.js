/* One day, opened out.

   The calendar's own list is 380px wide and shows a line per entry, which is
   enough to see that a day has something and not enough to read it. So the
   day opens properly: bigger, over the whole page, with the
   entry in full and a way to change or drop it.

   WHAT IS ACTUALLY BEING EDITED

   The line in the file, as it is written there. Not a copy the panel keeps --
   the panel keeps nothing. So the box shows the markdown the user would see in
   Obsidian, and says which file and which line it came from, because a change
   here is a change to the minion's own notes and pretending otherwise would
   be the panel quietly rewriting someone else's writing.

   Every change is anchored on the server: it is refused unless the line is
   still exactly what the calendar read. And every change can be taken back. */

import { showWindow, hideWindow, isShown } from './windows.js'
import { t } from './i18n.js'

const MONTHS = [
  t('daysheet.month.1'), t('daysheet.month.2'), t('daysheet.month.3'), t('daysheet.month.4'),
  t('daysheet.month.5'), t('daysheet.month.6'), t('daysheet.month.7'), t('daysheet.month.8'),
  t('daysheet.month.9'), t('daysheet.month.10'), t('daysheet.month.11'), t('daysheet.month.12'),
]
const DAYS = [
  t('daysheet.day.mon'), t('daysheet.day.tue'), t('daysheet.day.wed'), t('daysheet.day.thu'),
  t('daysheet.day.fri'), t('daysheet.day.sat'), t('daysheet.day.sun'),
]

const said = (iso) => {
  const [y, m, d] = iso.split('-').map(Number)
  const when = new Date(y, m - 1, d)
  return t('daysheet.title.date', { weekday: DAYS[(when.getDay() + 6) % 7], day: d, month: MONTHS[m - 1], year: y })
}

export function makeDaySheet({ onEdit, onDelete, onUndo } = {}) {
  const veil = document.createElement('div')
  veil.className = 'sheet-veil win-veil'
  veil.hidden = true

  const box = document.createElement('div')
  box.className = 'sheet win-box'
  box.setAttribute('role', 'dialog')
  box.setAttribute('aria-modal', 'true')

  const head = document.createElement('div')
  head.className = 'sheet-head'
  const title = document.createElement('b')
  title.className = 'sheet-when'
  const shut = document.createElement('button')
  shut.type = 'button'
  shut.className = 'sheet-shut'
  shut.setAttribute('aria-label', t('daysheet.close'))
  shut.textContent = '×'
  head.append(title, shut)

  const list = document.createElement('div')
  list.className = 'sheet-list'
  box.append(head, list)
  veil.append(box)

  let day = null
  let entries = []

  function close() {
    hideWindow(veil)
    // Back to whatever was focused before, or the page loses its place.
    returnTo?.focus?.()
  }
  let returnTo = null

  shut.addEventListener('click', close)
  // The backdrop only, not a click that started inside the box and drifted out.
  veil.addEventListener('mousedown', (event) => { if (event.target === veil) close() })
  addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && isShown(veil)) { event.stopPropagation(); close() }
  })

  function row(entry) {
    const item = document.createElement('div')
    item.className = 'sheet-item' + (entry.kind === 'deadline' ? ' sheet-deadline' : '')

    const text = document.createElement('p')
    text.className = 'sheet-text'
    text.textContent = entry.title
    item.append(text)

    const from = document.createElement('span')
    from.className = 'sheet-from'
    // Where it came from, as a name the user gave it: no folder, no.md, no line
    // number.
    from.textContent = entry.file.replace(/\.md$/i, '')
    item.append(from)

    const act = document.createElement('div')
    act.className = 'sheet-act'
    const edit = document.createElement('button')
    edit.type = 'button'
    edit.className = 'sheet-btn'
    edit.textContent = t('daysheet.entry.edit')
    const drop = document.createElement('button')
    drop.type = 'button'
    drop.className = 'sheet-btn sheet-drop'
    drop.textContent = t('daysheet.entry.delete')
    act.append(edit, drop)
    item.append(act)

    edit.addEventListener('click', () => {
      act.hidden = true
      const field = document.createElement('textarea')
      field.className = 'sheet-field'
      // The line as it is in the file. Editing the pretty title instead would
      // mean the panel deciding how to write their markdown back for them.
      field.value = entry.raw || entry.title
      field.rows = 3
      const bar = document.createElement('div')
      bar.className = 'sheet-act'
      const save = document.createElement('button')
      save.type = 'button'
      save.className = 'sheet-btn sheet-save'
      save.textContent = t('daysheet.edit.save')
      const cancel = document.createElement('button')
      cancel.type = 'button'
      cancel.className = 'sheet-btn'
      cancel.textContent = t('daysheet.edit.cancel')
      bar.append(save, cancel)
      const hint = document.createElement('span')
      hint.className = 'sheet-hint'
      hint.textContent = t('daysheet.edit.hint')
      item.append(field, hint, bar)
      field.focus()
      field.setSelectionRange(field.value.length, field.value.length)

      cancel.addEventListener('click', () => {
        field.remove(); hint.remove(); bar.remove(); act.hidden = false
      })
      save.addEventListener('click', async () => {
        save.disabled = true
        await onEdit?.(entry, field.value, item)
      })
    })

    drop.addEventListener('click', () => {
      act.hidden = true
      const sure = document.createElement('div')
      sure.className = 'sheet-act'
      const yes = document.createElement('button')
      yes.type = 'button'
      yes.className = 'sheet-btn sheet-drop'
      yes.textContent = t('daysheet.delete.confirm')
      const no = document.createElement('button')
      no.type = 'button'
      no.className = 'sheet-btn'
      no.textContent = t('daysheet.delete.keep')
      const warn = document.createElement('span')
      warn.className = 'sheet-hint'
      warn.textContent = t('daysheet.delete.warning')
      sure.append(yes, no)
      item.append(warn, sure)
      no.addEventListener('click', () => { warn.remove(); sure.remove(); act.hidden = false })
      yes.addEventListener('click', async () => {
        yes.disabled = true
        await onDelete?.(entry, item)
      })
    })

    return item
  }

  return {
    el: veil,
    get open() { return isShown(veil) },
    get day() { return day },

    show(iso, items, from) {
      day = iso
      entries = items || []
      returnTo = from || null
      title.textContent = said(iso)
      list.replaceChildren(...entries.map(row))
      showWindow(veil)
      shut.focus()
    },

    /* What happened to one entry, said in its own row rather than somewhere
       else on screen. `token` turns the row into an offer to undo. */
    settled(item, message, token) {
      item.replaceChildren()
      item.className = 'sheet-item sheet-done'
      const line = document.createElement('p')
      line.className = 'sheet-text'
      line.textContent = message
      item.append(line)
      if (token) {
        const back = document.createElement('button')
        back.type = 'button'
        back.className = 'sheet-btn'
        back.textContent = t('daysheet.undo')
        back.addEventListener('click', async () => {
          back.disabled = true
          await onUndo?.(token, item)
        })
        item.append(back)
      }
    },

    failed(item, why) {
      const line = document.createElement('span')
      line.className = 'sheet-hint sheet-bad'
      line.textContent = why
      item.append(line)
      for (const button of item.querySelectorAll('button')) button.disabled = false
    },

    close,
  }
}
