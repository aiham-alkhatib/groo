/* The empty page and the error, one shape for every page.

   A page with nothing in it shows a drawing that says so (a line drawing that draws itself), with the
   add button under it. An error has a shape of its own: a band on top of the page with "Try again", or
   a page of its own with a broken file when nothing could be read.

   One block, about 464px wide (Atlassian), a drawing for each page (the same drawing on every page loses
   its point, Carbon), a title that says what to do, one main button, and at most one quiet second way. No
   explaining line under the title. The drawing draws itself once, the first
   time that page is empty in this run (life from a change of state, not a loop), and stands still for
   anyone who asked the system for less motion. */
import { t } from './i18n.js'

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}

/* The drawings, 168 x 126. `ln` is a stroke (drawn in order of --k), `sf` a surface, `ac` the agent's colour,
   `dash` a stroke that does not draw itself, `bad` the error's colour. */
const DRAW = {
  files: `<rect class="sf ln" style="--k:0" x="46" y="20" width="56" height="70" rx="7" transform="rotate(-9 74 55)" pathLength="1"/>
    <rect class="sf ln" style="--k:1" x="62" y="24" width="56" height="70" rx="7" pathLength="1"/>
    <path class="ln" style="--k:2" d="M73 42h34M73 52h34M73 62h22" pathLength="1"/>
    <path class="ln" style="--k:3" d="M26 98h116l-12 20H38z" pathLength="1"/>
    <path class="ln ac" style="--k:4" d="M138 14v30m-9-9 9 9 9-9" pathLength="1"/>`,
  overview: `<path class="ln" style="--k:0" d="M24 106h120M24 106V22" pathLength="1"/>
    <rect class="sf ln" style="--k:1" x="36" y="74" width="16" height="32" rx="3" pathLength="1"/>
    <rect class="sf ln" style="--k:2" x="60" y="58" width="16" height="48" rx="3" pathLength="1"/>
    <rect class="sf ln" style="--k:3" x="84" y="80" width="16" height="26" rx="3" pathLength="1"/>
    <rect class="ln ac dash" x="108" y="44" width="16" height="62" rx="3"/>
    <rect class="sf ln ac" style="--k:4" x="114" y="8" width="30" height="36" rx="5" pathLength="1"/>
    <path class="ln ac" style="--k:5" d="M121 20h16M121 27h10M129 44v12" pathLength="1"/>`,
  calendar: `<rect class="sf ln" style="--k:0" x="30" y="20" width="104" height="86" rx="9" pathLength="1"/>
    <path class="ln" style="--k:1" d="M30 40h104M54 12v14M110 12v14" pathLength="1"/>
    <path class="ln" style="--k:2" d="M50 54h8M70 54h8M90 54h8M110 54h8M50 92h8M70 92h8" pathLength="1"/>
    <rect class="ln ac dash" x="88" y="84" width="34" height="14" rx="3"/>
    <path class="ln ac" style="--k:3" d="M40 72h86" pathLength="1"/>
    <circle class="acf" cx="40" cy="72" r="4"/>`,
  companies: `<rect class="sf ln" style="--k:0" x="28" y="34" width="44" height="72" rx="4" pathLength="1"/>
    <rect class="sf ln" style="--k:1" x="78" y="56" width="30" height="50" rx="4" pathLength="1"/>
    <path class="ln" style="--k:2" d="M38 48h8M54 48h8M38 62h8M54 62h8M38 76h8M54 76h8M88 70h10M88 82h10M20 106h96" pathLength="1"/>
    <path class="ln ac dash" d="M112 106c18 0 22-34 30-62"/>
    <path class="ln ac" style="--k:3" d="M142 46V16l16 7-16 7" pathLength="1"/>`,
  posts: `<path class="sf ln" style="--k:0" d="M34 26h84a6 6 0 0 1 6 6v46a6 6 0 0 1-6 6H62l-16 14V84H34a6 6 0 0 1-6-6V32a6 6 0 0 1 6-6z" pathLength="1"/>
    <path class="ln" style="--k:1" d="M42 44h56M42 56h64M42 68h38" pathLength="1"/>
    <path class="ln ac" style="--k:2" d="M128 30l18-18 8 8-18 18-11 3z" pathLength="1"/>`,
  pick: `<rect class="sf ln" style="--k:0" x="28" y="34" width="44" height="72" rx="4" pathLength="1"/>
    <rect class="sf ln" style="--k:1" x="78" y="56" width="30" height="50" rx="4" pathLength="1"/>
    <path class="ln" style="--k:2" d="M38 48h8M54 48h8M38 62h8M54 62h8M38 76h8M54 76h8M88 70h10M88 82h10M20 106h96" pathLength="1"/>
    <circle class="ln ac" style="--k:3" cx="128" cy="40" r="14" pathLength="1"/>
    <path class="ln ac" style="--k:4" d="M138 50l12 12" pathLength="1"/>`,
  // the training panel (fit.js): a bar with its plates, and the day's line under it
  fit: `<rect class="sf ln" style="--k:0" x="34" y="34" width="14" height="52" rx="4" pathLength="1"/>
    <rect class="sf ln" style="--k:1" x="120" y="34" width="14" height="52" rx="4" pathLength="1"/>
    <path class="ln" style="--k:2" d="M24 60h10M48 60h72M134 60h10" pathLength="1"/>
    <path class="ln" style="--k:3" d="M24 104h120" pathLength="1"/>
    <circle class="acf" cx="104" cy="104" r="4"/>
    <path class="ln ac" style="--k:4" d="M58 104c8-14 18-14 26 0s18 14 26 0" pathLength="1"/>`,
  // the browser on Work (browser.js): a window whose address is this computer, and a phone beside it
  web: `<rect class="sf ln" style="--k:0" x="18" y="22" width="102" height="78" rx="7" pathLength="1"/>
    <path class="ln" style="--k:1" d="M18 40h102M42 31h56" pathLength="1"/>
    <path class="ln ac" style="--k:2" d="M28 33l4-4 4 4v3h-8z" pathLength="1"/>
    <path class="ln" style="--k:3" d="M32 56h44M32 68h60M32 80h30" pathLength="1"/>
    <rect class="sf ln ac" style="--k:4" x="128" y="44" width="28" height="56" rx="6" pathLength="1"/>
    <path class="ln ac dash" d="M136 56h12M136 64h8"/>`,
  broken: `<path class="sf ln" style="--k:0" d="M44 16h46l20 20v66a4 4 0 0 1-4 4H44a4 4 0 0 1-4-4V20a4 4 0 0 1 4-4z" pathLength="1"/>
    <path class="ln" style="--k:1" d="M90 16v20h20M52 52h30M52 64h22" pathLength="1"/>
    <path class="ln bad" style="--k:2" d="M40 80l18-6 10 10 14-12 10 8 18-6" pathLength="1"/>`,
}

