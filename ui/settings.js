/* The settings page.

   Two halves, on purpose:

   makePreferences -- what the server holds, and what the user picked that the server has not taken
   yet. It never writes on their behalf: a save that fails keeps their choice as a draft, a 409
   re-reads the file and says there is a conflict, and sending the draft again is their click.
   The one write it makes by itself is the move of the old browser-only choices, and only
   when the server says nothing was ever saved (appearance_saved: false) -- with the revision
   it just read, once, and no retry.

   makeSettings -- the page. Sections are a list: a new one is an entry, not a rebuild.

   What it will not claim: that a CLI is logged in because it is installed. Logged in is asked of
   the CLI itself (`claude auth status`, `codex login status`, through /api/accounts), and the one
   sign-in here is a button that runs the CLI's OWN login: the provider's page
   opens in their browser and the user signs in there. No keys, nothing typed here reaches a provider.

   Whether a model may be picked, and why not, is the model menu's job -- the lock and
   the mark beside it (model_list.locked, creditsheet.js). */

import { showWindow, hideWindow, isShown } from './windows.js'
import { confirmIn, explainIn } from './ask.js'
import { rtl, t, lang } from './i18n.js'
import { copyText } from './copy.js'

export const APPEARANCE_KEYS = ['look', 'background', 'inside']

export function makePreferences({ get, post }) {
  let snapshot = null
  let minion = null
  const draft = { appearance: {} }
  let conflict = false

  async function load(who = minion) {
    minion = who
    snapshot = await get(who)
    return snapshot
  }

  function pending() {
    const changes = {}
    for (const section of Object.keys(draft)) {
      if (Object.keys(draft[section]).length) changes[section] = { ...draft[section] }
    }
    return changes
  }

  async function send(changes) {
    if (!snapshot) await load()
    try {
      const saved = await post({ minion, revision: snapshot.revision, changes })
      snapshot = saved
      for (const [section, patch] of Object.entries(changes)) {
        for (const key of Object.keys(patch)) {
          if (draft[section][key] === patch[key]) delete draft[section][key]
        }
      }
      conflict = false
      return { ok: true, snapshot }
    } catch (error) {
      if (error.status === 409) {
        conflict = true
        // Read what is there now, so the page can show both. The draft stays; nothing is re-sent.
        try { await load() } catch { /* the conflict still stands; the old snapshot is shown */ }
      }
      return { ok: false, conflict: error.status === 409, error, snapshot }
    }
  }

  return {
    get snapshot() { return snapshot },
    get revision() { return snapshot?.revision || null },
    get conflict() { return conflict },
    get draft() { return pending() },
    load,
    /* One choice. Kept as a draft until the server has it. */
    save(section, key, value) {
      draft[section][key] = value
      return send({ [section]: { [key]: value } })
    },
    /* Their click after a failure or a conflict: everything still in the draft, on the revision
       read last. */
    retry() {
      const changes = pending()
      if (!Object.keys(changes).length) return Promise.resolve({ ok: true, snapshot })
      return send(changes)
    },
    /* Keep what the server has; forget the draft. */
    discard() {
      draft.appearance = {}
      conflict = false
      return snapshot
    },
    /* The browser-only choices of before, moved once. `local` holds only keys that were really
       stored in this browser. Returns whether a move was attempted. */
    async migrate(local) {
      if (!snapshot || snapshot.appearance_saved !== false) return false
      const patch = {}
      for (const key of APPEARANCE_KEYS) {
        if (typeof local[key] === 'string' && local[key] && local[key] !== snapshot.appearance[key]) patch[key] = local[key]
      }
      if (!Object.keys(patch).length) return false
      try {
        snapshot = await post({ minion, revision: snapshot.revision, changes: { appearance: patch } })
      } catch { /* no retry, no draft: the browser keeps its own copy and nothing is lost */ }
      return true
    },
  }
}

/* ---- the page ------------------------------------------------------------------------

   Rebuilt 14.09.

   A settings window, not a list: sections down the side, one open at a time, and every
   option written the same way -- its name, one line on what it changes, the control, and
   a small mark beside it when the server has taken it. The shape is the one people already
   know from system settings, which is the point: nothing here should need learning.

   What it still will not claim: "logged in" from "installed" -- the Accounts section asks the CLI. */

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text != null) node.textContent = text
  return node
}

// Line icons, 20px, stroked with the text colour. Drawn here so the page loads nothing.
const ICONS = {
  look: 'M10 3.2a6.8 6.8 0 1 0 0 13.6c.9 0 1.4-.6 1.4-1.3 0-.9-.8-1.2-.8-2 0-.8.6-1.3 1.4-1.3h1.7a3.2 3.2 0 0 0 3.1-3.2C16.8 5.6 13.8 3.2 10 3.2zM6.4 9.2h.01M8.4 6.4h.01M11.8 6.2h.01M14 8.6h.01',
  voice: 'M10 3.5a2.4 2.4 0 0 0-2.4 2.4v3.8a2.4 2.4 0 0 0 4.8 0V5.9A2.4 2.4 0 0 0 10 3.5zM5.2 9.4a4.8 4.8 0 0 0 9.6 0M10 14.2v2.6',
  minion: 'M10 15.8a5.8 5.8 0 1 0 0-11.6 5.8 5.8 0 0 0 0 11.6zM7.4 9.2a2.8 2.8 0 0 1 2.6-2.2',
  accounts: 'M10 10.2a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM4.4 16.4a5.6 5.6 0 0 1 11.2 0',
  // a bookmark: what the agent keeps about them
  memory: 'M6.2 3.6h7.6a1.2 1.2 0 0 1 1.2 1.2v11.6L10 13.2l-5 3.2V4.8a1.2 1.2 0 0 1 1.2-1.2z',
  // two sheets: copy (the error report)
  copy: 'M7.4 7.4V5.2a1.2 1.2 0 0 1 1.2-1.2h6.2a1.2 1.2 0 0 1 1.2 1.2v6.2a1.2 1.2 0 0 1-1.2 1.2h-2.2M5.2 7.4h6.2a1.2 1.2 0 0 1 1.2 1.2v6.2a1.2 1.2 0 0 1-1.2 1.2H5.2A1.2 1.2 0 0 1 4 14.8V8.6a1.2 1.2 0 0 1 1.2-1.2z',
  // a globe: the panel's language
  language: 'M10 16.6a6.6 6.6 0 1 0 0-13.2 6.6 6.6 0 0 0 0 13.2zM3.6 10h12.8M10 3.4c1.8 1.8 2.7 4 2.7 6.6s-.9 4.8-2.7 6.6M10 3.4C8.2 5.2 7.3 7.4 7.3 10s.9 4.8 2.7 6.6',
  about: 'M10 16.6a6.6 6.6 0 1 0 0-13.2 6.6 6.6 0 0 0 0 13.2zM10 9.2v4M10 6.6h.01',
  login: 'M11.8 4.4h2.6a1.2 1.2 0 0 1 1.2 1.2v8.8a1.2 1.2 0 0 1-1.2 1.2h-2.6M8.2 13.2 11.4 10 8.2 6.8M11.4 10H4.4',
  logout: 'M8.2 4.4H5.6a1.2 1.2 0 0 0-1.2 1.2v8.8a1.2 1.2 0 0 0 1.2 1.2h2.6M12.4 13.2 15.6 10l-3.2-3.2M15.6 10H8.6',
  signin: 'M11.6 4.4h4v4M15.6 4.4l-6 6M8.4 5.4H5.6a1.2 1.2 0 0 0-1.2 1.2v7.8a1.2 1.2 0 0 0 1.2 1.2h7.8a1.2 1.2 0 0 0 1.2-1.2v-2.8',
  cancel: 'M6.2 6.2l7.6 7.6M13.8 6.2l-7.6 7.6',
  // the agents' folder, changed after first run
  folder: 'M3.4 6.4a1.2 1.2 0 0 1 1.2-1.2h3.1l1.4 1.6h6.3a1.2 1.2 0 0 1 1.2 1.2v6.4a1.2 1.2 0 0 1-1.2 1.2H4.6a1.2 1.2 0 0 1-1.2-1.2z',
  // the user's own key for a voice service: a key, and a bin to remove it
  key: 'M7 16a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM9.1 10.9l6.5-6.5M13.4 6.6l1.8 1.8M11.6 8.4l1.4 1.4',
  remove: 'M5 6.4h10M8.2 6.4V4.8h3.6v1.6M6.4 6.4l.6 9h6l.6-9',
  // another account: a person, and two arrows swapping
  other: 'M8 9.6a2.6 2.6 0 1 0 0-5.2 2.6 2.6 0 0 0 0 5.2zM3.4 15.6a4.6 4.6 0 0 1 7.6-3.4M13.2 10.8h3.6M15.2 9.2l1.6 1.6-1.6 1.6M16.8 15.2h-3.6M14.8 13.6l-1.6 1.6 1.6 1.6',
  // bringing things over from another program: a tray, and an arrow coming down into it
  bring: 'M10 3.6v8.2M6.8 8.6l3.2 3.2 3.2-3.2M4 12.6v2.2a1.2 1.2 0 0 0 1.2 1.2h9.6a1.2 1.2 0 0 0 1.2-1.2v-2.2',
}
function icon(name, size = 18) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', '0 0 20 20')
  svg.setAttribute('width', String(size))
  svg.setAttribute('height', String(size))
  svg.setAttribute('aria-hidden', 'true')
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path')
  path.setAttribute('d', ICONS[name])
  path.setAttribute('fill', 'none')
  path.setAttribute('stroke', 'currentColor')
  path.setAttribute('stroke-width', '1.4')
  path.setAttribute('stroke-linecap', 'round')
  path.setAttribute('stroke-linejoin', 'round')
  svg.append(path)
  return svg
}
/* Each account row's logo. The makers' own
   marks, not drawn by us: path data from Simple Icons (CC0), filled, 24px grid. Codex signs in with
   a ChatGPT account, so its row carries the OpenAI mark. */
