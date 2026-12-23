/* The browser on Work: the page the agent is building, at a computer's size and a phone's.

   A preview with both sizes side by side and a pulse when a file changes. Pages on this computer
   only; a page off it is a card that asks, and opens in their own browser if the user says so.

   "On this computer" is held in three places, not one: pageAddress() below decides what the address bar
   loads; the panel's own policy (server.py, frame-src) lets the frames load nothing else, so a link
   inside the page to a site outside cannot open in them either; and the frames run sandboxed, with no
   popups and no way to move the panel itself. The page is another origin, so it cannot read the panel.

   What it cannot see: where the page went inside itself (another origin's address is not readable), so
   the bar shows the last address loaded from here, and Back walks those. */
import { emptyState } from './emptystate.js'
import { t } from './i18n.js'

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}
const ICON = {
  back: '<path d="M12 5l-5 5 5 5M7 10h9"/>',
  reload: '<path d="M15.5 9A6 6 0 1 0 14 14.2M15.5 4.5V9H11"/>',
  desk: '<rect x="3" y="4.5" width="14" height="9.5" rx="1.5"/><path d="M7.5 17h5M10 14v3"/>',
  phone: '<rect x="6.5" y="3" width="7" height="14" rx="2"/><path d="M9.3 14.5h1.4"/>',
  out: '<path d="M11 4h5v5M16 4l-7 7M14 12v3.5a.5.5 0 0 1-.5.5h-9a.5.5 0 0 1-.5-.5v-9a.5.5 0 0 1 .5-.5H8"/>',
  house: '<path d="M4 9.5L10 4l6 5.5V16H4z"/><path d="M8.5 16v-4h3v4"/>',
  web: '<circle cx="10" cy="10" r="6.5"/><path d="M3.5 10h13M10 3.5c2 2 2 11 0 13M10 3.5c-2 2-2 11 0 13"/>',
}
const svg = (k) => `<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[k]}</svg>`
function iconButton(kind, label) {
  const b = el('button', `br-i br-${kind}`)
  b.type = 'button'
  b.innerHTML = svg(kind)
  b.setAttribute('aria-label', label)
  b.title = label
  return b
}

/* The hosts that are this computer. Must match the panel's frame-src (server.py); a host here that the
   policy does not list would load a blank frame. No [::1]: a policy cannot name an IPv6 address. */
const LOCAL_HOST = /^(localhost|127\.0\.0\.1|[a-z0-9-]+\.localhost)$/i
const WRITES = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit'])
const SANDBOX = 'allow-scripts allow-same-origin allow-forms allow-modals'

/* What the address bar was given, as a page to load: { url, host, local }, or null when it is not an
   address, or is this panel itself (which will not show inside a frame). "5173" is localhost:5173. */
export function pageAddress(text, own = globalThis.location?.origin) {
  let s = String(text ?? '').trim()
  if (!s) return null
  if (/^\d{2,5}$/.test(s)) s = `localhost:${s}`
  const bare = !/^[a-z][a-z0-9+.-]*:\/\//i.test(s)
  let u
  try { u = new URL(bare ? `http://${s}` : s) } catch { return null }
  if (!/^https?:$/.test(u.protocol) || u.username || u.password || !u.hostname) return null
  const local = LOCAL_HOST.test(u.hostname)
  if (bare && !local) u.protocol = 'https:'           // a dev server speaks http; a site outside, https
  if (own && u.origin === own) return null
  return { url: u.href, host: u.host, local }
}

/* The servers this conversation started, from what its commands printed ("Local: http://localhost:5173/"):
   one per host, the newest first. */