/* Each drawing draws itself the first time it shows in this run; a redraw of the same page keeps it still. */
const drawn = new Set()
export function art(kind) {
  const box = el('span', 'es-art')
  box.innerHTML = `<svg viewBox="0 0 168 126" aria-hidden="true" focusable="false">${DRAW[kind] || DRAW.files}</svg>`
  if (!drawn.has(kind)) { box.classList.add('draw'); drawn.add(kind) }
  return box
}

function iconSvg(path) {
  return `<svg class="es-i" viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`
}
const PLUS = 'M12 5v14M5 12h14'
const RETRY = 'M20 11a8 8 0 1 0-2.3 5.7 M20 4v7h-7'
const ALERT = 'M12 3l10 18H2z M12 10v5 M12 18v.5'

/* { art, title, go, onGo, alt, onAlt, plus } -- `go` is the main button, `alt` the quiet second way. */
export function emptyState({ kind = 'files', title, go, onGo, alt, onAlt, plus = true } = {}) {
  const box = el('div', 'es')
  box.append(art(kind), el('h2', 'es-title', title))
  const row = el('div', 'es-row')
  if (go) {
    const b = el('button', 'es-go')
    b.type = 'button'
    b.innerHTML = plus ? iconSvg(PLUS) : ''
    b.append(document.createTextNode(go))
    b.addEventListener('click', () => onGo?.())
    row.append(b)
  }
  if (alt) {
    const b = el('button', 'es-alt', alt)
    b.type = 'button'
    b.addEventListener('click', () => onAlt?.())
    row.append(b)
  }
  if (row.childElementCount) box.append(row)
  return box
}

/* Nothing could be read: the page of its own, with what happened, and "Try again". `details` hides the
   server's own words behind a press (NN/g: the code under "details"). */
export function errorPage({ title = t('state.error.title'), why = '', onRetry, details = '' } = {}) {
  const box = el('div', 'es es-error')
  box.setAttribute('role', 'alert')
  box.append(art('broken'), el('h2', 'es-title', title))
  if (why) box.append(el('p', 'es-why', why))
  const row = el('div', 'es-row')
  if (onRetry) {
    const b = el('button', 'es-go')
    b.type = 'button'
    b.innerHTML = iconSvg(RETRY)
    b.append(document.createTextNode(t('state.retry')))
    b.addEventListener('click', () => onRetry())
    row.append(b)
  }
  if (details) {
    const more = el('button', 'es-alt', t('state.details'))
    more.type = 'button'
    const said = el('pre', 'es-details', details)
    said.hidden = true
    more.addEventListener('click', () => { said.hidden = !said.hidden; more.setAttribute('aria-expanded', String(!said.hidden)) })
    more.setAttribute('aria-expanded', 'false')
    row.append(more)
    box.append(row, said)
    return box
  }
  if (row.childElementCount) box.append(row)
  return box
}

/* Something went wrong while the page still shows what it had: the band on top, with "Try again" when there
   is something to try, and a close. It drops in once; it never goes away by itself (Carbon: an error that
   matters stays until it is dealt with). */
export function errorBanner({ text, onRetry, onClose } = {}) {
  const band = el('div', 'es-band')
  band.setAttribute('role', 'alert')
  band.innerHTML = iconSvg(ALERT)
  band.append(el('span', 'es-band-text', text))
  const acts = el('span', 'es-band-acts')
  if (onRetry) {
    const b = el('button', 'es-band-b')
    b.type = 'button'
    b.innerHTML = iconSvg(RETRY)
    b.append(document.createTextNode(t('state.retry')))
    b.addEventListener('click', () => onRetry())
    acts.append(b)
  }
  const x = el('button', 'es-band-x')
  x.type = 'button'
  x.innerHTML = iconSvg('M7 7l10 10M17 7L7 17')
  x.title = t('state.close')
  x.setAttribute('aria-label', t('state.close'))
  x.addEventListener('click', () => { band.remove(); onClose?.() })
  acts.append(x)
  band.append(acts)
  return band
}