const BRANDS = {
  claude: 'm4.7144 15.9555 4.7174-2.6471.079-.2307-.079-.1275h-.2307l-.7893-.0486-2.6956-.0729-2.3375-.0971-2.2646-.1214-.5707-.1215-.5343-.7042.0546-.3522.4797-.3218.686.0608 1.5179.1032 2.2767.1578 1.6514.0972 2.4468.255h.3886l.0546-.1579-.1336-.0971-.1032-.0972L6.973 9.8356l-2.55-1.6879-1.3356-.9714-.7225-.4918-.3643-.4614-.1578-1.0078.6557-.7225.8803.0607.2246.0607.8925.686 1.9064 1.4754 2.4893 1.8336.3643.3035.1457-.1032.0182-.0728-.164-.2733-1.3539-2.4467-1.445-2.4893-.6435-1.032-.17-.6194c-.0607-.255-.1032-.4674-.1032-.7285L6.287.1335 6.6997 0l.9957.1336.419.3642.6192 1.4147 1.0018 2.2282 1.5543 3.0296.4553.8985.2429.8318.091.255h.1579v-.1457l.1275-1.706.2368-2.0947.2307-2.6957.0789-.7589.3764-.9107.7468-.4918.5828.2793.4797.686-.0668.4433-.2853 1.8517-.5586 2.9021-.3643 1.9429h.2125l.2429-.2429.9835-1.3053 1.6514-2.0643.7286-.8196.85-.9046.5464-.4311h1.0321l.759 1.1293-.34 1.1657-1.0625 1.3478-.8804 1.1414-1.2628 1.7-.7893 1.36.0729.1093.1882-.0183 2.8535-.607 1.5421-.2794 1.8396-.3157.8318.3886.091.3946-.3278.8075-1.967.4857-2.3072.4614-3.4364.8136-.0425.0304.0486.0607 1.5482.1457.6618.0364h1.621l3.0175.2247.7892.522.4736.6376-.079.4857-1.2142.6193-1.6393-.3886-3.825-.9107-1.3113-.3279h-.1822v.1093l1.0929 1.0686 2.0035 1.8092 2.5075 2.3314.1275.5768-.3218.4554-.34-.0486-2.2039-1.6575-.85-.7468-1.9246-1.621h-.1275v.17l.4432.6496 2.3436 3.5214.1214 1.0807-.17.3521-.6071.2125-.6679-.1214-1.3721-1.9246L14.38 17.959l-1.1414-1.9428-.1397.079-.674 7.2552-.3156.3703-.7286.2793-.6071-.4614-.3218-.7468.3218-1.4753.3886-1.9246.3157-1.53.2853-1.9004.17-.6314-.0121-.0425-.1397.0182-1.4328 1.9672-2.1796 2.9446-1.7243 1.8456-.4128.164-.7164-.3704.0667-.6618.4008-.5889 2.386-3.0357 1.4389-1.882.929-1.0868-.0062-.1579h-.0546l-6.3385 4.1164-1.1293.1457-.4857-.4554.0608-.7467.2307-.2429 1.9064-1.3114Z',
  codex: 'M22.2819 9.8211a5.9847 5.9847 0 0 0-.5157-4.9108 6.0462 6.0462 0 0 0-6.5098-2.9A6.0651 6.0651 0 0 0 4.9807 4.1818a5.9847 5.9847 0 0 0-3.9977 2.9 6.0462 6.0462 0 0 0 .7427 7.0966 5.98 5.98 0 0 0 .511 4.9107 6.051 6.051 0 0 0 6.5146 2.9001A5.9847 5.9847 0 0 0 13.2599 24a6.0557 6.0557 0 0 0 5.7718-4.2058 5.9894 5.9894 0 0 0 3.9977-2.9001 6.0557 6.0557 0 0 0-.7475-7.0729zm-9.022 12.6081a4.4755 4.4755 0 0 1-2.8764-1.0408l.1419-.0804 4.7783-2.7582a.7948.7948 0 0 0 .3927-.6813v-6.7369l2.02 1.1686a.071.071 0 0 1 .038.052v5.5826a4.504 4.504 0 0 1-4.4945 4.4944zm-9.6607-4.1254a4.4708 4.4708 0 0 1-.5346-3.0137l.142.0852 4.783 2.7582a.7712.7712 0 0 0 .7806 0l5.8428-3.3685v2.3324a.0804.0804 0 0 1-.0332.0615L9.74 19.9502a4.4992 4.4992 0 0 1-6.1408-1.6464zM2.3408 7.8956a4.485 4.485 0 0 1 2.3655-1.9728V11.6a.7664.7664 0 0 0 .3879.6765l5.8144 3.3543-2.0201 1.1685a.0757.0757 0 0 1-.071 0l-4.8303-2.7865A4.504 4.504 0 0 1 2.3408 7.872zm16.5963 3.8558L13.1038 8.364 15.1192 7.2a.0757.0757 0 0 1 .071 0l4.8303 2.7913a4.4944 4.4944 0 0 1-.6765 8.1042v-5.6772a.79.79 0 0 0-.407-.667zm2.0107-3.0231l-.142-.0852-4.7735-2.7818a.7759.7759 0 0 0-.7854 0L9.409 9.2297V6.8974a.0662.0662 0 0 1 .0284-.0615l4.8303-2.7866a4.4992 4.4992 0 0 1 6.6802 4.66zM8.3065 12.863l-2.02-1.1638a.0804.0804 0 0 1-.038-.0567V6.0742a4.4992 4.4992 0 0 1 7.3757-3.4537l-.142.0805L8.704 5.459a.7948.7948 0 0 0-.3927.6813zm1.0976-2.3654l2.602-1.4998 2.6069 1.4998v2.9994l-2.5974 1.4997-2.6067-1.4997Z',
}
function brand(engine, size = 16) {
  if (!BRANDS[engine]) return null
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('width', String(size))
  svg.setAttribute('height', String(size))
  svg.setAttribute('aria-hidden', 'true')
  svg.setAttribute('class', 'settings-account-logo')
  svg.dataset.brand = engine
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path')
  path.setAttribute('d', BRANDS[engine])
  path.setAttribute('fill', 'currentColor')
  svg.append(path)
  return svg
}