const PRINTED = /\bhttps?:\/\/(?:localhost|127\.0\.0\.1|[a-z0-9-]+\.localhost)(?::\d{2,5})?(?:\/[^\s'"<>()[\]]*)?/gi
export function serversIn(notes, own = globalThis.location?.origin) {
  const seen = new Map()
  for (const note of [...notes].reverse()) {
    for (const hit of String(note?.out || '').match(PRINTED) || []) {
      const page = pageAddress(hit.replace(/[.,;:]+$/, ''), own)
      if (page?.local && !seen.has(page.host)) seen.set(page.host, page)
    }
  }
  return [...seen.values()]
}

const KEY = (who) => `groo.browser.${who}`
function recall(who) {
  try { return JSON.parse(localStorage.getItem(KEY(who)) || '{}') || {} } catch { return {} }
}
function keep(who, state) {
  try { localStorage.setItem(KEY(who), JSON.stringify(state)) } catch { /* a private window: not kept */ }
}

export function browserPage(api, who) {
  const wrap = el('div', 'br')
  wrap.dataset.minion = who
  const was = recall(who)
  const sizes = { big: was.big !== false, ph: was.ph !== false }
  let page = null
  let servers = []
  const past = []
  const writes = new Map()          // a file step's id -> its file, until its result says it was written

  const tabs = el('div', 'br-tabs')
  const bar = el('div', 'br-addr')
  const back = iconButton('back', t('browser.back'))
  const reload = iconButton('reload', t('browser.reload'))
  const form = el('form', 'br-url')
  const mark = el('span', 'br-mark')
  const input = el('input')
  input.type = 'text'
  input.spellcheck = false
  input.autocomplete = 'off'
  input.dir = 'ltr'
  input.placeholder = 'localhost:5173'
  input.setAttribute('aria-label', t('browser.address'))
  form.append(mark, input)
  const sizeSeg = el('div', 'br-size')
  const big = iconButton('desk', t('browser.desktop'))
  const ph = iconButton('phone', t('browser.phone'))
  sizeSeg.append(big, ph)
  const outside = iconButton('out', t('browser.outside'))
  bar.append(back, reload, form, sizeSeg, outside)
  const say = el('p', 'br-say')
  say.setAttribute('role', 'status')
  const view = el('div', 'br-view')
  wrap.append(tabs, bar, say, view)

  function frame(cls) {
    const box = el('div', `br-frame ${cls}`)
    const f = el('iframe')
    f.setAttribute('sandbox', SANDBOX)
    f.setAttribute('referrerpolicy', 'no-referrer')
    f.setAttribute('allow', '')
    box.append(f)
    return box
  }
  const frames = { big: frame('big'), ph: frame('ph') }
  const pulse = el('span', 'br-pulse')
  pulse.hidden = true

  function paintSizes() {
    big.setAttribute('aria-pressed', String(sizes.big))
    ph.setAttribute('aria-pressed', String(sizes.ph))
    frames.big.hidden = !sizes.big
    frames.ph.hidden = !sizes.ph
    view.classList.toggle('br-both', sizes.big && sizes.ph)
  }

  function paintTabs() {
    tabs.replaceChildren(...servers.map((s) => {
      const b = el('button', 'br-tab')
      b.type = 'button'
      b.dir = 'ltr'
      b.innerHTML = svg('house')
      b.append(el('span', null, s.host))
      b.classList.toggle('on', page?.host === s.host)
      b.addEventListener('click', () => go(s))
      return b
    }))
    tabs.hidden = !servers.length
  }

  function paintBar() {
    input.value = page ? page.url.replace(/^https?:\/\//, '').replace(/\/$/, ''): ''
    mark.innerHTML = page ? svg(page.local ? 'house' : 'web') : ''
    mark.title = page?.local ? t('browser.here') : ''
    back.disabled = !past.length
    reload.disabled = !page?.local
    outside.disabled = !page
  }

  function show() {
    say.textContent = ''
    if (!page) {
      view.replaceChildren(emptyState({ kind: 'web', title: t('browser.empty'), plus: false }))
    } else if (!page.local) {
      // Off this computer: nothing loads here. The card is the question; the button is their yes.
      const card = el('div', 'br-off')
      card.append(el('h2', 'br-off-title', t('browser.off-title')), Object.assign(el('p', 'br-off-host', page.url), { dir: 'ltr' }))
      const yes = el('button', 'br-off-go', t('browser.outside'))
      yes.type = 'button'
      yes.addEventListener('click', openOutside)
      card.append(yes)
      view.replaceChildren(card)
    } else {
      for (const box of Object.values(frames)) box.firstChild.src = page.url
      frames.big.firstChild.title = frames.ph.firstChild.title = page.host
      view.replaceChildren(frames.big, frames.ph, pulse)
      paintSizes()
    }
    paintTabs()
    paintBar()
    keep(who, { url: page?.local ? page.url : '', big: sizes.big, ph: sizes.ph })
  }

  function go(next, { remember = true } = {}) {
    if (!next) { say.textContent = t('browser.bad'); return }
    if (remember && page && page.url !== next.url) past.push(page)
    page = next
    show()
  }

  function openOutside() {
    if (page) window.open(page.url, '_blank', 'noopener,noreferrer')
  }

  function changed(file) {
    if (!page?.local) return
    for (const box of Object.values(frames)) if (!box.hidden) box.firstChild.src = page.url
    pulse.textContent = t('browser.changed', { file: String(file || '').split(/[\\/]/).pop() })
    pulse.hidden = false
    pulse.classList.remove('br-pulse-on')
    void pulse.offsetWidth
    pulse.classList.add('br-pulse-on')
    clearTimeout(changed.timer)
    changed.timer = setTimeout(() => { pulse.hidden = true }, 2600)
  }

  form.addEventListener('submit', (e) => { e.preventDefault(); go(pageAddress(input.value)) })
  back.addEventListener('click', () => { if (past.length) go(past.pop(), { remember: false }) })
  reload.addEventListener('click', () => { if (page?.local) show() })
  outside.addEventListener('click', openOutside)
  for (const [key, b] of [['big', big], ['ph', ph]]) {
    b.addEventListener('click', () => {
      const other = key === 'big' ? 'ph' : 'big'
      if (sizes[key] && !sizes[other]) return          // one size stays on
      sizes[key] = !sizes[key]
      paintSizes()
      keep(who, { url: page?.local ? page.url : '', big: sizes.big, ph: sizes.ph })
    })
  }

  function found(list) {
    const known = new Set(servers.map((s) => s.host))
    servers = [...list.filter((s) => !known.has(s.host)), ...servers]
    if (!page && servers.length) go(servers[0], { remember: false })
    else paintTabs()
  }

  function onStep(event) {
    const e = event.detail || {}
    if (!wrap.isConnected) { document.removeEventListener('work-step', onStep); return }
    if (e.minion !== who || !e.id) return
    if (e.type === 'activity' && WRITES.has(e.tool)) { writes.set(e.id, e.detail); return }
    if (e.type !== 'tool-result') return
    if (writes.has(e.id)) {
      const file = writes.get(e.id)
      writes.delete(e.id)
      if (e.ok !== false) changed(file)
    }
    if (e.out) found(serversIn([{ out: e.out }]))
  }
  document.addEventListener('work-step', onStep)

  async function load() {
    try {
      const got = await api(`/api/notes?minion=${encodeURIComponent(who)}`)
      found(serversIn(Array.isArray(got.notes) ? got.notes : []))
    } catch { /* no servers listed; the address bar still works */ }
  }

  const start = was.url ? pageAddress(was.url) : null
  if (start?.local) go(start, { remember: false })
  else show()
  wrap.reload = load
  load()
  return wrap
}
