/* The terminal on Work: their own shells, and the agent's commands beside them.

   The terminal sits beside the work, its tabs on the edge: a shell per tab, one tab for the agent's
   commands (read only), a + and full screen.

   The shells run in the window (desktop/terminal.js) through its one door (desktop/preload-panel.js).
   In a browser tab or on a phone there is no door, and the view says so in a line. The agent's commands
   are not run again by a press: "Put in terminal" types one into their shell and leaves the Enter to them
   -- the agent ran it in its own shell (often bash), and theirs is PowerShell.

   xterm (6.0.0, MIT, ui/vendor/xterm) is loaded the first time the view opens, not with the page. */
import { emptyState } from './emptystate.js'
import { step } from './activity.js'
import { t } from './i18n.js'

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}
const ICON = {
  plus: '<path d="M10 4.5v11M4.5 10h11"/>',
  full: '<path d="M4 8V4h4M16 8V4h-4M4 12v4h4M16 12v4h-4"/>',
  agent: '<rect x="3" y="4" width="14" height="12" rx="2.5"/><path d="M6.5 8l2.5 2-2.5 2M10.5 12.5h3"/>',
  put: '<path d="M10 4v8M6.5 8.5L10 12l3.5-3.5M4.5 15.5h11"/>',
}
const svg = (k, size = 15) => `<svg viewBox="0 0 20 20" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[k]}</svg>`
const COMMANDS = new Set(['Bash', 'PowerShell', 'command_execution'])
const FONT = { family: "'Cascadia Mono', Consolas, ui-monospace, monospace", size: 13, line: 1.25 }
const SHOWN_LINES = 8

let xterm = null
async function loadXterm() {
  if (xterm) return xterm
  if (!document.querySelector('link[data-xterm]')) {
    const css = document.createElement('link')
    css.rel = 'stylesheet'
    css.href = 'vendor/xterm/xterm.css'
    css.dataset.xterm = ''
    document.head.append(css)
  }
  xterm = await import('./vendor/xterm/xterm.mjs')
  return xterm
}

/* The grid a box holds at this font: columns and rows, measured on a cell of the font itself. */
export function gridFor(width, height, cell) {
  if (!cell?.w || !cell?.h) return null
  return { cols: Math.max(20, Math.floor(width / cell.w)), rows: Math.max(5, Math.floor(height / cell.h)) }
}

/* The agent's commands in a conversation, oldest first: { id, text, out, ok }. */
export function commandsIn(notes) {
  return notes.filter((n) => n.who === 'tool' && COMMANDS.has(String(n.tool)))
    .map((n) => ({ id: n.id, text: String(n.text ?? n.detail ?? ''), out: String(n.out || ''), ok: n.ok }))
}

