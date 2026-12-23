/* A row of controls that never wraps:. What does not fit goes into one dropdown that sits where the row's left-hand group
   starts; what fits stays where it was. Used by the composer under the notebook and by every
   conversation of the split view, which also keeps a few controls in the dropdown for good (`pinned`).

   THE WIDTHS. A control's width is read while it is in the row and remembered, so deciding what
   leaves never moves anything to measure it. The row is only rearranged when the answer changes --
   rearranging on every check would wake the observers that asked for the check.

   THE DROPDOWN. Each control keeps its own element and its own behaviour; it is only moved, into a
   line of the list with its name beside it (the control's own aria-label). A picker opened from
   inside the list opens its own list upwards, as it does in the row. */
import { t } from './i18n.js'

const DOTS = '<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><g fill="currentColor">' +
  '<circle cx="3.5" cy="8" r="1.3"/><circle cx="8" cy="8" r="1.3"/><circle cx="12.5" cy="8" r="1.3"/></g></svg>'

const nameOf = (item) => {
  if (item.getAttribute('aria-label')) return item.getAttribute('aria-label')
  const own = item.matches('button') ? item : item.querySelector('.menu-trigger, button')
  return own?.getAttribute('aria-label') || own?.title || item.title || ''
}

/** `row` the flex row · `before` where the goes (it stays in front of it) · `movable` the ones
 * that may leave, the first to leave first · `pinned` the ones that always live in the list ·
 * `watch` ones that stay in the row but come and go (a button shown only mid-turn). */
export function makeOverflow({ row, before = null, movable = [], pinned = [], watch = [] }) {
  const root = document.createElement('div')
  root.className = 'more'
  const button = document.createElement('button')
  button.type = 'button'
  button.className = 'composer-btn more-btn'
  button.setAttribute('aria-haspopup', 'true')
  button.setAttribute('aria-expanded', 'false')
  button.setAttribute('aria-label', t('overflow.more'))
  button.title = t('overflow.more')
  button.innerHTML = DOTS
  const list = document.createElement('div')
  list.className = 'more-list'
  list.hidden = true
  root.append(button, list)
  if (before && before.parentNode === row) row.insertBefore(root, before)
  else row.append(root)

  // The row as it was built: where a control goes back to.
  const order = [...row.children]
  const widths = new Map()
  const lines = new Map()          // control -> its line in the list
  const out = new Set()

  function lineFor(item) {
    let line = lines.get(item)
    if (!line) {
      line = document.createElement('div')
      line.className = 'more-line'
      const name = document.createElement('span')
      name.className = 'more-name'
      line.append(name)
      lines.set(item, line)
    }
    line.firstChild.textContent = nameOf(item)
    return line
  }
  function toList(item) {
    const line = lineFor(item)
    line.append(item)
    list.append(line)
  }
  function toRow(item) {
    lines.get(item)?.remove()
    const at = order.indexOf(item)
    const next = order.slice(at + 1).find((el) => el.parentNode === row)
    row.insertBefore(item, next || null)
  }
  for (const item of pinned) toList(item)

  const shows = (item) => !item.hidden
  const grows = (el) => Number.parseFloat(getComputedStyle(el).flexGrow) > 0

  function check() {
    if (!row.isConnected || !row.clientWidth) return
    const gap = Number.parseFloat(getComputedStyle(row).columnGap) || 0
    for (const el of row.children) if (el !== root && shows(el) && !grows(el) && el.offsetWidth) widths.set(el, el.offsetWidth)
    const w = (el) => (widths.get(el) ?? 90) + gap
    // Everything in the row as if nothing had left, less the flexible gap.
    let total = 0
    for (const el of order) {
      if (el === root || !shows(el) || grows(el)) continue
      if (el.parentNode !== row && !movable.includes(el)) continue
      total += w(el)
    }
    const needsButton = () => pinned.some(shows) || [...want].some(shows)
    const want = new Set()
    const moreWidth = (button.offsetWidth || 32) + gap
    let withButton = total + (pinned.some(shows) ? moreWidth : 0)
    for (const item of movable) {
      if (withButton <= row.clientWidth) break
      if (!shows(item)) continue
      if (!needsButton()) withButton += moreWidth
      want.add(item)
      withButton -= w(item)
    }
    const same = want.size === out.size && [...want].every((i) => out.has(i))
    if (!same) {
      closeList()
      for (const item of movable) {
        if (want.has(item) && !out.has(item)) toList(item)
        else if (!want.has(item) && out.has(item)) toRow(item)
      }
      out.clear()
      for (const item of want) out.add(item)
    }
    // Names can change with the language; a line whose control is hidden is hidden with it.
    for (const [item, line] of lines) {
      if (line.parentNode !== list) continue
      line.firstChild.textContent = nameOf(item)
      line.hidden = !shows(item)
    }
    root.hidden = !needsButton()
  }

  function openList(next) {
    list.hidden = !next
    button.setAttribute('aria-expanded', String(next))
    root.classList.toggle('open', next)
    // Kept inside whatever would cut it: in a narrow pane the list, hung from its button's far edge,
    // ran out past the pane's side and lost the start of every line.
    list.style.transform = ''
    if (!next) return
    let box = { left: 0, right: window.innerWidth }
    for (let up = root.parentElement; up && up !== document.body; up = up.parentElement) {
      if (getComputedStyle(up).overflowX !== 'visible') { box = up.getBoundingClientRect(); break }
    }
    const at = list.getBoundingClientRect()
    if (!at.width) return            // not drawn (its button is away): nothing to keep in
    const shift = Math.max(0, box.left + 8 - at.left) - Math.max(0, at.right - (box.right - 8))
    if (shift) list.style.transform = `translateX(${Math.round(shift)}px)`
  }
  const closeList = () => openList(false)
  button.addEventListener('click', () => openList(list.hidden))
  // A choice made inside it closes it; a picker's own button only opens that picker.
  list.addEventListener('click', (event) => {
    if (event.target.closest('.menu-option') || (event.target.closest('button') && !event.target.closest('.menu-trigger, .menu-why'))) {
      setTimeout(closeList, 0)
    }
  })
  document.addEventListener('pointerdown', (event) => { if (!root.contains(event.target)) closeList() })
  root.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !list.hidden && !event.target.closest('.menu.open')) { closeList(); button.focus() }
  })

  let queued = false
  const soon = () => {
    if (queued) return
    queued = true
    // A timer and not a frame: the same in a window on screen, and it still runs in one that is not.
    setTimeout(() => { queued = false; check() }, 16)
  }
  const sizes = new ResizeObserver(soon)
  sizes.observe(row)
  // A picker that appears, disappears or says something longer changes what fits.
  const changes = new MutationObserver(soon)
  for (const item of [...movable, ...pinned, ...watch]) {
    changes.observe(item, { attributes: true, attributeFilter: ['hidden'], childList: true, subtree: true, characterData: true })
  }
  soon()
  return { el: root, check: soon, close: closeList }
}