/* The voice services a user's own key can be kept for (keystore.SERVICES). Their names are the
   makers' and are the same in every language. */
const KEY_SERVICES = [['gemini', 'Gemini'], ['openai', 'OpenAI']]

/* Which scene a menu belongs to; the rest belong to both. */
const SCENE_OF = { background: 'glass', inside: 'glass', shape: 'dust', opening: 'dust', thinking: 'dust', theme: 'dust' }

// Behind the of a row, in full (help.*); a row its name explains has none (rule).
const DESCRIPTIONS = {
  scene: t('help.look.scene'),
  inside: t('help.look.inside'),
  opening: t('help.look.opening'),
  thinking: t('help.look.thinking'),
}

export function makeSettings({ prefs, makeMenu, lists, labels, onApply, onError, onPowers, parts = {}, account = null, keys = null, home = null, hermes = null, language = null, updates = null, errors = null, developer = null, memory = null }) {
  const veil = el('div', 'sheet-veil settings-veil win-veil')
  veil.hidden = true
  const box = el('div', 'settings win-box')
  box.setAttribute('role', 'dialog')
  box.setAttribute('aria-modal', 'true')
  box.setAttribute('aria-labelledby', 'settings-title')

  const top = el('header', 'settings-top')
  const heading = el('div', 'settings-titles')
  const title = el('h2', 'settings-title', t('settings.title'))
  title.id = 'settings-title'
  heading.append(title)
  const shut = el('button', 'settings-close', '×')
  shut.type = 'button'
  shut.setAttribute('aria-label', t('settings.close-aria'))
  top.append(heading, shut)

  const frame = el('div', 'settings-frame')
  const nav = el('nav', 'settings-nav')
  nav.setAttribute('role', 'tablist')
  nav.setAttribute('aria-orientation', 'vertical')
  nav.setAttribute('aria-label', t('settings.nav-aria'))
  const main = el('div', 'settings-main')
  frame.append(nav, main)

  const foot = el('footer', 'settings-foot')
  const sync = el('span', 'settings-sync')
  sync.setAttribute('role', 'status')
  const reload = el('button', 'settings-link', t('settings.reload'))
  reload.type = 'button'
  foot.append(sync, reload)

  box.append(top, frame, foot)
  veil.append(box)

  let returnTo = null
  let minionNow = null
  function close() { hideWindow(veil); returnTo?.focus?.() }
  shut.addEventListener('click', close)
  veil.addEventListener('mousedown', (event) => { if (event.target === veil) close() })
  addEventListener('keydown', (event) => {
    if (!isShown(veil)) return
    // A menu inside takes its own Escape first (and marks it handled): one key closes one thing.
    if (event.key === 'Escape' && !event.defaultPrevented) { event.stopPropagation(); close(); return }
    // Keep Tab inside the window while it is open.
    if (event.key === 'Tab') {
      const focusable = [...box.querySelectorAll('button, input, [tabindex="0"]')]
        .filter((n) => !n.disabled && n.offsetParent !== null)
      if (!focusable.length) return
      const first = focusable[0], last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
    }
  })

  /* ---- building blocks ---- */
  const panes = []
  function pane(id, label, lead) {
    const tab = el('button', 'settings-tab')
    tab.type = 'button'
    tab.id = `settings-tab-${id}`
    tab.setAttribute('role', 'tab')
    tab.setAttribute('aria-controls', `settings-pane-${id}`)
    tab.append(icon(id), el('span', null, label))
    const panel = el('section', 'settings-pane')
    panel.id = `settings-pane-${id}`
    panel.setAttribute('role', 'tabpanel')
    panel.setAttribute('aria-labelledby', tab.id)
    panel.hidden = true
    const head = el('div', 'settings-pane-head')
    const h = el('h3', 'settings-pane-title', label)
    head.append(h)
    if (lead) head.append(el('p', 'settings-pane-lead', lead))
    panel.append(head)
    nav.append(tab)
    main.append(panel)
    const entry = { id, tab, panel, title: h }
    tab.addEventListener('click', () => select(id))
    panes.push(entry)
    return entry
  }
  function select(id, focus = false) {
    if (id === 'accounts') readAccounts()
    if (id === 'voice') readKeys()
    if (id === 'memory' && memory) fillMemory()
    for (const p of panes) {
      const on = p.id === id
      p.tab.setAttribute('aria-selected', String(on))
      p.tab.tabIndex = on ? 0 : -1
      p.panel.hidden = !on
      if (on && focus) p.tab.focus()
    }
    current = id
    main.scrollTop = 0
  }
  let current = 'look'
  nav.addEventListener('keydown', (event) => {
    if (!['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const visible = panes.filter((p) => !p.tab.hidden)
    let at = visible.findIndex((p) => p.id === current)
    if (event.key === 'Home') at = 0
    else if (event.key === 'End') at = visible.length - 1
    else at = (at + (['ArrowDown', rtl ? 'ArrowLeft' : 'ArrowRight'].includes(event.key) ? 1 : -1) + visible.length) % visible.length
    select(visible[at].id, true)
  })

  function group(panel, heading) {
    const wrap = el('div', 'settings-group')
    if (heading) panel.append(el('h4', 'settings-group-title', heading))
    panel.append(wrap)
    return wrap
  }
  /* One option: its name, and the control on the other side. No line under the name (rule): what needs explaining sits behind a beside it and opens on a press. `desc` stays
     for state a row reports (an account, a folder), filled in later by whoever owns the row. */
  function row(into, name, help, control) {
    const line = el('div', 'settings-row')
    const text = el('div', 'settings-row-text')
    const label = el('span', 'settings-row-name', name)
    text.append(label)
    if (help) {
      const ask = el('button', 'settings-help', '?')
      ask.type = 'button'
      ask.setAttribute('aria-label', t('settings.help', { name }))
      ask.setAttribute('aria-haspopup', 'dialog')
      ask.setAttribute('aria-expanded', 'false')
      ask.addEventListener('click', () => explainIn(name, help, ask))   // a small window, over the settings
      label.append(ask)
    }
    const desc = el('span', 'settings-row-desc', '')
    label.after(desc)               // empty, it does not show (.settings-row-desc:empty)
    const side = el('div', 'settings-row-control')
    const mark = el('span', 'settings-mark')
    mark.setAttribute('aria-live', 'polite')
    if (control) side.append(control)
    side.append(mark)
    line.append(text, side)
    into.append(line)
    return { line, label, desc, side, mark }
  }
  function badge(text, tone) {
    const b = el('span', `settings-badge ${tone || ''}`.trim(), text)
    return b
  }
  function callout(panel, text, tone) {
    const c = el('p', `settings-callout ${tone || ''}`.trim(), text)
    panel.append(c)
    return c
  }
  // The status under a pane: what went wrong and the buttons that fix it.
  function statusLine(panel) {
    const line = el('div', 'settings-status')
    line.setAttribute('role', 'status')
    panel.append(line)
    return (text, actions = [], tone = '') => {
      line.replaceChildren()
      line.className = `settings-status ${tone}`.trim()
      if (!text) return
      line.append(el('span', null, text))
      for (const [label, act] of actions) {
        const b = el('button', 'settings-button', label)
        b.type = 'button'
        b.onclick = act
        line.append(b)
      }
    }
  }
  const markTimers = new WeakMap()
  function flash(mark, text, tone) {
    mark.textContent = text
    mark.className = `settings-mark on ${tone || ''}`.trim()
    clearTimeout(markTimers.get(mark))
    if (tone !== 'busy') markTimers.set(mark, setTimeout(() => { mark.className = 'settings-mark' }, 2200))
  }

  async function report(result, say, mark) {
    if (result.ok) { say(''); if (mark) flash(mark, t('settings.mark.saved'), 'ok'); stamp(); return }
    if (mark) flash(mark, t('settings.mark.unsaved'), 'bad')
    if (result.conflict) {
      const now = prefs.snapshot
      const mine = prefs.draft
      // What changed elsewhere and is not in their draft comes on screen now; their draft stays shown.
      refresh()
      for (const key of APPEARANCE_KEYS) if (!(key in (mine.appearance || {}))) onApply(key, now?.appearance?.[key], { play: false })
      const lines = Object.entries(mine).flatMap(([sec, patch]) => Object.entries(patch).map(([key, value]) => {
        const held = now?.[sec]?.[key]
        return t('settings.conflict.line', { name: labels.name(sec, key), saved: labels.value(sec, key, held), mine: labels.value(sec, key, value) })
      }))
      say(t('settings.conflict.message', { lines: lines.join(' · ') }), [
        [t('settings.conflict.save-mine'), async () => { say(t('settings.saving'), [], 'busy'); report(await prefs.retry(), say, mark) }],
        [t('settings.conflict.keep-saved'), () => { prefs.discard(); refresh(); applyAll(); say(t('settings.conflict.kept-saved')) }],
      ], 'warn')
      return
    }
    const reason = result.error?.status ? result.error.message : t('settings.error.unreachable')
    say(t('settings.error.not-saved', { reason }), [
      [t('settings.error.save-again'), async () => { say(t('settings.saving'), [], 'busy'); report(await prefs.retry(), say, mark) }],
    ], 'bad')
  }

  /* ---- 1. the look ---- */
  const look = pane('look', t('settings.look.title'))
  const lookGroup = group(look.panel)
  const menus = {}
  const lookMarks = {}
  const lookRows = {}
  /* Picked, not yet saved: the look changes on, all at once, with no reload.
     Each scene shows only its own menus -- the dust scene's four mean nothing under the glass ball. */
  const picked = {}
  const savedLook = (key) => prefs.draft.appearance?.[key] ?? prefs.snapshot?.appearance?.[key]
  const sceneNow = () => picked.scene ?? savedLook('scene') ?? 'glass'
  for (const key of APPEARANCE_KEYS) {
    const menu = makeMenu({
      label: labels.name('appearance', key),
      items: lists[key],
      value: null,
      onPick: (value) => {
        if (value === savedLook(key)) { delete picked[key]; lookMarks[key].className = 'settings-mark' }
        else picked[key] = value
        sayLook('')
        paintLook()
      },
    })
    menus[key] = menu
    const made = row(lookGroup, labels.name('appearance', key), DESCRIPTIONS[key], menu.el)
    lookMarks[key] = made.mark
    lookRows[key] = made
  }
  const lookBar = el('div', 'settings-savebar')
  const lookSave = el('button', 'settings-button settings-primary', t('settings.look.save'))
  lookSave.type = 'button'
  const lookUndo = el('button', 'settings-button', t('settings.look.undo'))
  lookUndo.type = 'button'
  const lookHint = el('span', 'settings-savebar-hint')
  lookBar.append(lookHint, lookUndo, lookSave)
  look.panel.append(lookBar)
  const sayLook = statusLine(look.panel)

  function paintLook() {
    const glass = sceneNow() === 'glass'
    for (const key of APPEARANCE_KEYS) {
      const own = SCENE_OF[key]
      lookRows[key].line.hidden = Boolean(own) && own !== (glass ? 'glass' : 'dust')
      if (key in picked) { lookMarks[key].textContent = t('settings.mark.unsaved'); lookMarks[key].className = 'settings-mark on warn' }
    }
    const count = Object.keys(picked).length
    lookSave.disabled = !count
    lookUndo.hidden = !count
    lookHint.textContent = count ? t('settings.look.pending', { changes: count === 1 ? t('settings.look.pending-one') : t('settings.look.pending-many', { count }) }) : ''
  }
  lookUndo.addEventListener('click', () => {
    for (const key of Object.keys(picked)) {
      delete picked[key]
      menus[key].value = savedLook(key)
      lookMarks[key].className = 'settings-mark'
    }
    paintLook()
  })
  lookSave.addEventListener('click', async () => {
    const keys = Object.keys(picked)
    if (!keys.length) return
    lookSave.disabled = true
    // The scene first, so the background and inside land on the scene that will show them.
    keys.sort((a, b) => (a === 'scene' ? -1 : b === 'scene' ? 1 : 0))
    sayLook(t('settings.look.applying'), [], 'busy')
    let failed = false
    for (const key of keys) {
      const value = picked[key]
      onApply(key, value, { play: true })
      flash(lookMarks[key], t('settings.saving'), 'busy')
      const result = await prefs.save('appearance', key, value)
      if (result.ok) { delete picked[key]; flash(lookMarks[key], t('settings.mark.saved'), 'ok'); stamp() }
      else { failed = true; report(result, sayLook, lookMarks[key]); break }
    }
    if (!failed) sayLook(keys.some((k) => k === 'background' || k === 'inside' || k === 'scene')
      ? t('settings.look.applied-first') : t('settings.look.applied'))
    paintLook()
  })

  /* ---- 1½. the language ----
     Every language there is a book for, each in its own name, so a reader lost in the wrong one still
     finds theirs. The page's words and direction are set when it is served, so a switch is saved first and
     then the page loads again -- nothing flips half-way. A book short of keys says how much it has. */
  const langPane = language ? pane('language', t('settings.language.title')) : null
  if (langPane) {
    const langGroup = group(langPane.panel)
    const sayLang = statusLine(langPane.panel)
    let langNow = null
    const langMenu = makeMenu({
      label: t('settings.language.name'),
      items: [],
      value: null,
      onPick: (value) => {
        langSave.disabled = !value || value === langNow
        sayLang(langSave.disabled ? '' : t('settings.language.pending'))
      },
    })
    const langRow = row(langGroup, t('settings.language.name'), t('help.settings.language'), langMenu.el)
    const langBar = el('div', 'settings-savebar')
    const langSave = el('button', 'settings-button settings-primary', t('settings.language.switch'))
    langSave.type = 'button'
    langSave.disabled = true
    langBar.append(langSave)
    langPane.panel.append(langBar)
    langPane.read = async () => {
      try {
        const known = await language.read()
        langNow = known.current
        langMenu.setItems((known.languages || []).map((l) => ({
          value: l.code,
          label: l.covers < 100 ? `${l.name} · ${l.covers}%` : l.name,
        })))
        langMenu.value = langNow
      } catch { sayLang(t('settings.language.read-failed'), [], 'bad') }
    }
    langSave.addEventListener('click', async () => {
      const code = langMenu.value
      if (!code || code === langNow) return
      langSave.disabled = true
      flash(langRow.mark, t('settings.saving'), 'busy')
      try {
        await language.choose(code)
        sayLang(t('settings.language.reloading'), [], 'busy')
        language.reload()
      } catch {
        langSave.disabled = false
        flash(langRow.mark, '', '')
        sayLang(t('settings.language.save-failed'), [], 'bad')
      }
    })
  }

  /* ---- 2. the voice ---- */
  const voice = pane('voice', t('settings.voice.title'))
  const voiceGroup = group(voice.panel)
  const backend = parts.voice?.querySelector('#backend')
  const meter = parts.voice?.querySelector('#meter')
  if (backend) row(voiceGroup, t('settings.voice.service.name'), t('help.settings.voice-service'), backend)
  if (meter) row(voiceGroup, t('settings.voice.quota.name'), t('help.settings.voice-quota'), meter)

  /* The user's own keys: one row a service. The page learns only whether a key is
     kept; a key typed here goes to the server once and the field is emptied before the answer
     comes back. Same quiet line and outline buttons as the accounts, and removing is red. */
  const keysGroup = keys ? group(voice.panel, t('settings.keys.title')) : null
  if (keys) callout(voice.panel, t('settings.keys.note'), 'info')
  let keysHeld = null
  let keyEditing = ''
  let keyRefused = ''
  async function readKeys() {
    if (!keys) return
    try { keysHeld = (await keys.read())?.held || null } catch { keysHeld = null }
    paintKeys()
  }
  function paintKeys() {
    keysGroup.replaceChildren()
    for (const [service, name] of KEY_SERVICES) keyRow(service, name)
  }
  function keyRow(service, name) {
    const side = el('div', 'settings-account-actions')
    const r = row(keysGroup, name, '', side)
    r.line.classList.add('settings-key')
    const say = (text, state) => {
      r.line.dataset.state = state
      r.desc.textContent = text
      if (!r.desc.isConnected) r.label.after(r.desc)
    }
    const wordButton = (iconName, words, extra = '') => {
      const b = el('button', `settings-account-btn ${extra}`.trim())
      b.type = 'button'
      b.append(icon(iconName, 15), el('span', null, words))
      side.append(b)
      return b
    }
    const iconButton = (iconName, tip) => {
      const b = el('button', 'settings-icon-btn')
      b.type = 'button'
      b.title = tip
      b.setAttribute('aria-label', tip)
      b.append(icon(iconName, 15))
      side.append(b)
      return b
    }
    const edit = () => { keyEditing = service; keyRefused = ''; paintKeys() }
    if (keyEditing === service) {
      const input = el('input', 'settings-key-input')
      input.type = 'password'
      input.autocomplete = 'off'
      input.spellcheck = false
      input.setAttribute('aria-label', t('settings.keys.input-aria', { name }))
      side.append(input)
      const save = wordButton('key', t('settings.keys.save'))
      const cancel = iconButton('cancel', t('settings.keys.cancel'))
      const send = async () => {
        const value = input.value
        input.value = ''
        if (!value.trim()) { input.focus(); return }
        save.disabled = true
        try {
          keysHeld = (await keys.save(service, value))?.held || keysHeld
          keyEditing = ''
          keyRefused = ''
        } catch (error) {
          keyRefused = error?.status === 400 ? t('settings.keys.refused') : t('settings.keys.failed')
        }
        paintKeys()
      }
      save.addEventListener('click', send)
      input.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') { event.preventDefault(); send() }
        if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); keyEditing = ''; keyRefused = ''; paintKeys() }
      })
      cancel.addEventListener('click', () => { keyEditing = ''; keyRefused = ''; paintKeys() })
      say(keyRefused || t('settings.keys.paste'), keyRefused ? 'bad' : 'wait')
      queueMicrotask(() => input.focus())
      return
    }
    if (!keysHeld) { say(t('settings.keys.unknown'), 'out'); return }
    if (keysHeld[service]) {
      say(t('settings.keys.held'), 'in')
      iconButton('key', t('settings.keys.replace')).addEventListener('click', edit)
      wordButton('remove', t('settings.keys.forget'), 'out').addEventListener('click', async () => {
        const said = t('settings.keys.forget-confirm', { name })
        if (!await confirmIn(veil, said, t('settings.keys.forget-yes'), { noLabel: t('settings.keys.forget-no'), danger: true })) return
        try { keysHeld = (await keys.forget(service))?.held || keysHeld } catch { onError?.(t('settings.keys.failed')) }
        paintKeys()
      })
    } else {
      say(t('settings.keys.none'), 'out')
      wordButton('key', t('settings.keys.add')).addEventListener('click', edit)
    }
  }

  /* ---- 3. this minion ---- */
  const minion = pane('minion', t('settings.minion.title'))
  const minionGroup = group(minion.panel)
  /* Permissions live here. They were in the outer menu for a few hours, beside
     Plugins and Files, and that is the wrong shelf: what one minion may do is a setting of that
     minion, not a page of the program. The window itself is ui/powers.js, opened through app.js
     because this file does not talk to the server. */
  const powersOpen = el('button', 'settings-button', t('settings.minion.edit.open'))
  powersOpen.type = 'button'
  powersOpen.addEventListener('click', () => { if (minionNow) onPowers?.(minionNow) })
  const powersRow = row(minionGroup, t('settings.minion.edit.name'),
    t('help.settings.agent-edit'), powersOpen)
  if (!onPowers) powersRow.line.hidden = true
  const driverRow = row(minionGroup, t('settings.minion.driver.name'), t('help.settings.agent-tool'), parts.driver || null)
  const driverNone = el('span', 'settings-value')
  driverRow.side.prepend(driverNone)
  const modelValue = el('span', 'settings-value')
  row(minionGroup, t('settings.minion.model.name'), t('help.settings.agent-model'), modelValue)
  const earRow = parts.tongue ? row(minionGroup, t('settings.minion.ear.name'), '', parts.tongue) : null
  if (parts.compact) row(minionGroup, t('settings.minion.compact.name'),
    t('help.settings.agent-compact'),
    parts.compact)

  /* ---- 4. accounts ---- */
  const accounts = pane('accounts', t('settings.accounts.title'))
  const accountsGroup = group(accounts.panel)
  callout(accounts.panel,
    t('settings.accounts.note'), 'info')

  /* Each engine's login, asked of the engine (/api/accounts). While a login runs the section asks
     again every two seconds, and only while the window is open. */
  let accountView = {}
  let accountTimer = null
  async function readAccounts() {
    if (!account) return
    clearTimeout(accountTimer)
    try { accountView = await account.read() || {} } catch { /* shown as unknown */ }
    refresh()
    const running = Object.values(accountView).some((a) => a?.login?.running)
    // "stale": the server showed what it knew and is asking the CLI again -- read once more shortly.
    const stale = Object.values(accountView).some((a) => a?.stale)
    // every second while a login runs: a look then asks no CLI (the server reads the new state itself
    // when the login ends), so the row flips as soon as it is known (it was 2 s)
    if ((running || stale) && isShown(veil)) accountTimer = setTimeout(readAccounts, running ? 1000 : 1200)
  }
  async function startLogin(engine, action = 'login') {
    try { await account.login(engine, action) } catch (error) { onError?.(error.message || t('settings.accounts.login-failed')) }
    readAccounts()
  }
  /* One engine's row (logout always red): the maker's logo before the name, the state as a quiet line under it, and
     outline buttons in the panel's own style. No coloured badges: three of them
     side by side read as a traffic light. No state dot either: the line under the name and the button already say it. */
  function accountRow(p) {
    const side = el('div', 'settings-account-actions')
    const r = row(accountsGroup, p.label || p.id, '', side)
    const logo = brand(p.id, 22)
    if (logo) r.label.prepend(logo)
    r.line.classList.add('settings-account')
    const say = (text, state) => {
      r.line.dataset.state = state
      r.desc.textContent = text
      if (!r.desc.isConnected) r.label.after(r.desc)
    }
    const action = (name, words, extra = '') => {
      const b = el('button', `settings-account-btn ${extra}`.trim())
      b.type = 'button'
      const word = el('span', null, words)
      b.append(icon(name, 15), word)
      side.append(b)
      return { b, word }
    }
    // a secondary act is an icon with its words as a tip (the project's rule)
    const iconAction = (name, tip, press) => {
      const b = el('button', 'settings-icon-btn')
      b.type = 'button'
      b.title = tip
      b.setAttribute('aria-label', tip)
      b.append(icon(name, 15))
      b.addEventListener('click', press)
      side.append(b)
      return b
    }
    // Another account without logging out on the provider's site first: the page in a private window,
    // which carries no account, so it asks who.
    const OTHER = t('settings.accounts.other')
    if (!p.installed) { say(t('settings.accounts.not-installed'), 'out'); return }
    const a = accountView[p.id]
    if (!account || !a) { say(account ? t('settings.accounts.checking') : t('settings.accounts.installed'), 'wait'); return }
    const run = a.login || {}
    if (run.running) {
      say(t('settings.accounts.waiting'), 'wait')
      if (run.link) {
        const link = el('a', 'settings-icon-btn')
        link.href = run.link
        link.target = '_blank'
        link.rel = 'noopener noreferrer'
        link.title = t('settings.accounts.open-link')
        link.setAttribute('aria-label', link.title)
        link.append(icon('signin', 15))
        side.append(link)
      }
      iconAction('other', t('settings.accounts.private'), () => startLogin(p.id, 'private'))
      action('cancel', t('settings.accounts.cancel')).b.addEventListener('click', () => startLogin(p.id, 'cancel'))
    } else if (a.logged_in) {
      say(a.how || t('settings.accounts.signed-in'), 'in')
      // which account: the email, left to right
      if (a.who) {
        const who = el('span', 'settings-account-who', a.who)
        who.dir = 'ltr'
        r.desc.append(el('br'), who)
      }
      // Logging out stops every turn of that engine, so it asks first, in a window of its own
      // (before: press twice).
      const out = action('logout', t('settings.accounts.logout'), 'out').b
      out.addEventListener('click', async () => {
        // the Latin name isolated (FSI…PDI), so the question mark stays at the end of the Arabic sentence
        const said = t('settings.accounts.logout-confirm', { name: p.label || p.id })
        if (!await confirmIn(veil, said, t('settings.accounts.logout-yes'), { noLabel: t('settings.accounts.logout-no'), danger: true })) return
        // said at once, while the engine's own logout runs
        say(t('settings.accounts.logging-out'), 'wait')
        out.disabled = true
        startLogin(p.id, 'logout')
      })
    } else if (a.logged_in === false) {
      say(run.timed_out ? t('settings.accounts.timed-out') : t('settings.accounts.signed-out'), 'out')
      iconAction('other', OTHER, () => startLogin(p.id, 'login-private'))
      action('login', t('settings.accounts.login')).b.addEventListener('click', () => startLogin(p.id))
    } else {
      say(t('settings.accounts.unknown'), 'out')
      iconAction('other', OTHER, () => startLogin(p.id, 'login-private'))
      action('login', t('settings.accounts.login')).b.addEventListener('click', () => startLogin(p.id))
    }
  }

  /* ---- What the agent keeps about them ---- the page that was in the menu. It
     collects what the user told the agent and lets them change it, so it lives here. Drawn fresh for the agent on screen each time it is opened. */
  const memoryPane = memory ? pane('memory', t('settings.memory.title')) : null
  const fillMemory = () => {
    memoryPane.panel.querySelector('.pf')?.remove()
    const page = memory()
    if (page) memoryPane.panel.append(page)
  }

  /* ---- 5. about ---- */
  const about = pane('about', t('settings.about.title'))
  const aboutGroup = group(about.panel)
  // Where, in words, not a file name: no system file on any screen.
  row(aboutGroup, t('settings.about.where.name'), '', badge(t('settings.about.where.local'), 'ok'))
  /* The agents' folder, changed after first run (the same choice firstrun.js asks for once). The
     row shows where it is; changing it swaps the family for the one the new folder holds, so the
     page says so before it is done and is served again after. Nothing is moved or deleted. */
  let homeState = null
  let homeEditing = false
  let homeRefused = ''
  let homeTyped = ''
  const homeSide = home ? el('div', 'settings-account-actions') : null
  const homeRow = home ? row(aboutGroup, t('settings.home.name'), '', homeSide) : null
  homeRow?.line.classList.add('settings-key', 'settings-home')
  async function readHome() {
    if (!home) return
    try { homeState = await home.read() } catch { homeState = null }
    paintHome()
  }
  function paintHome() {
    homeSide.replaceChildren()
    const say = (text, state, path = false) => {
      homeRow.line.dataset.state = state
      homeRow.desc.textContent = text
      homeRow.desc.dir = path ? 'ltr' : 'auto'
      homeRow.desc.classList.toggle('settings-mono', path)
    }
    const iconButton = (iconName, tip) => {
      const b = el('button', 'settings-icon-btn')
      b.type = 'button'
      b.title = tip
      b.setAttribute('aria-label', tip)
      b.append(icon(iconName, 15))
      homeSide.append(b)
      return b
    }
    const close = () => { homeEditing = false; homeRefused = ''; homeTyped = ''; paintHome() }
    if (!homeEditing) {
      if (homeState?.set) say(homeState.folder, 'in', true)
      else say(t('settings.home.none'), 'out')
      iconButton('folder', t('settings.home.change')).addEventListener('click', () => { homeEditing = true; paintHome() })
      return
    }
    const input = el('input', 'settings-key-input settings-home-input')
    input.type = 'text'
    input.dir = 'ltr'
    input.autocomplete = 'off'
    input.spellcheck = false
    input.value = homeTyped || homeState?.folder || homeState?.suggested || ''
    input.setAttribute('aria-label', t('firstrun.home.placeholder'))
    homeSide.append(input)
    const browse = iconButton('folder', t('firstrun.browse'))
    const use = el('button', 'settings-account-btn')
    use.type = 'button'
    use.append(el('span', null, t('firstrun.use')))
    homeSide.append(use)
    const cancel = iconButton('cancel', t('settings.keys.cancel'))
    const hold = (on) => { use.disabled = browse.disabled = on }
    browse.addEventListener('click', async () => {
      hold(true)
      // The system's own folder dialog, opened by the program; the page only hears what was chosen.
      try { const said = await home.pick(); if (said?.picked) input.value = said.picked } catch { /* typed instead */ }
      hold(false)
      input.focus()
    })
    let asked = false
    const send = async () => {
      const folder = input.value.trim()
      if (asked) return
      if (!folder) { input.focus(); return }
      if (folder === homeState?.folder) return close()
      asked = true       // Enter and the button together would otherwise ask twice
      const sure = !homeState?.set || await confirmIn(veil, t('settings.home.confirm'), t('settings.home.yes'), { noLabel: t('settings.keys.forget-no') })
      asked = false
      if (!sure) return
      hold(true)
      try {
        await home.choose(folder)
        home.reload()
      } catch (error) {
        homeRefused = error?.serverMessage || t('firstrun.failed')
        homeTyped = folder
        paintHome()
      }
    }
    use.addEventListener('click', send)
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') { event.preventDefault(); send() }
      if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close() }
    })
    cancel.addEventListener('click', close)
    say(homeRefused || t('settings.home.type'), homeRefused ? 'bad' : 'wait')
    queueMicrotask(() => input.focus())
  }
  /* Bringing a person's things over from Hermes Agent (hermes_import.py): the character,
     the memory, the skills. The row opens a preview; nothing is written until under a list
     of ticks. The server reads the folder; the page only shows what it said. */
  if (hermes) {
    const bringBtn = el('button', 'settings-icon-btn')
    bringBtn.type = 'button'
    bringBtn.title = t('settings.hermes.open')
    bringBtn.setAttribute('aria-label', t('settings.hermes.open'))
    bringBtn.append(icon('bring', 15))
    const hermesRow = row(aboutGroup, t('settings.hermes.name'), t('help.settings.hermes'), bringBtn)
    const panel = el('div', 'settings-hermes')
    panel.hidden = true
    hermesRow.line.after(panel)
    let seen = null
    let busy = false
    const status = el('p', 'settings-status')
    const paintStatus = (text, tone) => {
      status.textContent = text || ''
      status.className = `settings-status ${tone || ''}`.trim()
      status.hidden = !text
    }
    const folderLine = el('div', 'settings-hermes-folder')
    const input = el('input', 'settings-key-input settings-home-input')
    input.type = 'text'
    input.dir = 'ltr'
    input.autocomplete = 'off'
    input.spellcheck = false
    input.setAttribute('aria-label', t('settings.hermes.folder'))
    const browse = el('button', 'settings-icon-btn')
    browse.type = 'button'
    browse.title = t('firstrun.browse')
    browse.setAttribute('aria-label', t('firstrun.browse'))
    browse.append(icon('folder', 15))
    const lookBtn = el('button', 'settings-account-btn')
    lookBtn.type = 'button'
    lookBtn.append(el('span', null, t('settings.hermes.look')))
    folderLine.append(input, browse, lookBtn)
    const found = el('div', 'settings-hermes-found')
    panel.append(folderLine, status, found)
    // A tick that cannot be given (the skill is already here, or flagged) stays off; only the live ones are held.
    const hold = (on) => { busy = on; browse.disabled = lookBtn.disabled = on; found.querySelectorAll('button, input').forEach((b) => { if (!b.dataset.off) b.disabled = on }) }
    const check = (label, on, { disabled = false, note = '' } = {}) => {
      const line = el('label', 'settings-hermes-check')
      const box = el('input')
      box.type = 'checkbox'
      box.checked = on && !disabled
      box.disabled = disabled
      if (disabled) box.dataset.off = '1'
      line.append(box, el('span', 'settings-hermes-check-text', label))
      if (note) line.append(el('span', 'settings-hermes-note', note))
      if (disabled) line.classList.add('off')
      return { line, box }
    }
    const paintFound = () => {
      found.replaceChildren()
      if (!seen?.found) return
      const ticks = {}
      if (seen.soul) {
        ticks.soul = check(t('settings.hermes.soul', { n: seen.soul.chars }), true, { note: seen.soul.shown })
        found.append(ticks.soul.line)
      }
      if (seen.memory?.length) {
        const n = seen.memory.reduce((sum, m) => sum + m.entries, 0)
        ticks.memory = check(t('settings.hermes.memory', { n }), true)
        found.append(ticks.memory.line)
      }
      let name = null
      if (ticks.soul || ticks.memory) {
        const nameLine = el('div', 'settings-hermes-folder')
        name = el('input', 'settings-key-input settings-home-input')
        name.type = 'text'
        name.autocomplete = 'off'
        name.value = 'Hermes'
        name.setAttribute('aria-label', t('settings.hermes.agent-name'))
        nameLine.append(el('span', 'settings-hermes-label', t('settings.hermes.agent-name')), name)
        found.append(nameLine)
      }
      ticks.skills = []
      if (seen.skills?.length) {
        found.append(el('p', 'settings-hermes-heading', t('settings.hermes.skills', { n: seen.skills.length })))
        for (const skill of seen.skills) {
          const why = skill.why ? t(`settings.hermes.why.${skill.why}`) : (skill.bundled ? t('settings.hermes.bundled') : '')
          const label = skill.category ? `${skill.category} / ${skill.name}` : skill.name
          const extra = skill.programs ? ` · ${t('settings.hermes.programs', { n: skill.programs })}` : ''
          const box = check(label + extra, !skill.bundled, { disabled: !skill.can, note: why })
          box.name = skill.name
          ticks.skills.push(box)
          found.append(box.line)
        }
      }
      if (seen.left?.length) {
        found.append(el('p', 'settings-hermes-left', t('settings.hermes.left') + ' ' + seen.left.map((w) => t(`settings.hermes.left.${w}`)).join(' · ')))
      }
      const go = el('button', 'settings-account-btn')
      go.type = 'button'
      go.append(el('span', null, t('settings.hermes.bring')))
      found.append(go)
      go.addEventListener('click', async () => {
        if (busy) return
        const want = {
          folder: seen.folder,
          soul: !!ticks.soul?.box.checked,
          memory: !!ticks.memory?.box.checked,
          name: name ? name.value.trim() : '',
          skills: ticks.skills.filter((s) => s.box.checked && !s.box.disabled).map((s) => s.name),
        }
        if (!want.soul && !want.memory && !want.skills.length) { paintStatus(t('settings.hermes.nothing'), 'warn'); return }
        if ((want.soul || want.memory) && !want.name) { name.focus(); paintStatus(t('settings.hermes.need-name'), 'warn'); return }
        hold(true)
        paintStatus(t('settings.hermes.working'), '')
        try {
          const done = await hermes.bring(want)
          const parts = []
          if (done.agent) parts.push(t('settings.hermes.done.agent', { name: done.agent.name }))
          if (done.skills?.length) parts.push(t('settings.hermes.done.skills', { n: done.skills.length }))
          if (done.stayed?.length) parts.push(t('settings.hermes.done.stayed', { n: done.stayed.length }))
          if (done.skipped?.length) parts.push(t('settings.hermes.done.skipped', { n: done.skipped.length }))
          paintStatus(parts.join(' · ') || t('settings.hermes.done.none'), 'ok')
          seen = null
          found.replaceChildren()
          if (done.agent) hermes.reload()
        } catch (error) {
          paintStatus(error?.serverMessage || t('settings.hermes.failed'), 'bad')
        }
        hold(false)
      })
    }
    const look = async () => {
      if (busy) return
      hold(true)
      paintStatus(t('settings.hermes.looking'), '')
      try {
        seen = await hermes.look(input.value.trim())
        input.value = seen.folder || input.value
        if (!seen.found) { paintStatus(seen.error || t('settings.hermes.not-found'), 'warn'); found.replaceChildren() }
        else paintStatus('', '')
        paintFound()
      } catch (error) {
        paintStatus(error?.serverMessage || t('settings.hermes.failed'), 'bad')
      }
      hold(false)
    }
    lookBtn.addEventListener('click', look)
    input.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); look() } })
    browse.addEventListener('click', async () => {
      hold(true)
      try { const said = await hermes.pick(); if (said?.picked) input.value = said.picked } catch { /* typed instead */ }
      hold(false)
      input.focus()
    })
    bringBtn.addEventListener('click', () => {
      panel.hidden = !panel.hidden
      bringBtn.setAttribute('aria-expanded', String(!panel.hidden))
      if (!panel.hidden && !seen) look()
    })
  }
  const revisionValue = el('span', 'settings-value settings-mono')
  row(aboutGroup, t('settings.about.revision.name'), t('help.settings.revision'), revisionValue)
  // The error report, to paste into a bug report. An icon,
  // its words in the tip. Nothing leaves the machine from here.
  if (errors) {
    const copy = el('button', 'settings-icon-button')
    copy.type = 'button'
    copy.title = t('settings.about.report.copy')
    copy.setAttribute('aria-label', t('settings.about.report.copy'))
    copy.append(icon('copy', 16))
    const reportRow = row(aboutGroup, t('settings.about.report.name'), '', copy)
    reportRow.desc.textContent = t('settings.about.report.desc')
    copy.addEventListener('click', async () => {
      try {
        const { text } = await errors.read()
        if (!text) { flash(reportRow.mark, t('settings.about.report.empty'), 'ok'); return }
        if (!(await copyText(text))) throw new Error('not copied')
        flash(reportRow.mark, t('settings.about.report.copied'), 'ok')
      } catch { flash(reportRow.mark, t('settings.about.report.failed'), 'bad') }
    })
  }
  // Engines updating on their own. Their one answer, asked on the
  // first update notice and changed here: saved as soon as it is picked.
  let readUpdates = null
  if (updates) {
    const autoMenu = makeMenu({
      label: t('settings.about.updates.name'),
      items: [{ value: 'on', label: t('settings.about.updates.on') }, { value: 'off', label: t('settings.about.updates.off') }],
      value: null,
      onPick: async (value) => {
        flash(autoRow.mark, t('settings.saving'), 'busy')
        try { await updates.choose(value === 'on'); flash(autoRow.mark, t('settings.mark.saved'), 'ok') }
        catch { flash(autoRow.mark, t('settings.about.updates.failed'), 'bad'); readUpdates() }
      },
    })
    const autoRow = row(aboutGroup, t('settings.about.updates.name'), t('help.settings.updates'), autoMenu.el)
    readUpdates = async () => {
      try {
        const got = await updates.read()
        autoMenu.value = got.auto === true ? 'on' : got.auto === false ? 'off' : null
      } catch { /* shown as not set */ }
    }
  }

  /* The developer mode (ui/rail.js): plugins, connectors and skills in every agent's
     menu. Off hides the pages only -- what an agent was given it keeps. Saved on the press; the
     menu is told at once, so the pages come and go while the sheet is still open. */
  let readDeveloper = null
  if (developer) {
    const devSwitch = el('button', 'settings-switch')
    devSwitch.type = 'button'
    devSwitch.setAttribute('role', 'switch')
    devSwitch.setAttribute('aria-checked', 'false')
    devSwitch.setAttribute('aria-label', t('settings.about.developer.name'))
    devSwitch.append(el('span', 'settings-switch-knob'))
    const devRow = row(aboutGroup, t('settings.about.developer.name'), t('help.settings.developer'), devSwitch)
    const showDev = (on) => {
      devSwitch.setAttribute('aria-checked', String(on))
      document.dispatchEvent(new CustomEvent('developer-mode', { detail: { on } }))
    }
    devSwitch.addEventListener('click', async () => {
      const on = devSwitch.getAttribute('aria-checked') !== 'true'
      devSwitch.disabled = true
      flash(devRow.mark, t('settings.saving'), 'busy')
      try {
        const got = await developer.choose(on)
        showDev(got.on === true)
        flash(devRow.mark, t('settings.mark.saved'), 'ok')
      } catch { flash(devRow.mark, t('settings.about.developer.failed'), 'bad') }
      devSwitch.disabled = false
    })
    readDeveloper = async () => {
      try { devSwitch.setAttribute('aria-checked', String((await developer.read()).on === true)) } catch { /* shown as off */ }
    }
  }

  let savedAt = null
  function stamp() { savedAt = new Date(); paintSync() }
  function paintSync() {
    const snap = prefs.snapshot
    if (!snap) { sync.textContent = ''; return }
    const when = savedAt ? t('settings.sync.last-saved', { time: savedAt.toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit' }) }) : t('settings.sync.in-sync')
    sync.textContent = Object.keys(prefs.draft).length ? t('settings.sync.unsaved') : when
  }

  /* Paint from the snapshot, with their unsaved choices on top. */
  function refresh() {
    const snap = prefs.snapshot
    if (!snap) return
    const mine = prefs.draft
    for (const key of APPEARANCE_KEYS) menus[key].value = picked[key] ?? mine.appearance?.[key] ?? snap.appearance[key]
    paintLook()

    const m = snap.minion || {}
    minion.title.textContent = m.name ? t('settings.minion.title-named', { name: m.name }) : t('settings.minion.title')
    const single = !parts.driver || parts.driver.hidden
    driverNone.hidden = !single
    driverNone.textContent = single ? labels.driver(m.driver) : ''
    driverRow.desc.textContent = single ? t('settings.minion.driver.single') : ''
    if (single && !driverRow.desc.isConnected) driverRow.label.after(driverRow.desc)
    modelValue.textContent = labels.model ? labels.model(m.model) : (m.model || t('settings.minion.model.default'))
    if (earRow) earRow.line.hidden = Boolean(parts.tongue.hidden)

    accountsGroup.replaceChildren()
    // Only what can be logged into here. The server already lists just these two, and the page says
    // it again so an older server (one not restarted yet) cannot bring Antigravity back.
    for (const p of snap.providers || []) if (BRANDS[p.id]) accountRow(p)

    revisionValue.textContent = snap.revision ? snap.revision.slice(0, 8) : '—'
    paintSync()
  }
  function applyAll() {
    const snap = prefs.snapshot
    if (!snap) return
    for (const key of APPEARANCE_KEYS) onApply(key, snap.appearance[key], { play: false })
  }

  async function load(minionId) {
    main.setAttribute('aria-busy', 'true')
    sync.textContent = t('settings.sync.reading')
    langPane?.read()
    readUpdates?.()
    readDeveloper?.()
    readAccounts()         // asked as the window opens, so the section is ready before it is picked
    keyEditing = ''          // a field left open is closed with the window: nothing typed stays
    readKeys()
    homeEditing = false
    homeTyped = ''
    readHome()
    try {
      await prefs.load(minionId)
      refresh()
      if (prefs.conflict) sayLook(t('settings.load.conflict'), [], 'warn')
    } catch (error) {
      onError?.(error)
      sync.textContent = t('settings.sync.read-failed')
      sayLook(error?.status ? `${error.message}` : t('settings.load.failed'), [
        [t('settings.load.retry'), () => load(minionId)],
      ], 'bad')
    } finally {
      main.removeAttribute('aria-busy')
    }
  }
  reload.addEventListener('click', () => { if (minionNow) load(minionNow) })

  select('look')

  return {
    el: veil,
    get open() { return isShown(veil) },
    refresh,
    // `section`: the pane to open on (the top bar's profile opens Accounts, ui/shellbar.js).
    async show(minionId, from, section = null) {
      returnTo = from || null
      minionNow = minionId
      showWindow(veil)
      select(panes.some((p) => p.id === section) ? section : current)
      panes.find((p) => p.id === current)?.tab.focus()
      await load(minionId)
    },
  }
}