/* `Terminal` is for the tests: a stand-in for xterm's, so a test does not load xterm into node. */
export function terminalView(api, who, { name = '', cwd = '', door = globalThis.grooTerminal, Terminal: given = null } = {}) {
  const wrap = el('div', 'tm')
  wrap.dataset.minion = who
  const left = el('div', 'tm-left')            // the steps go here while this view shows (workarea.js)
  const right = el('div', 'tm-right')
  const edge = el('div', 'tm-edge')
  edge.setAttribute('role', 'tablist')
  const screen = el('div', 'tm-screen')
  right.append(edge, screen)
  wrap.append(left, right)
  // Not `slot`: every element has a `slot` already, and it keeps only text (the first run on Electron).
  wrap.stepsHolder = left

  const shells = new Map()                     // id -> { tab, box, term, ended }
  let active = null                            // a shell id, or 'agent'
  let cell = null

  // The agent's tab: its commands, faded, each with its output's end and a way to reuse it.
  const agentTab = el('button', 'tm-tab tm-agent')
  agentTab.type = 'button'
  agentTab.innerHTML = svg('agent')
  agentTab.title = agentTab.ariaLabel = t('term.agent', { name: name || t('term.agent-default') })
  const agentBox = el('div', 'tm-list')
  agentBox.hidden = true
  const plus = el('button', 'tm-tab tm-plus')
  plus.type = 'button'
  plus.innerHTML = svg('plus')
  plus.title = plus.ariaLabel = t('term.new')
  const spacer = el('span', 'tm-spacer')
  const full = el('button', 'tm-tab tm-full-b')
  full.type = 'button'
  full.innerHTML = svg('full')
  full.title = full.ariaLabel = t('term.full')
  full.setAttribute('aria-pressed', 'false')
  edge.append(agentTab, plus, spacer, full)
  screen.append(agentBox)

  const say = el('p', 'tm-say')
  say.setAttribute('role', 'status')

  function select(id) {
    active = id
    agentBox.hidden = id !== 'agent'
    agentTab.classList.toggle('on', id === 'agent')
    agentTab.setAttribute('aria-selected', String(id === 'agent'))
    for (const [sid, s] of shells) {
      const on = sid === id
      s.box.hidden = !on
      s.tab.classList.toggle('on', on)
      s.tab.setAttribute('aria-selected', String(on))
      if (on) { fit(s); s.term.focus() }
    }
  }

  function measureCell(term, box) {
    const probe = el('span', 'tm-probe', 'W'.repeat(40))
    probe.style.font = `${FONT.size}px ${FONT.family}`
    box.append(probe)
    const r = probe.getBoundingClientRect()
    probe.remove()
    return r.width ? { w: r.width / 40, h: Math.ceil(FONT.size * FONT.line) } : null
  }

  function fit(s) {
    if (!s || s.box.hidden) return
    cell ||= measureCell(s.term, s.box)
    const g = gridFor(s.box.clientWidth - 16, s.box.clientHeight - 12, cell)
    if (!g || (g.cols === s.term.cols && g.rows === s.term.rows)) return
    s.term.resize(g.cols, g.rows)
    if (!s.ended) door.resize(s.id, g.cols, g.rows)
  }

  function themeOf() {
    const cs = getComputedStyle(screen)
    const tint = getComputedStyle(plus).getPropertyValue('--tint').trim()
    return { background: cs.backgroundColor, foreground: cs.color, cursor: tint || cs.color, selectionBackground: 'rgba(127,127,127,.35)' }
  }

  async function newShell() {
    say.textContent = ''
    let Terminal = given
    try { Terminal ||= (await loadXterm()).Terminal } catch { say.textContent = t('term.failed'); return null }
    const got = await door.create({ cols: 100, rows: 30, cwd })
    if (!got?.ok) { say.textContent = t(got?.why === 'too-many' ? 'term.too-many' : 'term.failed'); return null }
    const box = el('div', 'tm-term')
    box.dir = 'ltr'
    screen.append(box)
    const term = new Terminal({ fontFamily: FONT.family, fontSize: FONT.size, lineHeight: FONT.line, cursorBlink: true,
                                allowProposedApi: false, scrollback: 5000, theme: themeOf() })
    term.open(box)
    term.onData((data) => { if (!s.ended) door.write(got.id, data) })
    const tab = el('button', 'tm-tab tm-shell')
    tab.type = 'button'
    tab.setAttribute('role', 'tab')
    tab.append(el('span', 'tm-n', String(edge.querySelectorAll('.tm-shell').length + 1)))
    tab.title = tab.ariaLabel = `${got.shell} ${edge.querySelectorAll('.tm-shell').length + 1}`
    tab.addEventListener('click', () => select(got.id))
    edge.insertBefore(tab, agentTab)
    const s = { id: got.id, tab, box, term, ended: false }
    shells.set(got.id, s)
    select(got.id)
    return s
  }

  async function activeShell() {
    const s = shells.get(active)
    if (s && !s.ended) return s
    const live = [...shells.values()].find((x) => !x.ended)
    return live || newShell()
  }

  function commandRow(c) {
    const row = el('div', 'tm-cmd')
    row.classList.toggle('tm-bad', c.ok === false)
    const line = el('div', 'tm-cmd-line')
    line.dir = 'ltr'
    line.append(el('span', 'tm-ps', '›'), el('span', 'tm-cmd-text', c.text))
    const put = el('button', 'tm-put')
    put.type = 'button'
    put.innerHTML = svg('put', 13)
    put.title = put.ariaLabel = t('term.put')
    put.addEventListener('click', async () => {
      const s = await activeShell()
      if (!s) return
      select(s.id)
      door.write(s.id, c.text.replace(/\r?\n/g, ' '))   // no Enter: their shell, their key
    })
    line.append(put)
    row.append(line)
    if (c.out) {
      const lines = c.out.split('\n')
      const pre = el('pre', 'tm-cmd-out', lines.slice(-SHOWN_LINES).join('\n'))
      pre.dir = 'ltr'
      row.append(pre)
    }
    row.title = step('Bash', c.text)
    return row
  }

  function drawCommands(list) {
    agentBox.replaceChildren(...(list.length ? list.map(commandRow)
      : [emptyState({ kind: 'files', title: t('work.empty'), plus: false })]))
  }

  agentTab.addEventListener('click', () => select('agent'))
  plus.addEventListener('click', () => newShell())
  full.addEventListener('click', () => {
    const on = wrap.classList.toggle('tm-full')
    full.setAttribute('aria-pressed', String(on))
    for (const s of shells.values()) fit(s)
  })

  let commands = []
  async function load() {
    try {
      const got = await api(`/api/notes?minion=${encodeURIComponent(who)}`)
      commands = commandsIn(Array.isArray(got.notes) ? got.notes : [])
      drawCommands(commands)
    } catch { drawCommands(commands) }
  }

  function onStep(event) {
    const e = event.detail || {}
    if (!wrap.isConnected) { document.removeEventListener('work-step', onStep); return }
    if (e.minion !== who) return
    if (e.type === 'tool-result' && commands.some((c) => c.id === e.id)) {
      const c = commands.find((x) => x.id === e.id)
      c.out = e.out || ''
      c.ok = e.ok
      drawCommands(commands)
    } else if (e.type === 'activity' && COMMANDS.has(e.tool) && e.id && !commands.some((c) => c.id === e.id)) {
      commands.push({ id: e.id, text: String(e.detail || ''), out: '', ok: undefined })
      drawCommands(commands)
    }
  }

  if (!door) {
    // A browser tab or a phone: the shells live in the app window only.
    right.replaceChildren(emptyState({ kind: 'files', title: t('term.app-only'), plus: false }))
    wrap.reload = () => {}
    return wrap
  }

  right.append(say)
  door.onData(({ id, data }) => shells.get(id)?.term.write(data))
  door.onExit(({ id, code }) => {
    const s = shells.get(id)
    if (!s) return
    s.ended = true
    s.tab.classList.add('tm-ended')
    s.term.write(`\r\n\x1b[2m${t('term.ended', { code: code ?? 0 })}\x1b[0m\r\n`)
  })
  new ResizeObserver(() => fit(shells.get(active))).observe(screen)
  addEventListener('pagehide', () => { for (const s of shells.values()) if (!s.ended) door.kill(s.id) })
  document.addEventListener('work-step', onStep)

  wrap.reload = load
  wrap.opened = () => { if (!shells.size) newShell(); else fit(shells.get(active)) }
  select('agent')
  load()
  return wrap
}
