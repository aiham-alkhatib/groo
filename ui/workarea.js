/* The Work page's views: the steps (work.js), the terminal (terminal.js), the browser
   (browser.js) and the board (board.js), one switch between them, as on the tools lab.

   Each view is made the first time it is shown and then kept, so going back to the browser keeps its
   page loaded. The switch remembers the last view per agent, in this browser only. */
import { boardView } from './board.js'
import { browserPage } from './browser.js'
import { t } from './i18n.js'
import { terminalView } from './terminal.js'
import { workPage } from './work.js'

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}
const ICON = {
  steps: '<path d="M5 6h10M5 10h10M5 14h6"/>',
  term: '<rect x="3" y="4" width="14" height="12" rx="2.5"/><path d="M6.5 8l2.5 2-2.5 2M10.5 12.5h3"/>',
  browser: '<circle cx="10" cy="10" r="6.5"/><path d="M3.5 10h13M10 3.5c2 2 2 11 0 13M10 3.5c-2 2-2 11 0 13"/>',
  board: '<path d="M4 16V9M8.5 16V5M13 16v-5M17 16V7"/>',
}
const VIEWS = ['steps', 'term', 'browser', 'board']
const KEY = (who) => `groo.work-view.${who}`

/* The terminal view holds the steps beside it (t2): the one steps view moves into its slot and back. */
export function workArea(api, who, { name = '', cwd = '', Terminal = null } = {}) {   // Terminal: a test's stand-in
  const wrap = el('div', 'wa')
  wrap.dataset.minion = who
  const seg = el('div', 'wa-seg')
  seg.setAttribute('role', 'tablist')
  const body = el('div', 'wa-body')
  wrap.append(seg, body)
  const made = {}
  const make = { steps: () => workPage(api, who), term: () => terminalView(api, who, { name, cwd, Terminal }),
                 browser: () => browserPage(api, who), board: () => boardView(api, who) }
  const buttons = {}

  function show(view) {
    if (!made[view]) { made[view] = make[view](); body.append(made[view]) }
    if (view === 'term' && !made.steps) made.steps = make.steps()
    if (made.steps) {
      if (view === 'term') made.term.stepsHolder.append(made.steps)
      else if (made.steps.parentNode !== body) body.append(made.steps)
    }
    for (const v of VIEWS) {
      if (made[v]) made[v].hidden = v !== view && !(v === 'steps' && view === 'term')
      buttons[v].setAttribute('aria-selected', String(v === view))
      buttons[v].classList.toggle('on', v === view)
    }
    made[view].opened?.()                    // the terminal starts its first shell, the board reads again
    try { localStorage.setItem(KEY(who), view) } catch { /* not kept */ }
  }

  for (const v of VIEWS) {
    const b = el('button', 'wa-tab')
    b.type = 'button'
    b.setAttribute('role', 'tab')
    b.innerHTML = `<svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[v]}</svg>`
    b.append(el('span', null, t(`work.view.${v}`)))
    b.addEventListener('click', () => show(v))
    buttons[v] = b
    seg.append(b)
  }

  let first = 'steps'
  try { first = VIEWS.includes(localStorage.getItem(KEY(who))) ? localStorage.getItem(KEY(who)) : 'steps' } catch { /* steps */ }
  show(first)
  wrap.reload = () => { for (const v of VIEWS) made[v]?.reload?.() }
  return wrap
}
