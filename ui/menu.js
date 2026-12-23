import { t } from './i18n.js'

/* A dropdown that belongs to this panel.

   The voice picker was a native <select>. The menu it
   opens has no design at all, in a way that cannot be fixed
   from CSS: the painted button is ours, but the list that drops out of it is
   drawn by Windows. It arrives in the system font, at the system size, in the
   system's idea of dark, next to a landscape made of amber dust.

   So the list is ours now too. Which means everything a <select> was giving
   away for free has to be paid for by hand, and the reason this file is longer
   than it looks like it should be:

     * the keyboard -- open on Enter, Space or a down arrow, move with the
       arrows, choose with Enter, leave with Escape and land back on the
       button you came from;
     * the roles -- a button that says it opens a listbox, a listbox that says
       which option is selected, so a screen reader is told the same thing the
       eye is;
     * closing -- on a click anywhere else, and on losing focus, because a menu
       that stays open behind you is worse than one that never opened.

   Built to be used twice: the voice here, the model in the same corner later.
   That is why it takes its items rather than knowing any. */

export function makeMenu({ label, items, value, onPick, icon, iconOnly = false }) {
  const root = document.createElement('div')
  root.className = 'menu'
  // Only the mark on the button; what is chosen is in
  // the tooltip and the accessible name, and the list itself is unchanged.
  if (icon && iconOnly) root.classList.add('icon-only')

  const trigger = document.createElement('button')
  trigger.type = 'button'
  trigger.className = 'menu-trigger'
  trigger.setAttribute('aria-haspopup', 'listbox')
  trigger.setAttribute('aria-expanded', 'false')
  trigger.setAttribute('aria-label', label)

  const shown = document.createElement('span')
  shown.className = 'menu-value'

  const arrow = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  arrow.setAttribute('viewBox', '0 0 12 12')
  arrow.setAttribute('class', 'menu-arrow')
  arrow.setAttribute('aria-hidden', 'true')
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path')
  path.setAttribute('d', 'M3 4.5 L6 7.5 L9 4.5')
  path.setAttribute('fill', 'none')
  path.setAttribute('stroke', 'currentColor')
  path.setAttribute('stroke-width', '1.4')
  path.setAttribute('stroke-linecap', 'round')
  path.setAttribute('stroke-linejoin', 'round')
  arrow.append(path)

  // A mark ahead of the value, for a picker whose value alone does not say what it picks ("high"
  // beside a model's name). Drawn by the caller; the name stays in aria-label and the tooltip.
  if (icon) {
    const mark = document.createElement('span')
    mark.className = 'menu-icon'
    mark.setAttribute('aria-hidden', 'true')
    mark.innerHTML = icon
    trigger.append(mark)
    trigger.title = label
  }
  trigger.append(shown, arrow)

  const panel = document.createElement('ul')
  panel.className = 'menu-panel'
  panel.setAttribute('role', 'listbox')
  panel.hidden = true

  let chosen = value
  let open = false

  function optionFor(item) {
    const li = document.createElement('li')
    li.className = 'menu-option'
    li.setAttribute('role', 'option')
    li.dataset.value = item.value
    li.tabIndex = -1

    const name = document.createElement('span')
    name.className = 'menu-name'
    name.textContent = item.label
    li.append(name)

    if (item.hint) {
      const hint = document.createElement('span')
      hint.className = 'menu-hint'
      hint.textContent = item.hint
      li.append(hint)
    }

    /* A row that is there to be seen and not chosen -- a model the account does not pay for yet
       (locked). The row stays in the list so
       the user knows it exists; the mark beside it is the one thing on the row that does something. */
    if (item.locked) {
      li.classList.add('menu-locked')
      li.setAttribute('aria-disabled', 'true')
      if (item.onInfo) {
        const why = document.createElement('button')
        why.type = 'button'
        why.className = 'menu-why'
        why.textContent = '!'
        why.tabIndex = -1
        why.setAttribute('aria-label', item.why || t('menu.locked-why'))
        why.title = item.why || t('menu.locked-why')
        why.addEventListener('click', (event) => { event.stopPropagation(); explain(item) })
        li.append(why)
      }
    }

    li.addEventListener('click', () => pick(item.value))
    return li
  }
  /* Enter on a locked row, or its mark: close the menu and hand the row to whoever explains it. */
  function explain(item) {
    show(false)
    item.onInfo?.(item)
  }
  let options = items.map(optionFor)
  panel.append(...options)
  root.append(trigger, panel)

  function paint() {
    const item = items.find((i) => i.value === chosen)
    // A row's `short` is what the closed button says, the list keeps the full name (the
    // full one wrapped to three lines above the box).
    shown.textContent = item ? (item.short || item.label) : (chosen || t('menu.unset'))
    if (icon && iconOnly) {
      const said = `${label} · ${item ? item.label : shown.textContent}`
      trigger.title = said
      trigger.setAttribute('aria-label', said)
    }
    for (const li of options) {
      li.setAttribute('aria-selected', String(li.dataset.value === chosen))
    }
  }

  function show(next) {
    open = next
    panel.hidden = !next
    trigger.setAttribute('aria-expanded', String(next))
    root.classList.toggle('open', next)
    if (next) {
      // Open upwards when the list would run past the box that scrolls or clips it (a settings page, the window).
      root.classList.remove('up')
      let box = root.parentElement
      while (box && !/(auto|scroll|hidden)/.test(getComputedStyle(box).overflowY)) box = box.parentElement
      const floor = Math.min(box ? box.getBoundingClientRect().bottom : innerHeight, innerHeight)
      const room = panel.getBoundingClientRect()
      if (room.bottom > floor && room.top - room.height - trigger.offsetHeight > 0) root.classList.add('up')
      // Land on the current choice, not the top of the list: arrowing from
      // where you are is the whole reason to open a menu with a keyboard.
      const here = options.find((li) => li.dataset.value === chosen) || options[0]
      here?.focus()
    }
  }

  function pick(next) {
    const item = items.find((i) => i.value === next)
    if (item?.locked) return explain(item)
    const changed = next !== chosen
    chosen = next
    paint()
    show(false)
    trigger.focus()
    if (changed) onPick?.(next)
  }

  function step(from, by) {
    const at = options.indexOf(from)
    const to = options[Math.min(options.length - 1, Math.max(0, at + by))]
    to?.focus()
  }

  trigger.addEventListener('click', () => show(!open))
  trigger.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      show(true)
    }
  })

  panel.addEventListener('keydown', (event) => {
    const on = document.activeElement
    if (event.key === 'Escape') {
      event.preventDefault()
      show(false)
      trigger.focus()
    } else if (event.key === 'ArrowDown') {
      event.preventDefault()
      step(on, 1)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      step(on, -1)
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      if (on?.dataset?.value) pick(on.dataset.value)
    }
  })

  // Anywhere else closes it. `pointerdown` rather than `click` so the menu is
  // gone before whatever you were reaching for happens.
  document.addEventListener('pointerdown', (event) => {
    if (open && !root.contains(event.target)) show(false)
  })

  // Tabbing out closes it too. `focusout` fires before the new focus lands,
  // hence the check on `relatedTarget`.
  root.addEventListener('focusout', (event) => {
    if (open && !root.contains(event.relatedTarget)) show(false)
  })

  paint()

  return {
    el: root,
    get value() { return chosen },
    set value(next) { chosen = next; paint() },
    setItems(next) {
      show(false)
      items = next
      options = items.map(optionFor)
      panel.replaceChildren(...options)
      paint()
    },
    /* Rename one row after the fact. The default model's row cannot be written
       until a session has opened and said what the default is, and rebuilding
       the menu to change four characters would drop the open state and the
       focus with it. */
    relabel(value, label) {
      const item = items.find((i) => i.value === value)
      const li = options[items.indexOf(item)]
      if (!item || !li || item.label === label) return
      item.label = label
      li.querySelector('.menu-name').textContent = label
      paint()
    },
  }
}
