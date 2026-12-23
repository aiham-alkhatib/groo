/* The two-panel layout: floating panels.

   Left: plugins, connectors and files; a new conversation; this minion's conversations; settings and
   the user at the foot. Centre: the family in a capsule above the ball, which moves to the middle of
   whatever space the open panels leave. Right: the notebook, with the composer inside it.

   Built by moving what app.js already made -- the notebook, the typing box, the model and account
   pickers, the voice switch -- into place, so every listener they carry keeps working. */

import { showWindow, hideWindow, isShown } from './windows.js'
import { newbornPage } from './newborn.js'
import { profilePage } from './profile.js'
import { workArea } from './workarea.js'
import { railPages } from './rail.js'
import { tokensWords } from './plan.js'
import { confirmIn, confirmLimits, confirmOpen, helpTip } from './ask.js'
import { rtl, t, percent } from './i18n.js'
import { makeOverflow } from './overflow.js'
import { grains } from './statusline.js'
import { listMark } from './status-marks.js'

const svg = (paths, size = 16) =>
  `<svg viewBox="0 0 20 20" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`

const ICONS = {
  plugins: '<path d="M7 3.5v3M13 3.5v3M5.5 6.5h9v3a4.5 4.5 0 0 1-9 0zM10 14v2.5"/>',
  connectors: '<circle cx="5.5" cy="10" r="2.5"/><circle cx="14.5" cy="10" r="2.5"/><path d="M8 10h4"/>',
  files: '<path d="M4 5.5h4.5l1.5 1.5H16v8H4z"/>',
  // what the agent is doing (ui/work.js): a screen with a prompt in it
  work: '<rect x="3" y="4" width="14" height="12" rx="2.5"/><path d="M6.5 8l2.5 2-2.5 2M10.5 12.5h3"/>',
  profile: '<circle cx="10" cy="7.5" r="2.8"/><path d="M4.5 16c.6-2.8 2.8-4.3 5.5-4.3s4.9 1.5 5.5 4.3"/>',
  skills: '<path d="M10 3l1.9 3.9 4.3.6-3.1 3 .7 4.3L10 12.8 6.2 14.8l.7-4.3-3.1-3 4.3-.6z"/>',
  plus: '<path d="M10 5v10M5 10h10"/>',
  newborn: '<circle cx="8.5" cy="8" r="3"/><path d="M3.5 16.5a5 5 0 0 1 10 0"/><path d="M15.5 4v4M13.5 6h4"/>',
  home: '<path d="M3.5 9.5L10 4l6.5 5.5"/><path d="M5.5 8v8h9V8"/><path d="M8.5 16v-4h3v4"/>',
  chat: '<path d="M4 5.5h12v8H9l-3.5 3v-3H4z"/>',
  chevronLeft: '<path d="M12 5l-5 5 5 5"/>',
  chevronRight: '<path d="M8 5l5 5-5 5"/>',
  book: '<path d="M4 5.5h12v8H9l-3.5 3v-3H4z"/>',
  expand: '<path d="M4 8V4h4M16 8V4h-4M4 12v4h4M16 12v4h-4"/>',
  shrink: '<path d="M8 4v4H4M12 4v4h4M8 16v-4H4M12 16v-4h4"/>',
  close: '<path d="M6 6l8 8M14 6l-8 8"/>',
  pencil: '<path d="M12.5 4.5l3 3-8 8H4.5v-3z"/>',
  moveTo: '<path d="M4 6.5h9M10.5 4l2.5 2.5-2.5 2.5M16 13.5H7M9.5 11L7 13.5 9.5 16"/>',
  lock: '<rect x="5" y="9" width="10" height="7.5" rx="1.8"/><path d="M7 9V7a3 3 0 0 1 6 0v2"/>',
  unlock: '<rect x="5" y="9" width="10" height="7.5" rx="1.8"/><path d="M7 9V7a3 3 0 0 1 5.8-1.1"/>',
  attach: '<path d="M13.5 6.5l-6 6a2 2 0 0 0 2.8 2.8l6.4-6.4a3.6 3.6 0 0 0-5.1-5.1L5 10.4"/>',
  mic: '<rect x="7.5" y="3" width="5" height="9" rx="2.5"/><path d="M5 9.5a5 5 0 0 0 10 0M10 14.5V17"/>',
  gear: (() => {
    const pts = []
    for (let k = 0; k < 8; k++) {
      const a = (Math.PI * 2 * k) / 8, step = (Math.PI * 2) / 8
      for (const [f, r] of [[-0.3, 5.7], [-0.17, 7.6], [0.17, 7.6], [0.3, 5.7]]) {
        pts.push(`${(10 + r * Math.cos(a + f * step)).toFixed(2)} ${(10 + r * Math.sin(a + f * step)).toFixed(2)}`)
      }
    }
    return `<path d="M${pts.join(' L')}Z"/><circle cx="10" cy="10" r="2.4"/>`
  })(),
}

/* The composer's marks, for the row under every conversation of the split view (split.js). */
export const composerIcon = (name) => svg(ICONS[name])

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}

/* Text that may be English inside an Arabic page: the browser decides its direction from the first
   strong letter, and `:dir()` in the stylesheet then lines it up. */
const bidi = (node) => { node.dir = 'auto'; return node }

/* The usage ring: the old account meter keeps being fed by app.js (showClaude) and stays off screen;
   this reads it -- the bar's width is the share, its text the words, its card lines the detail -- and
   shows it with its card opening above rather than off the bottom of the window. */
/* `source`: where it reads from -- the composer's meter by default, or one a conversation of the split
   view feeds for its own minion's engine (app.js usageFor): {account, fill, text}. */
export function usageRing(source = {}) {
  const account = source.account || document.getElementById('account')
  const fill = source.fill || document.getElementById('account-fill')
  const text = source.text || document.getElementById('account-text')
  // A group, not a button: the card inside it has buttons of its own now, and a button
  // inside a button is not something a browser or a screen reader agrees on.
  const ring = el('div', 'usage')
  ring.tabIndex = 0
  ring.setAttribute('role', 'group')
  ring.setAttribute('aria-label', t('layout.usage.aria'))
  ring.innerHTML = `<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><circle cx="10" cy="10" r="7" class="usage-track"/><circle cx="10" cy="10" r="7" class="usage-fill"/></svg>`
  const said = el('span', 'usage-said')
  const card = el('div', 'usage-card')
  ring.append(said, card)
  const LENGTH = 2 * Math.PI * 7
  let editing = false

  const bar = (parts) => {
    const track = el('div', 'uc-bar')
    for (const part of parts) {
      const piece = el('span', `uc-part ${part.kind}`)
      piece.style.width = `${Math.max(0, Math.min(100, part.share))}%`
      track.append(piece)
    }
    return track
  }
  const row = (label, right, button) => {
    const line = el('div', 'uc-row')
    line.append(bidi(el('span', 'uc-label', label)), el('span', 'uc-right', right))
    if (button) line.append(button)
    return line
  }
  const edit = (detail) => document.dispatchEvent(new CustomEvent('usage-edit', { detail }))

  let sliding = false   // a drag in progress: a repaint now would pull the slider from under the pointer
  let held = false      // a repaint that came during the drag, drawn when it ends
  let wanted = null     // the size just picked, until /api/context says it back

  /* The size to compact at, as a bar to drag like the plan's own: the six chips
     were a grid wider than the card and stretched it. The size rides above the knob while it moves;
     the price of the choice -- what every message sends once the talk has grown that far, from this
     conversation's own start -- stays under it. */
  const capSlider = (context) => {
    const { caps } = context
    if (wanted != null && (wanted === context.cap || !caps.includes(wanted))) wanted = null
    const last = Math.max(1, caps.length - 1)
    const wrap = el('div', 'uc-caps')
    wrap.append(el('span', 'uc-caps-label', t('layout.usage.caps')))
    const slide = el('div', 'uc-slide')
    const fill = el('span', 'uc-slide-fill')
    const tip = el('span', 'uc-slide-tip')
    const input = el('input', 'uc-slide-input')
    input.type = 'range'
    input.min = '0'
    input.max = String(caps.length - 1)
    input.step = '1'
    input.disabled = !context.auto
    input.setAttribute('aria-label', t('layout.usage.caps'))
    const track = el('span', 'uc-slide-track')
    track.append(fill)
    caps.forEach((_, i) => {
      const tick = el('span', 'uc-slide-tick')
      tick.style.setProperty('--at', String(i / last))
      track.append(tick)
    })
    slide.append(track, input, tip)
    const ends = el('div', 'uc-slide-ends')
    ends.append(el('span', null, tokensWords(caps[0])), el('span', null, tokensWords(caps[caps.length - 1])))
    const cost = el('div', 'uc-slide-cost')
    const show = (i) => {
      const cap = caps[i]
      const price = t('layout.usage.cap-cost', { n: tokensWords(context.base + cap) })
      slide.style.setProperty('--at', String(i / last))
      tip.textContent = tokensWords(cap)
      cost.textContent = price
      input.setAttribute('aria-valuetext', `${tokensWords(cap)} · ${price}`)
      track.querySelectorAll('.uc-slide-tick').forEach((tick, n) => tick.classList.toggle('past', n <= i))
    }
    const at = Math.max(0, caps.indexOf(wanted ?? context.cap))
    input.value = String(at)
    show(at)
    const release = () => {
      if (!sliding) return
      sliding = false
      slide.classList.remove('moving')
      if (held) { held = false; draw(account?.usage) }
    }
    input.addEventListener('click', (e) => e.stopPropagation())
    input.addEventListener('pointerdown', () => {
      sliding = true
      slide.classList.add('moving')
      // After the change event, which comes on the same release and needs this input still there.
      window.addEventListener('pointerup', () => setTimeout(release, 0), { once: true })
    })
    input.addEventListener('input', () => show(Number(input.value)))
    input.addEventListener('change', () => {
      const cap = caps[Number(input.value)]
      if (cap !== context.cap) {
        wanted = cap
        // A failed save says so on its own; the slider should not keep showing a size that was not set.
        setTimeout(() => { if (wanted === cap) { wanted = null; draw(account?.usage) } }, 6000)
        edit({ cap })
      }
      release()
    })
    wrap.append(slide, ends, cost)
    return wrap
  }

  /* Claude Code's card, in the panel's words: context first, then the plan. */
  const draw = (model) => {
    if (sliding) { held = true; return }
    card.replaceChildren()
    if (!model || (!model.context && !model.plan)) {
      card.append(el('div', 'uc-empty', t('layout.usage.empty')))
      return
    }
    const { context, plan } = model
    if (context) {
      const open = el('button', 'uc-more')
      open.type = 'button'
      open.setAttribute('aria-label', t('layout.usage.edit-compact'))
      open.setAttribute('aria-expanded', String(editing))
      open.textContent = '‹'
      open.addEventListener('click', (e) => { e.stopPropagation(); editing = !editing; draw(model) })
      const words = `${tokensWords(context.used)} / ${tokensWords(context.limit)} (${percent(context.percent)})`
      card.append(row(t('layout.usage.context'), words, open), bar(context.parts.map((p) => ({ ...p, kind: `${p.kind} ${context.stage}` }))))
      card.append(el('div', 'uc-note', context.auto
        ? t('layout.usage.auto-at', { limit: tokensWords(context.limit) })
        : t('layout.usage.manual')))
      if (editing) {
        const box = el('div', 'uc-edit')
        const auto = el('button', 'uc-switch')
        auto.type = 'button'
        auto.setAttribute('role', 'switch')
        auto.setAttribute('aria-checked', String(context.auto))
        auto.append(el('span', 'uc-switch-label', t('layout.usage.auto-switch')), el('span', 'uc-knob'))
        auto.addEventListener('click', (e) => { e.stopPropagation(); edit({ auto: !context.auto }) })
        box.append(auto)
        if (context.caps.length) box.append(capSlider(context))
        card.append(box)
      }
    }
    // The selected engine's plan only.
    for (const one of plan ? [{ name: model.name, plan }] : []) {
      if (context) card.append(el('div', 'uc-rule'))
      card.append(el('div', 'uc-head', t('layout.usage.plan-head', { plan: one.plan.name ? ` · ${one.plan.name}` : '', model: one.name })))
      for (const w of one.plan.windows) {
        const right = el('span', 'uc-right')
        right.append(el('span', 'uc-reset', w.reset), el('span', 'uc-pct', percent(w.percent)))
        const line = el('div', 'uc-row')
        line.append(el('span', 'uc-label', w.label), right)
        card.append(line, bar([{ share: w.percent, kind: `fill ${w.stage}` }]))
      }
    }
  }

  const paint = () => {
    const share = parseFloat(fill?.style.width) || 0
    ring.querySelector('.usage-fill').style.strokeDashoffset = String(LENGTH * (1 - share / 100))
    said.textContent = (text?.textContent || '—').trim()
    const model = account?.usage
    // Used up is red whatever the card's model says: the ring and its share.
    ring.dataset.stage = account?.classList.contains('spent') ? 'out'
      : model?.stage || (account?.classList.contains('warn') ? 'mid' : 'ok')
    draw(model)
  }
  ring.addEventListener('pointerleave', () => { if (editing && !sliding) { editing = false; draw(account?.usage) } })
  // Inside the notebook, whichever side the ring is on (half of it was outside the
  // window in English). Measured when it opens: the ring moves with the row.
  const place = () => {
    const box = ring.closest('.pane, .book')?.getBoundingClientRect()
    if (!box) return
    const at = ring.getBoundingClientRect()
    const wide = card.offsetWidth || 300
    const left = Math.min(0, box.right - 10 - wide - at.left)
    card.style.left = `${Math.max(left, box.left + 10 - at.left)}px`
  }
  ring.addEventListener('pointerenter', place)
  ring.addEventListener('focusin', place)
  if (account) {
    account.removeAttribute('data-tip')       // the page-wide card would open below the window
    new MutationObserver(paint).observe(account, { attributes: true, subtree: true, childList: true, characterData: true })
    account.addEventListener('usage', paint)
  }
  paint()
  return ring
}



/* The skills page.

   A skill is a folder of instructions a model reads when the work calls for it, in the open Agent
   Skills shape. Three tabs, and the difference between them is where the words came from:

     * their own -- the vault's rulebooks, the tool's skills, and what the user has downloaded here;
     * the official shelf (anthropics/skills), which is the one this program fetches from;
     * the community, which is their own risk and does not exist yet.

   Handing a skill to a minion is the only thing this page writes. Nothing is fetched by opening a
   tab: the official list is asked for once and cached, and a download happens on a press. */

/* A face for a thing in a library (a skill, a plugin, a connector) that has no picture of its own:
   its first letter on a hue of its own, the same hue every time. */
function letterFace(key, title) {
  const box = el('span', 'connector-icon')
  let hue = 0
  for (const ch of String(key)) hue = (hue * 31 + ch.charCodeAt(0)) % 360
  box.style.setProperty('--face-hue', String(hue))
  box.setAttribute('aria-hidden', 'true')
  box.append(el('span', 'connector-letter', (String(title).match(/[\p{L}\p{N}]/u) || ['?'])[0].toUpperCase()))
  return box
}

function skillsPage(api) {
  const wrap = el('div', 'skills')
  const bar = el('div', 'skills-bar')
  const tabs = el('div', 'skills-tabs')
  tabs.setAttribute('role', 'tablist')
  const search = el('input', 'skills-search')
  search.type = 'search'
  search.placeholder = t('layout.skills.search-placeholder')
  search.setAttribute('aria-label', t('layout.skills.search'))
  bar.append(tabs, search)
  const say = el('p', 'skills-say')
  say.setAttribute('role', 'status')
  const list = el('div', 'skills-list')
  wrap.append(bar, say, list)

  let mine = { skills: [], assignments: {}, minions: [], inherited: {}, everyone: [] }
  let shelf = null                 // the official list, once it has been asked for
  let tab = 'mine'
  const TABS = [['mine', t('layout.skills.tab-mine')], ['official', t('layout.skills.tab-official')], ['community', t('layout.skills.tab-community')]]
  const has = (id) => mine.skills.some((s) => s.id === `store:${id}`)

  /* A skill lands in a minion's folder and changes how it answers, so it is asked for rather than
     toggled. Resolves true only on. */
  function askFirst(said) {
    return new Promise((done) => {
      const veil = el('div', 'skill-veil skill-veil-ask win-veil')
      const box = el('section', 'skill-ask win-box')
      box.setAttribute('role', 'alertdialog')
      box.setAttribute('aria-modal', 'true')
      const row = el('div', 'skill-ask-row')
      const yes = el('button', 'skill-get', t('layout.skills.ask-yes'))
      yes.type = 'button'
      const no = el('button', 'skill-chip', t('layout.no'))
      no.type = 'button'
      row.append(yes, no)
      box.append(el('p', 'skill-ask-said', said), row)
      veil.append(box)
      const close = (answer) => { hideWindow(veil, () => veil.remove()); document.removeEventListener('keydown', onKey); done(answer) }
      const onKey = (event) => {
        if (event.key === 'Escape') { event.stopPropagation(); close(false) }
        if (event.key === 'Enter') { event.stopPropagation(); close(true) }
      }
      yes.addEventListener('click', () => close(true))
      no.addEventListener('click', () => close(false))
      veil.addEventListener('mousedown', (event) => { if (event.target === veil) close(false) })
      document.addEventListener('keydown', onKey)
      wrap.append(veil)
      showWindow(veil)
      yes.focus()
    })
  }

  /*: where a downloaded skill's programs run, and the one switch that changes it. */
  function programs(one) {
    const part = el('div', 'skill-box')
    const draw = (state) => {
      const line = state.open
        ? t('layout.skills.box-open', { since: state.since ? ` (${state.since})` : '' })
        : t('layout.skills.box-closed', { net: t(state.net ? 'layout.skills.box-net' : 'layout.skills.box-no-net') })
      const row = el('div', 'skill-box-row')
      const flip = el('button', 'skill-box-flip')
      flip.type = 'button'
      const label = state.open ? t('layout.skills.box-back') : t('layout.skills.box-open-btn')
      flip.title = label
      flip.setAttribute('aria-label', label)
      flip.innerHTML = svg(state.open ? ICONS.unlock : ICONS.lock)
      flip.classList.toggle('is-open', Boolean(state.open))
      row.append(el('p', 'skill-p', line), flip)
      const title = el('h3', 'skill-h', t('layout.skills.programs'))
      title.append(helpTip(t('layout.skills.programs'), t('help.skills.programs')))
      const parts = [title, row]
      // A fact about this skill, not an explanation: it stays in sight.
      if (state.missing || state.boxable < state.programs) {
        parts.push(el('p', 'skill-note', t('layout.skills.box-unboxable')))
      }
      part.replaceChildren(...parts)
      flip.addEventListener('click', async () => {
        const wanted = !state.open
        if (wanted && !(await confirmOpen(wrap, one.name))) return
        flip.disabled = true
        try {
          const out = await api('/api/skill-open', { method: 'POST', body: JSON.stringify({ skill: one.id, open: wanted }) })
          draw(out.box)
        } catch {
          flip.disabled = false
          say.textContent = t('layout.skills.box-failed')
        }
      })
    }
    draw(one.box)
    return part
  }

  function chips(skill) {
    const who = el('div', 'skill-who')
    const given = new Set(mine.assignments[skill.id] || [])
    // Held before this page existed: the minion's project rules name the skill, and those live in a
    // file the panel does not own -- so it shows them and does not offer to take them back.
    const byProject = new Set(mine.inherited[skill.id] || [])
    // Every minion's already, and not because of this page: a skill the constitution names, and a skill
    // installed in the tool itself -- the panel runs plain `claude`, so those load for whoever needs
    // them (otherwise the unassigned ones look unused).
    const inTool = skill.source === 'tool'
    const forAll = inTool || (mine.everyone || []).includes(skill.id)
    who.append(el('span', 'skill-who-label',
                  inTool ? t('layout.skills.who-tool')
                    : (mine.everyone || []).includes(skill.id) ? t('layout.skills.who-constitution')
                    : t('layout.skills.who')))
    for (const m of mine.minions) {
      const chip = el('button', 'skill-chip')
      chip.type = 'button'
      chip.textContent = m.name
      const owned = forAll || byProject.has(m.id)
      chip.setAttribute('aria-pressed', String(owned || given.has(m.id)))
      chip.style.setProperty('--chip-tint', m.color || 'var(--tint)')
      if (owned) {
        chip.classList.add('skill-chip-owned')
        chip.title = inTool ? t('layout.skills.owned-tool-tip')
          : forAll ? t('layout.skills.owned-constitution-tip') : t('layout.skills.owned-project-tip')
      }
      chip.addEventListener('click', async () => {
        if (owned) {
          say.textContent = inTool
            ? t('layout.skills.owned-tool-said')
            : forAll ? t('layout.skills.owned-constitution-said')
            : t('layout.skills.owned-project-said', { name: m.name })
          return
        }
        const on = chip.getAttribute('aria-pressed') !== 'true'
        const said = on ? t('layout.skills.give-ask', { skill: skill.name, name: m.name })
                        : t('layout.skills.take-ask', { skill: skill.name, name: m.name })
        if (!await askFirst(said)) return
        on ? given.add(m.id) : given.delete(m.id)
        chip.setAttribute('aria-pressed', String(on))
        chip.disabled = true
        try {
          const out = await api('/api/skills', { method: 'POST', body: JSON.stringify({ skill: skill.id, minions: [...given] }) })
          mine.assignments[skill.id] = out.minions || []
          say.textContent = on ? t('layout.skills.given', { name: m.name }) : t('layout.skills.taken', { name: m.name })
        } catch {
          on ? given.delete(m.id) : given.add(m.id)
          chip.setAttribute('aria-pressed', String(!on))
          say.textContent = t('layout.save-failed')
        }
        chip.disabled = false
      })
      who.append(chip)
    }
    return who
  }

  /* The skill's own words, shown as text and never as markup: this is a file someone else wrote, and
     the page that displays it must not be a place where it can act. Markdown gets the lightest read
     that keeps it legible -- headings, list items, code blocks -- and nothing else. */
  function words(text) {
    const body = el('div', 'skill-text')
    let code = null
    // The front matter is read out above as name, description and licence; showing the raw header
    // again would be the same words twice, in a shape only a program cares about.
    let rows = String(text || '').split(/\r?\n/)
    if (rows[0] && rows[0].trim() === '---') {
      const end = rows.indexOf('---', 1)
      if (end > 0) rows = rows.slice(end + 1)
    }
    for (const line of rows) {
      if (line.trim().startsWith('```')) {
        code = code ? null : el('pre', 'skill-code')
        if (code) body.append(code)
        continue
      }
      if (code) { code.append(document.createTextNode(line + '\n')); continue }
      const bare = line.trim()
      if (!bare) continue
      const head = bare.match(/^(#{1,4})\s+(.*)$/)
      if (head) { body.append(bidi(el(`h${Math.min(head[1].length + 2, 6)}`, 'skill-h', head[2]))); continue }
      const item = bare.match(/^([-*+]|\d+\.)\s+(.*)$/)
      body.append(bidi(el('p', item ? 'skill-li' : 'skill-p', item ? item[2] : bare)))
    }
    if (!body.childNodes.length) body.append(el('p', 'skill-p', t('layout.skills.no-text')))
    return body
  }

  function sheet(skill, { installable = false, community = '' } = {}) {
    const veil = el('div', 'skill-veil win-veil')
    const box = el('section', 'skill-sheet win-box')
    box.setAttribute('role', 'dialog')
    box.setAttribute('aria-modal', 'true')
    const head = el('header', 'skill-sheet-head')
    const shut = el('button', 'center-page-close')
    shut.type = 'button'
    shut.setAttribute('aria-label', t('layout.close'))
    shut.innerHTML = svg(ICONS.close)
    head.append(el('b', 'skill-sheet-name', skill.name), shut)
    const body = el('div', 'skill-sheet-body')
    body.append(el('p', 'skill-p', t('layout.skills.reading')))
    box.append(head, body)
    veil.append(box)
    const close = () => { hideWindow(veil, () => veil.remove()); document.removeEventListener('keydown', onKey) }
    const onKey = (event) => { if (event.key === 'Escape') { event.stopPropagation(); close() } }
    shut.addEventListener('click', close)
    veil.addEventListener('mousedown', (event) => { if (event.target === veil) close() })
    document.addEventListener('keydown', onKey)
    wrap.append(veil)
    showWindow(veil)

    const ask = community
      ? `/api/skill?repo=${encodeURIComponent(community)}&path=${encodeURIComponent(skill.path || '')}`
      : `/api/skill?id=${encodeURIComponent(skill.id)}`
    api(ask).then((one) => {
      head.querySelector('.skill-sheet-name').textContent = one.name || skill.name
      const facts = el('div', 'skill-facts')
      const fact = (label, said) => { if (said) facts.append(el('span', 'skill-fact', `${label}: ${said}`)) }
      fact(t('layout.skills.fact-source'), one.where || '—')
      fact(t('layout.skills.fact-license'), one.license)
      fact(t('layout.skills.fact-size'), t('layout.skills.size-kb', { n: Math.max(1, Math.round((one.bytes || 0) / 1024)) }))
      fact(t('layout.skills.fact-downloaded'), one.at)
      fact(t('layout.skills.fact-from'), one.from)
      const parts = [facts]
      if (one.description) {
        parts.push(el('h3', 'skill-h', t('layout.skills.what-when')), bidi(el('p', 'skill-p', one.description)))
      }
      if (one.box) parts.push(programs(one))
      // Ratings only when a shelf actually publishes them. Today none does, and a section saying so
      // is a section about nothing.
      if (one.ratings != null || (one.reviews || []).length) {
        parts.push(el('h3', 'skill-h', t('layout.skills.ratings')))
        if (one.ratings != null) parts.push(el('p', 'skill-p', String(one.ratings)))
        for (const said of one.reviews || []) parts.push(el('p', 'skill-p', String(said)))
      }
      // The summary is what opens. The skill's own text is long and is a file someone else wrote, so
      // it waits behind a press rather than filling the window.
      const more = el('details', 'skill-more')
      const head2 = el('summary', 'skill-more-head', t('layout.skills.read-full'))
      more.append(head2)
      let filled = false
      more.addEventListener('toggle', () => {
        if (!more.open || filled) return
        filled = true
        more.append(words(one.text))
      })
      parts.push(more)
      const foot = el('div', 'skill-sheet-foot')
      if (installable) {
        const folder = skill.folder || skill.name
        const mineNow = () => foot.replaceChildren(chips({ id: `store:${folder}`, name: skill.name }))
        if (one.downloaded) {
          mineNow()
        } else {
          const get = el('button', 'skill-get', t('layout.skills.download'))
          get.type = 'button'
          get.addEventListener('click', async () => {
            get.disabled = true
            get.textContent = t('layout.skills.downloading')
            try {
              await api('/api/skills', {
                method: 'POST',
                body: JSON.stringify(community ? { bring: folder, repo: community, path: skill.path } : { bring: folder }),
              })
              await load({ keep: true })
              say.textContent = t('layout.skills.downloaded', { name: skill.name })
              mineNow()
            } catch {
              get.textContent = t('layout.skills.download')
              get.disabled = false
            }
          })
          foot.append(get)
        }
      } else {
        foot.append(chips(skill))
      }
      body.replaceChildren(...parts, foot)
    }).catch(() => body.replaceChildren(el('p', 'skill-note', t('layout.skills.read-failed'))))
  }

  function card(skill, { installable = false, community = '' } = {}) {
    const box = el('article', 'skill')
    box.tabIndex = 0
    box.setAttribute('role', 'button')
    box.title = t('layout.skills.open-card')
    const open = (event) => {
      if (event.target.closest('button')) return       // a chip or the download button is its own press
      sheet(skill, { installable: installable || Boolean(community), community })
    }
    box.addEventListener('click', open)
    box.addEventListener('keydown', (event) => { if (event.key === 'Enter') open(event) })
    const head = el('header', 'skill-head')
    const from = { vault: t('layout.skills.from-vault'), tool: 'Claude Code', store: skill.where || t('layout.skills.from-store') }[skill.source] || skill.where || ''
    head.append(letterFace(skill.name, skill.name), bidi(el('b', 'skill-name', skill.name)), el('span', 'skill-from', from))
    box.append(head)
    if (skill.description) box.append(bidi(el('p', 'skill-desc', skill.description)))
    if (installable || community) {
      const row = el('div', 'skill-who')
      const folder = skill.folder || skill.name
      // Downloading and handing over are one move: the minions appear in the same place the button
      // was, so the skill lands somewhere instead of sitting in a store nobody reads.
      const pick = () => row.replaceChildren(chips({ id: `store:${folder}`, name: skill.name }))
      if (has(folder)) {
        pick()
      } else {
        const get = el('button', 'skill-get', t('layout.skills.download'))
        get.type = 'button'
        get.addEventListener('click', async () => {
          get.disabled = true
          get.textContent = t('layout.skills.downloading')
          try {
            const out = await api('/api/skills', {
              method: 'POST',
              body: JSON.stringify(community ? { bring: folder, repo: community, path: skill.path } : { bring: folder }),
            })
            await load({ keep: true })
            say.textContent = t('layout.skills.downloaded', { name: out.name || skill.name })
            pick()
          } catch {
            get.textContent = t('layout.skills.download')
            get.disabled = false
            say.textContent = t('layout.skills.download-failed')
          }
        })
        row.append(get)
      }
      box.append(row)
    } else {
      box.append(chips(skill))
    }
    return box
  }

  /* GitHub and the community: their own repository, on their own decision. The panel does
     not vouch for any of it, says so before the first press, and reads only github.com. Looking is
     not taking: the window opens the skill's text without saving it. */
  let repoView = null
  let repoSaid = ''
  function community() {
    if (repoView) return repoView
    const box = el('div', 'skills-community')
    // Outside instructions an agent will follow: the risk stays in one short line, the rest behind.
    const warn = el('p', 'skills-warn', t('layout.skills.community-warn'))
    warn.append(helpTip(t('layout.skills.tab-community'), t('help.skills.community')))
    const row = el('form', 'skills-repo')
    const field = el('input', 'skills-search')
    field.type = 'text'
    field.dir = 'ltr'
    field.placeholder = t('layout.skills.repo-placeholder')
    field.setAttribute('aria-label', t('layout.skills.repo-aria'))
    field.value = repoSaid
    const go = el('button', 'skill-get', t('layout.skills.repo-go'))
    go.type = 'submit'
    row.append(field, go)
    const out = el('div', 'skills-list skills-list-inner')
    box.append(warn, said, row, out)

    row.addEventListener('submit', async (event) => {
      event.preventDefault()
      repoSaid = field.value.trim()
      if (!repoSaid) return
      go.disabled = true
      out.replaceChildren(el('p', 'skills-empty', t('layout.skills.repo-reading')))
      try {
        const found = await api('/api/skills-github', { method: 'POST', body: JSON.stringify({ repo: repoSaid }) })
        if (found.error) {
          out.replaceChildren(el('p', 'skills-empty', found.error))
        } else {
          say.textContent = t('layout.skills.repo-count', { n: found.skills.length })
          out.replaceChildren(...found.skills.map((one) => card(one, { community: repoSaid })))
        }
      } catch {
        out.replaceChildren(el('p', 'skills-empty', t('layout.skills.repo-failed')))
      }
      go.disabled = false
    })
    repoView = box
    return box
  }

  function paint() {
    for (const b of tabs.children) b.setAttribute('aria-selected', String(b.dataset.tab === tab))
    const words = search.value.trim().toLowerCase()
    const match = (s) => !words || `${s.name} ${s.description || ''} ${s.id}`.toLowerCase().includes(words)

    if (tab === 'community') {
      search.hidden = true
      list.replaceChildren(community())
      return
    }
    search.hidden = false
    if (tab === 'official') {
      if (!shelf) { list.replaceChildren(el('p', 'skills-empty', t('layout.skills.official-loading'))); return }
      if (shelf.error) { list.replaceChildren(el('p', 'skills-empty', shelf.error)); return }
      const shown = (shelf.skills || []).filter(match)
      list.replaceChildren(...(shown.length ? shown.map((s) => card(s, { installable: true }))
        : [el('p', 'skills-empty', t('layout.skills.official-none'))]))
      return
    }
    const shown = mine.skills.filter(match)
    list.replaceChildren(...(shown.length ? shown.map((s) => card(s))
      : [el('p', 'skills-empty', words ? t('layout.skills.mine-none-match') : t('layout.skills.mine-none'))]))
  }

  async function load({ keep = false } = {}) {
    const data = await api('/api/skills')
    mine = { skills: data.skills || [], assignments: data.assignments || {},
             minions: data.minions || [], inherited: data.inherited || {},
             everyone: data.everyone || [] }
    // `keep` after a download: the numbers and the assignments are fresh, but redrawing the list
    // under an open window would replace the card the user is looking at.
    if (!keep) {
      say.textContent = t('layout.skills.count', { n: mine.skills.length })
      paint()
    }
  }

  for (const [id, label] of TABS) {
    const b = el('button', 'skills-tab', label)
    b.type = 'button'
    b.dataset.tab = id
    b.setAttribute('role', 'tab')
    b.addEventListener('click', async () => {
      tab = id
      paint()
      if (id === 'official' && !shelf) {
        try { shelf = await api('/api/skills-official') } catch { shelf = { error: t('layout.skills.official-failed') } }
        paint()
      }
    })
    tabs.append(b)
  }
  search.addEventListener('input', paint)
  paint()
  load().catch(() => { say.textContent = t('layout.skills.load-failed') })
  return wrap
}

/* confirmIn -- a yes/no over a page -- lives in ask.js (the accounts page needs it too). */

/* Connectors. Two tabs: what is given already, and the library -- the protocol's
   official registry, searched there, a page at a time. Only connectors that live on the internet can
   be given now; the rest say why not. The registry proves who published an entry, not what it does,
   so the publisher is on every card. Minions behind the Claude-only lock are shown and cannot be
   picked: a connector is a road out of the machine. */
function connectorsPage(api) {
  const wrap = el('div', 'skills connectors')
  const bar = el('div', 'skills-bar')
  const tabs = el('div', 'skills-tabs')
  tabs.setAttribute('role', 'tablist')
  const search = el('input', 'skills-search')
  search.type = 'search'
  search.placeholder = t('layout.connectors.search-placeholder')
  search.setAttribute('aria-label', t('layout.connectors.search'))
  bar.append(tabs, search)
  const say = el('p', 'skills-say')
  say.setAttribute('role', 'status')
  const list = el('div', 'skills-list')
  const more = el('button', 'skill-chip connectors-more', t('layout.connectors.more'))
  more.type = 'button'
  more.hidden = true
  wrap.append(bar, say, list, more)

  let tab = 'library'
  let mine = { given: [], minions: [] }
  let found = []
  let next = ''
  let asking = 0
  let registryNote = ''      // "searching…" or why the registry didn't answer
  const KIND = { remote: t('layout.connectors.kind-remote'), 'needs-key': t('layout.connectors.kind-needs-key'),
                 local: t('layout.connectors.kind-local'), none: t('layout.connectors.kind-none') }

  // A connector from the registry, given: it may use the service, never without a yes; its maker as the tag.
  const giveLimits = (item, m) => ({
    title: t('layout.connectors.give-ask', { title: item.title, name: m.name }),
    help: t('help.connectors.remote'),
    rows: [{ can: true, text: t('layout.connectors.give-use') }, { can: false, text: t('layout.connectors.give-never') }],
    tag: { icon: 'maker', text: t('layout.connectors.give-maker', { publisher: item.publisher?.who || '—' }) },
  })
  function chips(item) {
    const who = el('div', 'skill-who')
    who.append(el('span', 'skill-who-label', t('layout.connectors.who')))
    const given = new Set((mine.given.find((g) => g.id === item.id) || {}).minions || [])
    for (const m of mine.minions) {
      const chip = el('button', 'skill-chip')
      chip.type = 'button'
      chip.textContent = m.name
      chip.style.setProperty('--chip-tint', m.color || 'var(--tint)')
      chip.setAttribute('aria-pressed', String(given.has(m.id)))
      if (m.blocked) {
        chip.disabled = true
        chip.classList.add('skill-chip-owned')
        chip.title = t('layout.connectors.blocked')
      }
      chip.addEventListener('click', async () => {
        const on = !given.has(m.id)
        const sure = on
          ? await confirmLimits(wrap, { ...giveLimits(item, m), face: m.emoji, tint: m.color, yesLabel: t('layout.give-yes') })
          : await confirmIn(wrap, t('layout.take-ask', { title: item.title, name: m.name }), t('layout.connectors.take-yes'))
        if (!sure) return
        const want = new Set(given)
        on ? want.add(m.id) : want.delete(m.id)
        chip.disabled = true
        try {
          await api('/api/connectors', { method: 'POST', body: JSON.stringify({ name: item.id, minions: [...want] }) })
          await load()
          say.textContent = on ? t('layout.connectors.given', { name: m.name }) : t('layout.connectors.taken', { name: m.name })
          paint()
        } catch (error) {
          say.textContent = error?.status ? error.message : t('layout.save-failed')
          chip.disabled = false
        }
      })
      who.append(chip)
    }
    return who
  }

  /* The connector's picture, fetched and checked by the panel (connectors.icon). Until it arrives, and
     when there is none, its first letter on a colour of its own. */
  function face(item) {
    const box = letterFace(item.id, item.title)
    const pic = new Image()
    pic.alt = ''
    pic.decoding = 'async'
    pic.loading = 'lazy'
    pic.addEventListener('load', () => { box.classList.add('has-pic') })
    pic.addEventListener('error', () => pic.remove())
    pic.src = `/api/connector-icon?id=${encodeURIComponent(item.id)}`
    box.append(pic)
    return box
  }

  function card(item) {
    const box = el('article', 'skill connector')
    const head = el('header', 'skill-head')
    const by = item.publisher?.who ? `${item.publisher.who}${item.publisher.how ? ` · ${item.publisher.how}` : ''}` : ''
    head.append(face(item), bidi(el('b', 'skill-name', item.title)), bidi(el('span', 'skill-from', by)))
    box.append(head)
    if (item.description) box.append(bidi(el('p', 'skill-desc', item.description)))
    const facts = el('div', 'skill-facts')
    facts.append(el('span', `skill-fact connector-kind connector-${item.kind}`, KIND[item.kind] || item.kind))
    if (item.updated) facts.append(el('span', 'skill-fact', t('layout.connectors.updated', { date: item.updated })))
    if (item.url) facts.append(bidi(el('span', 'skill-fact connector-url', new URL(item.url).host)))
    box.append(facts)
    if (item.kind === 'remote') box.append(chips(item))
    else if (item.kind === 'local') box.append(localPart(item))
    // Why it can't be given is its group's, and said once behind the group's, not on every card.
    return box
  }

  /* A local connector: downloaded and checked on request, never run -- it would run with
     all of their rights, so it waits for the isolated box. The report is what the user reads before that. */
  function report(r) {
    const box = el('div', 'local-report')
    box.append(el('b', null, `${r.package} ${r.version} · ${r.type === 'npm' ? 'npm' : 'PyPI'}`))
    for (const f of r.findings || []) {
      const row = el('span', `local-finding local-${f.level}`)
      row.append(el('i', null, f.level === 'ok' ? '✓' : f.level === 'bad' ? '✕' : '!'), bidi(el('span', null, f.text)))
      box.append(row)
    }
    for (const v of r.vulns || []) box.append(bidi(el('small', 'local-vuln', `${v.id}${v.summary ? ` — ${v.summary}` : ''}`)))
    box.append(el('p', 'skill-note', t('layout.connectors.checked-at', { at: r.at, why: r.why_not })))
    return box
  }

  function localPart(item) {
    const done = mine.checked?.find((r) => r.id === item.id)
    if (done) return report(done)
    const row = el('div', 'skill-who')
    const get = el('button', 'skill-get', t('layout.connectors.check'))
    get.type = 'button'
    get.addEventListener('click', async () => {
      get.disabled = true
      get.textContent = t('layout.connectors.checking')
      try {
        const r = await api('/api/connectors-local', { method: 'POST', body: JSON.stringify({ name: item.id }) })
        mine.checked = [...(mine.checked || []).filter((x) => x.id !== r.id), r]
        row.replaceWith(report(r))
      } catch (error) {
        say.textContent = error?.status ? error.message : t('layout.connectors.check-failed')
        get.disabled = false
        get.textContent = t('layout.connectors.check')
      }
    })
    row.append(get)       // that it is checked and not run is said once, behind the group's
    return row
  }

  function paint() {
    for (const b of tabs.children) b.setAttribute('aria-selected', String(b.dataset.tab === tab))
    search.hidden = tab !== 'library'
    if (tab === 'mine') {
      more.hidden = true
      const checked = (mine.checked || []).map((r) => ({ id: r.id, title: r.package, kind: 'local',
        publisher: { who: r.publisher || '', how: r.type === 'npm' ? 'npm' : 'PyPI' } }))
      const parts = []
      if (mine.given.length) parts.push(el('header', 'connector-group', t('layout.connectors.group-given')), ...mine.given.map(card))
      if (checked.length) parts.push(el('header', 'connector-group', t('layout.connectors.group-checked')), ...checked.map(card))
      list.replaceChildren(...(parts.length ? parts
        : [el('p', 'skills-empty', t('layout.connectors.mine-none'))]))
      return
    }
    // In groups by kind, ready to give first: the rest are there to be seen, not picked.
    const GROUPS = [['remote', t('layout.connectors.group-remote'), t('help.connectors.remote')],
                    ['needs-key', t('layout.connectors.group-needs-key'), t('help.connectors.needs-key')],
                    ['local', t('layout.connectors.group-local'), t('help.connectors.local')],
                    ['none', t('layout.connectors.group-none'), t('help.connectors.none')]]
    const fromRegistry = []
    if (!registryNote) {
      for (const [kind, title, hint] of GROUPS) {
        const inIt = found.filter((c) => c.kind === kind)
        if (!inIt.length) continue
        const head = el('header', 'connector-group')
        head.append(el('b', null, title), el('span', 'connector-count', String(inIt.length)), helpTip(title, hint))
        fromRegistry.push(head, ...inIt.map(card))
      }
    }
    list.replaceChildren(...(fromRegistry.length ? fromRegistry
      : [el('p', 'skills-empty', registryNote || t('layout.connectors.none-match'))]))
    more.hidden = !next || Boolean(registryNote)
  }

  async function find({ append = false } = {}) {
    const request = ++asking
    const words = search.value.trim()
    if (!append) { found = []; next = ''; registryNote = t('layout.connectors.searching'); paint() }
    more.disabled = true
    try {
      const out = await api(`/api/connectors-search?q=${encodeURIComponent(words)}${append && next ? `&cursor=${encodeURIComponent(next)}` : ''}`)
      if (request !== asking) return
      if (out.error) {
        say.textContent = out.error
        if (!append) { registryNote = out.error; paint() }
        return
      }
      found = append ? [...found, ...out.servers] : out.servers
      next = out.next || ''
      registryNote = ''
      const ready = found.filter((c) => c.kind === 'remote').length
      say.textContent = t('layout.connectors.found', { n: found.length, more: next ? t('layout.connectors.found-more') : '', ready })
      paint()
    } catch {
      if (request === asking) {
        say.textContent = t('layout.connectors.search-failed')
        if (!append) { registryNote = t('layout.connectors.search-failed'); paint() }
      }
    } finally {
      more.disabled = false
    }
  }

  async function load() {
    const data = await api('/api/connectors')
    mine = { given: data.given || [], minions: data.minions || [], checked: data.checked || [] }
  }

  for (const [id, label] of [['library', t('layout.connectors.tab-library')], ['mine', t('layout.connectors.tab-mine')]]) {
    const b = el('button', 'skills-tab', label)
    b.type = 'button'
    b.dataset.tab = id
    b.setAttribute('role', 'tab')
    b.addEventListener('click', () => { tab = id; paint() })
    tabs.append(b)
  }
  let typing = 0
  search.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(() => find(), 450) })
  search.addEventListener('keydown', (event) => { if (event.key === 'Enter') { clearTimeout(typing); find() } })
  more.addEventListener('click', () => find({ append: true }))
  paint()
  load().then(() => find()).catch(() => { say.textContent = t('layout.connectors.load-failed') })
  return wrap
}

/* Plugins: browse only. The two markets the tools keep on this machine, Anthropic's
   for Claude Code and OpenAI's for Codex. Installing is separate: a plugin brings code and hooks,
   and that needs its own check before anything of it runs. */
function pluginsPage(api) {
  const wrap = el('div', 'skills plugins')
  const bar = el('div', 'skills-bar')
  const tabs = el('div', 'skills-tabs')
  tabs.setAttribute('role', 'tablist')
  const search = el('input', 'skills-search')
  search.type = 'search'
  search.placeholder = t('layout.plugins.search-placeholder')
  search.setAttribute('aria-label', t('layout.plugins.search'))
  bar.append(tabs, search)
  const cats = el('div', 'plugin-cats')
  const say = el('p', 'skills-say')
  say.setAttribute('role', 'status')
  const list = el('div', 'skills-list')
  // What installs and what is refused: behind the help tip beside the search; a refused one says why.
  bar.append(helpTip(t('layout.menu.plugins'), t('help.plugins')))
  wrap.append(bar, cats, say, list)

  let all = []
  let installed = {}
  let family = []
  let refused = {}            // id -> why, after a check that said no
  let market = 'all'
  let cat = ''
  const MARKETS = [['all', t('layout.plugins.tab-all')], ['installed', t('layout.plugins.tab-installed')], ['anthropic', 'Anthropic'], ['openai', 'OpenAI']]

  function chips(p) {
    const who = el('div', 'skill-who')
    who.append(el('span', 'skill-who-label', t('layout.plugins.who')))
    const given = new Set(installed[p.id]?.minions || [])
    for (const m of family) {
      const chip = el('button', 'skill-chip', m.name)
      chip.type = 'button'
      chip.style.setProperty('--chip-tint', m.color || 'var(--tint)')
      chip.setAttribute('aria-pressed', String(given.has(m.id)))
      if (m.blocked) {
        chip.disabled = true
        chip.classList.add('skill-chip-owned')
        chip.title = t('layout.plugins.blocked')
      }
      chip.addEventListener('click', async () => {
        const on = !given.has(m.id)
        const said = on ? t('layout.plugins.give-ask', { title: p.title, name: m.name })
                        : t('layout.take-ask', { title: p.title, name: m.name })
        if (!await confirmIn(wrap, said, on ? t('layout.give-yes') : t('layout.plugins.take-yes'))) return
        const want = new Set(given)
        on ? want.add(m.id) : want.delete(m.id)
        chip.disabled = true
        try {
          await api('/api/plugins', { method: 'POST', body: JSON.stringify({ id: p.id, minions: [...want] }) })
          await load()
          say.textContent = on ? t('layout.plugins.given', { name: m.name }) : t('layout.plugins.taken', { name: m.name })
          paint()
        } catch (error) {
          say.textContent = error?.status ? error.message : t('layout.save-failed')
          chip.disabled = false
        }
      })
      who.append(chip)
    }
    return who
  }

  function card(p) {
    const box = el('article', 'skill')
    const head = el('header', 'skill-head')
    head.append(letterFace(p.title, p.title), bidi(el('b', 'skill-name', p.title)), el('span', 'skill-from', p.market))
    box.append(head)
    if (p.description) box.append(bidi(el('p', 'skill-desc', p.description)))
    const facts = el('div', 'skill-facts')
    facts.append(el('span', 'skill-fact', t('layout.plugins.for-tool', { tool: p.tool })))
    if (p.category) facts.append(bidi(el('span', 'skill-fact', p.category)))
    if (p.author) facts.append(bidi(el('span', 'skill-fact', p.author)))
    const counts = installed[p.id]?.counts
    if (counts) {
      const said = [['skills', 'layout.plugins.count-skills'], ['commands', 'layout.plugins.count-commands'], ['agents', 'layout.plugins.count-agents']]
        .filter(([k]) => counts[k]).map(([k, key]) => t(key, { n: counts[k] })).join(' · ')
      if (said) facts.append(el('span', 'skill-fact', said))
    }
    box.append(facts)
    if (installed[p.id]) {
      box.append(chips(p))
    } else if (refused[p.id]) {
      const no = el('div', 'plugin-refused')
      no.append(el('b', null, t('layout.plugins.refused')), ...refused[p.id].map((w) => el('span', null, w)))
      box.append(no)
    } else if (p.id.startsWith('anthropic:')) {
      const row = el('div', 'skill-who')
      const get = el('button', 'skill-get', t('layout.plugins.check'))
      get.type = 'button'
      get.addEventListener('click', async () => {
        get.disabled = true
        get.textContent = t('layout.plugins.checking')
        try {
          const out = await api('/api/plugins', { method: 'POST', body: JSON.stringify({ bring: p.id }) })
          if (out.ok) { await load(); say.textContent = t('layout.plugins.downloaded', { title: p.title }) }
          else { refused[p.id] = out.why || [t('layout.plugins.failed-check-reason')]; say.textContent = t('layout.plugins.failed-check', { title: p.title }) }
          paint()
        } catch (error) {
          say.textContent = error?.status ? error.message : t('layout.plugins.download-failed')
          get.disabled = false
          get.textContent = t('layout.plugins.check')
        }
      })
      row.append(get)
      box.append(row)
    } else {
      facts.append(el('span', 'skill-fact', t('layout.plugins.browse-only')))
    }
    return box
  }

  async function load() {
    const data = await api('/api/plugins')
    all = data.plugins || []
    family = data.minions || []
    installed = Object.fromEntries((data.installed || []).map((r) => [r.id, r]))
    if ((data.missing || []).length) say.textContent = t('layout.plugins.missing', { markets: data.missing.join(t('layout.plugins.missing-join')) })
  }

  function paint() {
    for (const b of tabs.children) b.setAttribute('aria-selected', String(b.dataset.tab === market))
    const words = search.value.trim().toLowerCase()
    const inMarket = all.filter((p) => market === 'all' || (market === 'installed' ? installed[p.id] : p.id.startsWith(`${market}:`)))
    const counts = {}
    for (const p of inMarket) if (p.category) counts[p.category] = (counts[p.category] || 0) + 1
    cats.replaceChildren(...Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([name, n]) => {
      const chip = el('button', 'skill-chip', `${name} ${n}`)
      chip.type = 'button'
      chip.dir = 'auto'
      chip.setAttribute('aria-pressed', String(cat === name))
      chip.addEventListener('click', () => { cat = cat === name ? '' : name; paint() })
      return chip
    }))
    const shown = inMarket.filter((p) => (!cat || p.category === cat)
      && (!words || `${p.title} ${p.description} ${p.author}`.toLowerCase().includes(words)))
    say.textContent = t('layout.plugins.count', { n: shown.length })
    // A long shelf drawn in one go is a long pause; the first 120 are enough to read, the search finds the rest.
    list.replaceChildren(...(shown.length ? shown.slice(0, 120).map(card) : [el('p', 'skills-empty', t('layout.plugins.none-match'))]))
  }

  for (const [id, label] of MARKETS) {
    const b = el('button', 'skills-tab', label)
    b.type = 'button'
    b.dataset.tab = id
    b.setAttribute('role', 'tab')
    b.addEventListener('click', () => { market = id; cat = ''; paint() })
    tabs.append(b)
  }
  search.addEventListener('input', paint)
  list.replaceChildren(el('p', 'skills-empty', t('layout.plugins.loading')))
  load().then(paint).catch(() => { say.textContent = t('layout.plugins.load-failed') })
  return wrap
}

export function mountLayout({ book, api, getCurrent, getVisual, fillFiles, openBook, settingsOpen, chooser, userName = t('layout.menu.you'),
                              onConversation, approvals = null, askAgent = () => {}, doingOf = () => '' }) {
  const body = document.body
  body.classList.add('layout')

  /* ---- left panel ---- */
  const left = el('aside', 'rail rail-left')
  left.setAttribute('aria-label', t('layout.menu.aria'))
  const nav = el('nav', 'rail-nav')
  const navItem = (id, label) => {
    const b = el('button', 'rail-nav-item')
    b.type = 'button'
    b.dataset.page = id
    b.innerHTML = `${svg(ICONS[id])}<span>${label}</span>`
    // A name of its own, so the item still has one when the menu shrinks to icons and its text hides
    // (video: was the one item in the menu without it).
    b.setAttribute('aria-label', label)
    return b
  }
  /* The agent's own pages (ui/rail.js): made once, and each agent's rail says which
     are shown and in what order -- applyRail, on every change of minion, of the board and of the
     developer mode. Plugins, connectors and skills are a programming agent's, or everyone's in the
     developer mode. */
  // "My profile": what this agent keeps about them -- every agent has one.
  const pageItems = {
    plugins: navItem('plugins', t('layout.menu.plugins')),
    connectors: navItem('connectors', t('layout.menu.connectors')),
    skills: navItem('skills', t('layout.menu.skills')),
    work: navItem('work', t('layout.menu.work')),
    files: navItem('files', t('layout.menu.files')),
    profile: navItem('profile', t('layout.menu.my-profile')),
  }
  const { profile: profileItem } = pageItems
  for (const railItem of Object.values(pageItems)) railItem.hidden = true
  nav.append(...Object.values(pageItems))
  let developer = false     // the settings switch, read below and told by settings.js
  // The notebook, when it is put away and the menu is open: its way back is here.
  const bookInMenu = el('button', 'rail-nav-item rail-book-open')
  bookInMenu.type = 'button'
  bookInMenu.innerHTML = `${svg(ICONS.book)}<span>${t('layout.menu.notebook')}</span>`
  bookInMenu.setAttribute('aria-label', t('layout.menu.notebook'))
  nav.prepend(bookInMenu)
  /* Making a minion, under the notebook. The old corner button
     went with the old layout and nothing replaced it, so the only
     way to start one was for a minion to ask first. The page it opens is in
     ui/newborn.js; the press that writes is still the server's. */
  const newbornItem = navItem('newborn', t('layout.menu.newborn'))
  bookInMenu.after(newbornItem)
  /* Home, while a page fills the screen: the menu is a column of icons then, and this is its first. */
  const homeItem = el('button', 'rail-nav-item rail-home')
  homeItem.type = 'button'
  homeItem.innerHTML = `${svg(ICONS.home)}<span>${t('layout.menu.home')}</span>`
  homeItem.setAttribute('aria-label', t('layout.menu.home'))
  nav.prepend(homeItem)
  // In the column of icons the words are gone, so each says its name on hover.
  for (const b of nav.children) b.title = b.textContent.trim()
  /* The permissions screen is a
     setting of one minion, so it belongs in that minion's settings and in the moment right after a
     birth -- not in the outer menu beside Plugins and Files, which is where the program's own pages
     live. It is opened from ui/settings.js now, and by ui/newborn.js when a minion first exists. */

  const newChat = el('button', 'rail-new')
  newChat.type = 'button'
  newChat.innerHTML = `${svg(ICONS.plus)}<span>${t('layout.menu.new-chat')}</span>`

  const chatsHead = el('div', 'rail-chats-head')
  const chatsOwner = el('b')
  chatsHead.append(el('span', null, t('layout.chats.title')), chatsOwner)
  const chats = el('ol', 'rail-chats')
  const soon = el('p', 'rail-soon', '')
  /* Which way the list runs on past what is shown; layout.css fades that end. Written
     only when it changes, so scrolling does not touch the style on every frame. */
  const fadeChats = () => {
    const room = chats.scrollHeight - chats.clientHeight
    const want = `${chats.scrollTop > 1 ? 'up ' : ''}${room - chats.scrollTop > 1 ? 'down' : ''}`.trim()
    if (chats.dataset.more !== want) chats.dataset.more = want
  }
  chats.addEventListener('scroll', fadeChats, { passive: true })
  // The rail growing or shrinking changes what fits; the list changing is told below, in refreshChats.
  new ResizeObserver(fadeChats).observe(chats)

  const foot = el('div', 'rail-foot')
  const gear = el('button', 'rail-gear')
  gear.type = 'button'
  gear.setAttribute('aria-label', t('layout.menu.settings'))
  gear.innerHTML = svg(ICONS.gear, 17)
  gear.addEventListener('click', () => settingsOpen?.click())
  const user = el('button', 'rail-user')
  user.type = 'button'
  user.title = t('layout.menu.profile')
  const avatar = el('span', 'rail-avatar', userName.slice(0, 1))
  user.append(avatar, el('span', 'rail-user-name', userName), el('small', null, t('layout.menu.profile')))
  user.addEventListener('click', () => settingsOpen?.click())
  foot.append(user, gear)   // the gear at the panel's left end
  left.append(nav, newChat, chatsHead, chats, soon, foot)

  /* ---- handles ---- */
  const handle = (side, label) => {
    const b = el('button', `rail-handle rail-handle-${side}`)
    b.type = 'button'
    b.setAttribute('aria-label', label)
    b.innerHTML = svg(side === 'left' ? ICONS.chevronLeft : ICONS.chevronRight, 14)
    return b
  }
  const leftHandle = handle('left', t('layout.handle.hide-menu-left'))
  const rightHandle = handle('right', t('layout.handle.hide-notebook'))

  /* ---- centre page: plugins, connectors, files ---- */
  const page = el('section', 'center-page win')
  page.hidden = true
  const pageHead = el('header', 'center-page-head')
  const pageTitle = el('b')
  const pageClose = el('button', 'center-page-close')
  pageClose.type = 'button'
  pageClose.setAttribute('aria-label', t('layout.close'))
  pageClose.innerHTML = svg(ICONS.close)
  /* The page fills the screen and the conversation is a drawer over it:
     this opens and shuts it, and carries the agent's working mark while the drawer is shut. */
  const pageChat = el('button', 'center-page-chat')
  pageChat.type = 'button'
  pageChat.title = t('layout.menu.notebook')
  pageChat.setAttribute('aria-label', t('layout.menu.notebook'))
  pageChat.setAttribute('aria-pressed', 'false')
  pageChat.innerHTML = `${svg(ICONS.chat)}<i class="center-page-busy" aria-hidden="true"></i>`
  const pageTools = el('span', 'center-page-tools')
  pageTools.append(pageChat, pageClose)
  pageHead.append(pageTitle, pageTools)
  const pageBody = el('div', 'center-page-body')
  page.append(pageHead, pageBody)

  const permission = document.getElementById('ask')
  const permissionHome = permission?.parentNode
  function placePermission() {
    if (!permission || !permissionHome) return
    const inChat = body.classList.contains('paged')
    if (inChat) {
      if (permission.parentNode !== book.el) book.el.insertBefore(permission, document.getElementById('status-line') || document.getElementById('say'))
      permission.classList.add('ask-in-chat')
      if (!permission.hidden) chatDrawer(true)
    } else {
      if (permission.parentNode !== permissionHome) permissionHome.append(permission)
      permission.classList.remove('ask-in-chat')
    }
  }

  let filesHome = null     // where the files view lives in the notebook, to put it back
  function putFilesBack() {
    if (!filesHome) return
    const view = book.files?.el
    if (view) {
      filesHome.parent.insertBefore(view, filesHome.next)
      view.hidden = book.panel !== 'files'
    }
    filesHome = null
  }
  // Moving from one page to another swaps what is inside and leaves the window where it is; only
  // opening and shutting move it (ui/windows.js).
  // `from`: a draft to carry on with, on the creation page -- the same way back the
  // first run gives (firstrun.js), so the draft is picked up where it was left, not started again.
  function openPage(id, { from } = {}) {
    putFilesBack()
    for (const b of nav.children) b.classList.toggle('on', b.dataset.page === id)
    pageTitle.textContent = { plugins: t('layout.menu.plugins'), connectors: t('layout.menu.connectors'), skills: t('layout.menu.skills'), files: t('layout.menu.files'), newborn: t('layout.menu.newborn'),
                             profile: t('layout.menu.my-profile'), work: t('layout.menu.work') }[id]
    if (id === 'newborn') {
      pageBody.replaceChildren(newbornPage(api, { onMade: born, from }))
    } else if (id === 'skills') {
      pageBody.replaceChildren(skillsPage(api))
    } else if (id === 'connectors') {
      pageBody.replaceChildren(connectorsPage(api))
    } else if (id === 'plugins') {
      pageBody.replaceChildren(pluginsPage(api))
    } else if (id === 'profile') {
      const who = getCurrent()?.id
      if (who) pageBody.replaceChildren(profilePage(api, who, getCurrent()?.name))
    } else if (id === 'work') {
      const who = getCurrent()?.id
      if (who) pageBody.replaceChildren(workArea(api, who, { name: getCurrent()?.name, cwd: getCurrent()?.cwd }))
    } else if (id === 'files') {
      const view = book.files?.el
      const who = getCurrent()?.id
      if (view && who) {
        filesHome = { parent: view.parentNode, next: view.nextSibling, hidden: view.hidden }
        view.hidden = false
        pageBody.replaceChildren(view)
        fillFiles?.(who)
      }
    }
    showWindow(page)
    body.classList.add('paged')
    place()
  }
  function closePage() {
    // The files view stays in the page until the page has faded, then goes home.
    hideWindow(page, putFilesBack)
    body.classList.remove('paged')
    chatDrawer(false)
    for (const b of nav.children) b.classList.remove('on')
    place()
  }
  function chatDrawer(on) {
    // The drawer hangs under the page's head, so the button that opened it stays there to shut it.
    if (on) body.style.setProperty('--drawer-top', `${Math.round(pageHead.getBoundingClientRect().bottom + 8)}px`)
    body.classList.toggle('chat-drawer', on)
    pageChat.setAttribute('aria-pressed', String(on))
  }
  // The same button shuts it.
  pageChat.addEventListener('click', () => {
    if (body.classList.contains('chat-drawer')) chatDrawer(false)
    else openConversation()
  })
  // The drawer lies over the page's own button, so a press on the page outside it shuts it.
  page.addEventListener('pointerdown', (event) => {
    if (body.classList.contains('chat-drawer') && !pageChat.contains(event.target)) chatDrawer(false)
  })
  homeItem.addEventListener('click', closePage)

  /* A minion was just made: shut the page and go stand in front of it.

     Until now the page stayed open over a minion that already existed, and the user had to close it
     themselves and then find the new face in the row. The making is finished, so the page has
     nothing left to be.

     The line saying what it was granted is inside that page, so the page is held open long
     enough to read it -- one short line, not a wait -- and only then closed. A draft is not
     somewhere to go: it is deliberately unfinished, and the user is still working on it.

     Going there is a press on its own face in the row, rather than a second way of switching
     minions living here: the row is the switch, and one of those is enough. The face may not
     be in the row yet -- the server's `family` event lands a moment after the POST answers --
     so the card is waited for rather than a delay guessed at. */
  const READ_MS = 1600
  function born(made) {
    const id = made?.id
    if (!id || made?.draft) return
    setTimeout(() => {
      closePage()
      if (!family) return
      const press = () => {
        const card = family.querySelector(`.kin[data-id="${CSS.escape(id)}"]`)
        if (!card) return false
        card.click()
        return true
      }
      if (press()) return
      const stop = () => { watch.disconnect(); clearTimeout(giveUp) }
      const watch = new MutationObserver(() => { if (press()) stop() })
      watch.observe(family, { childList: true, subtree: true })
      // If the face never arrives, stop watching rather than hold a live observer for the
      // rest of the session. The minion is made either way; it is only the walk there that
      // did not happen.
      const giveUp = setTimeout(stop, 8000)
    }, READ_MS)
  }
  // the pages only: the notebook's button is in the same list and opened an empty page besides
  for (const b of nav.querySelectorAll('[data-page]')) b.addEventListener('click', () => (b.classList.contains('on') ? closePage() : openPage(b.dataset.page)))
  pageClose.addEventListener('click', closePage)
  // Escape shuts the drawer first, then the page.
  addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !isShown(page)) return
    if (body.classList.contains('chat-drawer')) chatDrawer(false)
    else closePage()
  })

  /* The menu for the minion on screen: its pages, in its order. Appending moves a node, so the
     notebook and the making of a minion stay on top. A page left open that the switch just hid is
     shut -- it would otherwise be a page with no way back to it in the menu. */
  const workShortcut = el('button', 'book-icon')
  workShortcut.type = 'button'
  workShortcut.hidden = true
  workShortcut.innerHTML = svg(ICONS.work, 15)
  workShortcut.title = t('layout.menu.work')
  workShortcut.setAttribute('aria-label', t('layout.menu.work'))
  workShortcut.addEventListener('click', () => { if (developer) openPage('work') })
  book.el.querySelector('.book-tools')?.prepend(workShortcut)
  function applyRail(minion = getCurrent()) {
    const shown = railPages(minion?.rail, { developer })
    book.setDeveloper?.(developer)
    workShortcut.hidden = !developer
    const content = minion?.rail?.some((p) => ['posts', 'schedule', 'overview'].includes(p))
    pageItems.work.querySelector('span').textContent = content ? t('layout.menu.sandbox') : t('layout.menu.work')
    for (const [id, railItem] of Object.entries(pageItems)) railItem.hidden = !shown.includes(id)
    for (const id of shown) nav.append(pageItems[id])
    if (isShown(page) && Object.values(pageItems).some((railItem) => railItem.hidden && railItem.classList.contains('on'))) closePage()
  }
  api('/api/developer').then((r) => { developer = r?.on === true; applyRail() }).catch(() => { /* stays off */ })
  document.addEventListener('developer-mode', (e) => { developer = e.detail?.on === true; applyRail() })

  /* ---- family capsule with arrows ---- */
  const familyRow = document.querySelector('.family-row')
  const family = document.getElementById('family')
  const capsule = el('div', 'family-capsule')
  const prev = el('button', 'family-arrow')
  prev.type = 'button'
  prev.setAttribute('aria-label', t('layout.family.prev'))
  prev.innerHTML = svg(rtl ? ICONS.chevronRight : ICONS.chevronLeft, 14)
  const next = el('button', 'family-arrow')
  next.type = 'button'
  next.setAttribute('aria-label', t('layout.family.next'))
  next.innerHTML = svg(rtl ? ICONS.chevronLeft : ICONS.chevronRight, 14)
  const track = el('div', 'family-track')
  if (familyRow && family) {
    track.append(family)
    capsule.append(prev, track, next)
    familyRow.replaceChildren(capsule)
  }
  // where it lives; in full screen place() moves it, and the notices, into the notebook (.book-top)
  const bookTop = el('div', 'book-top')
  const familyHome = familyRow && family ? { parent: familyRow.parentNode, next: familyRow.nextSibling } : null
  // RTL: scrollLeft runs from 0 at the right edge into negative numbers; LTR from 0 at the left
  // into positive ones. Either way the row starts at 0, so "back" is toward it.
  const stepBy = () => Math.max(120, track.clientWidth * 0.6) * (rtl ? 1 : -1)
  prev.addEventListener('click', () => track.scrollBy({ left: stepBy(), behavior: 'smooth' }))
  next.addEventListener('click', () => track.scrollBy({ left: -stepBy(), behavior: 'smooth' }))
  // The track only clips when the row is too long for it: clipping always would cut off the card that
  // names a minion, which hangs below the row.
  function paintArrows() {
    const overflow = family.scrollWidth > track.clientWidth + 2
    const room = Math.max(0, family.scrollWidth - track.clientWidth)
    const at = Math.abs(track.scrollLeft)
    capsule.classList.toggle('scrolls', overflow)
    prev.disabled = !overflow || at < 2
    next.disabled = !overflow || at > room - 2
  }
  track.addEventListener('scroll', paintArrows, { passive: true })
  new ResizeObserver(paintArrows).observe(track)
  new MutationObserver(() => {
    paintArrows()
    track.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'smooth' })
  }).observe(family, { childList: true, subtree: true, attributes: true, attributeFilter: ['aria-current'] })

  /* ---- the notebook as the right panel, the composer inside it ---- */
  book.el.classList.add('rail', 'rail-right')
  const form = document.getElementById('say')
  const field = document.getElementById('field')
  const composer = el('div', 'composer-row')
  let fit = () => {}
  if (form && field) {
    form.hidden = false
    form.classList.add('composer')
    const send = form.querySelector('.send')
    const attach = el('button', 'composer-btn')
    attach.type = 'button'
    attach.setAttribute('aria-label', t('layout.composer.attach'))
    attach.title = t('layout.composer.attach')
    attach.innerHTML = svg(ICONS.attach)
    attach.addEventListener('click', () => chooser?.click())
    const voice = document.getElementById('voice-mode')
    if (voice) {
      voice.className = 'composer-btn composer-mic'
      // One control with two states, not two buttons -- told apart by the light
      // round the mark, not by a word on it. The tip says which (app.js paintListen).
      voice.innerHTML = svg(ICONS.mic)
    }
    const spacer = el('span', 'composer-spacer')
    const account = null      // replaced by the usage ring below; the old meter keeps feeding it
    const model = document.getElementById('model')
    const effort = document.getElementById('effort')
    const driver = document.getElementById('driver')
    const reply = document.getElementById('reply-voice')
    if (reply) reply.className = 'composer-btn composer-reply'
    // Right to left: send · model · thinking · tool · usage … speaker · attach · mic.
    if (send) composer.append(send)
    const now = form.querySelector('.send-now')
    if (now) composer.append(now)
    if (model) composer.append(model)
    if (effort) composer.append(effort)
    if (driver) composer.append(driver)
    composer.append(usageRing(), spacer)
    if (reply) composer.append(reply)
    composer.append(attach)
    if (voice) composer.append(voice)
    form.append(composer)
    // One line, always: what does not fit goes into instead of a second line.
    // The first to leave is the one reached for least; send and the mic never leave.
    makeOverflow({ row: composer, before: spacer, watch: [now].filter(Boolean),
                   movable: [driver, reply, attach, composer.querySelector('.usage'), model, effort].filter(Boolean) })
    book.el.append(form)
    // The status line sits just above the box, outside it (statusline.js).
    const statusLine = document.getElementById('status-line')
    if (statusLine) form.before(statusLine)

    // Grows with what is written, then scrolls; the conversation gives way above it.
    fit = () => {
      field.style.height = 'auto'
      const max = 190
      const want = Math.max(26, field.scrollHeight)
      field.style.height = `${Math.min(want, max)}px`
      field.classList.toggle('overflow', want > max)
      const pageEl = book.el.querySelector('.conversation-page')
      if (pageEl && !pageEl.hidden) pageEl.scrollTop = pageEl.scrollHeight
    }
    field.addEventListener('input', fit)
    // Enter sends, Shift+Enter is a new line.
    field.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault()
        form.requestSubmit()
      }
    })
    form.addEventListener('submit', () => requestAnimationFrame(fit))
    fit()
  }

  // The notebook is the right panel now: it is put away with its handle, never closed. Every path in
  // app.js that used to close it (Escape, a calendar suggestion, a drop) finds it staying.
  book.el.querySelector('.book-shut')?.remove()
  book.hide = () => {}

  // No / in the header: while a turn runs, the send button
  // turns into a square and a press stops it -- the sphere's own press, so thinking stops the run and
  // speaking cuts the voice.
  book.el.querySelector('.workspace-actions')?.remove()
  const stage = document.getElementById('stage')
  // The drawer's button on a full page carries the working mark, so a run asked for from the page
  // ("Ask for ideas") shows without opening the drawer.
  const paintPageBusy = () => pageChat.classList.toggle('busy', stage?.dataset.working === 'true' || stage?.dataset.state === 'thinking')
  if (stage) new MutationObserver(paintPageBusy).observe(stage, { attributes: true, attributeFilter: ['data-working', 'data-state'] })
  const send = form?.querySelector('.send')
  const ARROW = svg('<path d="M5 10h10M11 6l4 4-4 4"/>')
  // The square only -- no word beside it, and the button keeps the minion's own colour.
  // `data-working`/`data-speaking` are watched too, so the square appears for
  // a turn that is running without the stage having changed `data-state`.
  const SQUARE = '<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><rect x="5.5" y="5.5" width="9" height="9" rx="2" fill="currentColor"/></svg>'
  const running = () => stage?.dataset.working === 'true' || stage?.dataset.speaking === 'true' || ['thinking', 'speaking'].includes(stage?.dataset.state)
  let wasRunning = null
  const paintSend = () => {
    const isRunning = running()
    if (!send || isRunning === wasRunning) return
    wasRunning = isRunning
    send.classList.toggle('stop', wasRunning)
    send.innerHTML = wasRunning ? SQUARE : ARROW
    send.setAttribute('aria-label', wasRunning ? t('layout.composer.stop') : t('layout.composer.send'))
    send.title = wasRunning ? t('layout.composer.stop') : ''
  }
  const post = (path, body = '{}') => { try { api?.(path, { method: 'POST', body })?.catch?.(() => {}) } catch {} }
  send?.addEventListener('click', (event) => {
    if (!running()) return
    event.preventDefault()
    event.stopPropagation()
    // Never through the sphere: while the microphone is open its click means "send what I said".
    if (stage?.dataset.working === 'true' || stage?.dataset.state === 'thinking') {
      post('/api/stop', JSON.stringify({ minion: getCurrent?.()?.id }))
    }
    if (stage?.dataset.speaking === 'true' || stage?.dataset.state === 'speaking') post('/api/interrupt')
  })
  if (stage) new MutationObserver(paintSend).observe(stage, { attributes: true, attributeFilter: ['data-state', 'data-working', 'data-speaking'] })
  paintSend()
  /*: beside the square, while the minion works and something is
     written. Enter still hands the words to the run as it goes; this one stops the run for them. The
     press is a submit, and app.js reads which button it came from. */
  const now = form?.querySelector('.send-now')
  if (now) {
    now.innerHTML = svg('<path d="M4.5 6v8"/><path d="M8 10h8M12.5 6.5 16 10l-3.5 3.5"/>')
    const paintNow = () => {
      now.hidden = !(stage?.dataset.working === 'true' && form.classList.contains('ready'))
    }
    if (stage) new MutationObserver(paintNow).observe(stage, { attributes: true, attributeFilter: ['data-working'] })
    new MutationObserver(paintNow).observe(form, { attributes: true, attributeFilter: ['class'] })
    paintNow()
  }

  /* ---- the tab strip: one sliding mark under the chosen tab, ---- */
  const tabs = book.el.querySelector('.book-tabs')
  if (tabs) {
    const mark = el('span', 'book-tab-mark')
    const slide = () => {
      if (!mark.isConnected) tabs.append(mark)
      const on = tabs.querySelector('[aria-selected="true"]')
      mark.hidden = !on
      if (!on) return
      mark.style.width = `${on.offsetWidth}px`
      mark.style.transform = `translate(${on.offsetLeft}px, ${on.offsetTop}px)`
    }
    new MutationObserver(() => requestAnimationFrame(slide)).observe(tabs, { childList: true, subtree: true, attributes: true, attributeFilter: ['aria-selected'] })
    new ResizeObserver(slide).observe(tabs)
    requestAnimationFrame(slide)
  }

  /* ---- place everything ---- */
  document.body.append(left, leftHandle, rightHandle, page)

  /* The space between a panel and the window's edge belongs to the look (--rail-gap, ui/looks/): 14 for
     the floating panels, 0 where the panels are edges stuck to the sides. Read from the stylesheet, and
     again whenever the look changes (below), so the numbers here and the CSS never disagree. */
  const readGap = () => {
    const v = parseFloat(getComputedStyle(body).getPropertyValue('--rail-gap'))
    return Number.isFinite(v) ? v : 14
  }
  let GAP = readGap()

  /* ---- where the panels sit ----
     Drag the notebook to the left, the middle or the right, and the menu to either side, by the bar at
     their top; the one already there makes way. The ball goes to the widest stretch nothing covers and
     takes the size that stretch allows. The places are kept in the panel's settings (/api/layout), the
     open/closed state stays where it was (this browser). */
  const PLACES = { menu: ['left', 'right'], book: ['left', 'center', 'right'] }
  const slot = { menu: 'left', book: 'right' }
  const panelOf = { menu: left, book: book.el }
  const isOpen = (name) => !body.classList.contains(name === 'menu' ? 'left-off' : 'right-off')
  /* Sizes: the notebook is pulled wider or narrower by its inner edge, or by either when
     it is in the middle. The edge you pull moves; the other stays where it is. At least 320 px, up to the
     menu. The menu is one fixed width, not pulled.
     Pulled to within SNAP of the menu, the notebook closes the gap and the two are one panel; pulled back
     past SNAP, it lets go. The width lives for this window, like it always did. */
  const SNAP = 96
  // However wide the panels get, the ball keeps at least this much, so it does not get too small:
  // the notebook takes up to 80% of the screen and the ball has 20%. The full-screen button is for more.
  const ballRoom = () => 0.2 * innerWidth
  let full = false                            // the notebook fills the window; the ball sits on the mic
  const LIMIT = { book: [320, Infinity] }
  // The narrowest a page between the panels is still a column worth reading. Below it the page stops
  // squeezing and lies over them (`page-over` in place()), and it is also where the notebook's edge
  // stops while a page is open, so it cannot cover the page and fill the screen.
  const PAGE_MIN = 620
  /* A page fills the screen: the designs were
     drawn for the whole width, and between the two panels they had 670px and fell back to their phone
     shapes. On a phone-sized window the page was already the whole screen (page-over), and stays so. */
  const ICON_RAIL = 60
  const pageFull = () => body.classList.contains('paged') && innerWidth > 720
  const ask = { book: null }                  // what the edges asked for; null = the stylesheet's
  const base = { menu: left.offsetWidth || 264, book: 490 }
  let bookOff = 0                             // the middle notebook, moved off-centre by its edges
  let closeBy = 'size'                        // joined by pulling an edge, or by carrying the notebook
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v))

  // Where both panels are and how wide, after limits and joining: {menu: {x, w}, book: {x, w}, join}.
  function geom() {
    const W = innerWidth, mOpen = isOpen('menu'), bOpen = isOpen('book')
    const room = full && bOpen ? 0 : ballRoom()
    // The menu is one width, always -- but a column
    // of icons while a page fills the screen.
    let mw = pageFull() ? ICON_RAIL : base.menu
    let bw = clamp(full && bOpen ? Infinity : ask.book ?? base.book, LIMIT.book[0], Math.max(LIMIT.book[0], W - 2 * GAP - room - (mOpen ? mw : 0)))
    if (full && bOpen) {
      const mx = slot.menu === 'left' ? GAP : W - GAP - mw
      const bx = !mOpen ? GAP : slot.menu === 'left' ? mx + mw : GAP
      return { menu: { x: mx, w: mw }, book: { x: bx, w: bw }, join: mOpen ? (slot.menu === 'left' ? 'menu-book' : 'book-menu') : '' }
    }
    let mx = slot.menu === 'left' ? GAP : W - GAP - mw
    let bx
    if (slot.book === 'left') bx = GAP
    else if (slot.book === 'right') bx = W - GAP - bw
    else {
      // up to the menu's edge, no gap: that close, it joins it anyway
      const lo = mOpen && slot.menu === 'left' ? mx + mw : GAP
      const hi = mOpen && slot.menu === 'right' ? mx : W - GAP
      bx = Math.max(lo, Math.min((W - bw) / 2 + bookOff, hi - bw))
    }
    let join = ''
    if (mOpen && bOpen) {
      const menuFirst = mx < bx
      const gap = menuFirst ? bx - (mx + mw) : mx - (bx + bw)
      if (gap < SNAP) {
        join = menuFirst ? 'menu-book' : 'book-menu'
        // the notebook closes it -- moved over, or wider; the menu keeps its width
        if (slot.book === 'center' && closeBy === 'move') bx += menuFirst ? -gap : gap
        else { bw += gap; if (menuFirst) bx -= gap }
      }
    }
    return { menu: { x: mx, w: mw }, book: { x: bx, w: bw }, join }
  }
  const wide = (name) => geom()[name].w
  const xOf = (name) => geom()[name].x
  const joined = () => geom().join

  // The widest stretch of window no open panel covers: {l, r}.
  function edges() {
    // A page filling the screen has the notebook as a drawer over it, so only the menu takes room.
    const spans = Object.keys(slot).filter(isOpen).filter((n) => !(n === 'book' && pageFull()))
      .map((n) => { const x = xOf(n); return [x, x + wide(n)] })
      .sort((p, q) => p[0] - q[0])
    let best = { l: 0, r: 0 }, at = 0
    for (const [x0, x1] of spans) { if (x0 - at > best.r - best.l) best = { l: at, r: x0 }; at = Math.max(at, x1 + GAP) }
    if (innerWidth - at > best.r - best.l) best = { l: at, r: innerWidth }
    return best
  }

  /* The hide handles. One rule, whatever the panels do, so they do not jump left and right:
       open on the panel's edge towards the ball -- joined, the menu's is the seam, the notebook's the
               far edge, so they never meet;
       closed at the window's edge on the panel's home side: the menu's side, the notebook's side, and
               for the notebook in the middle the side the menu is not on -- so the two never meet either.
     The arrow points where the panel goes: to its home side to hide, back from it to come back. */
  const homeOf = (name) => name === 'menu' ? slot.menu
    : slot.book === 'center' ? (slot.menu === 'left' ? 'right' : 'left') : slot.book
  function placeHandle(h, name) {
    const p = geom()[name], open = isOpen(name), home = homeOf(name)
    let hx
    // The notebook has no arrow: its button is in the menu, or with the menu closed an icon in the corner -- in its own bar
    // while it is open (.book-hide-btn), on its own once it is put away. Here it only shrinks into it.
    if (name === 'book') { dock(h); return }
    h.classList.remove('as-dock', 'in-menu')
    if (!open) hx = home === 'left' ? 8 : innerWidth - 30
    else {
      const { l, r } = edges()
      hx = (l + r) / 2 > p.x + p.w / 2 ? p.x + p.w - 11 : p.x - 11
    }
    const pointsLeft = open ? home === 'left' : home === 'right'
    const drawnLeft = h === leftHandle
    h.style.setProperty('--hx', `${Math.round(hx)}px`)
    h.style.setProperty('--flip', pointsLeft === drawnLeft ? '1' : '-1')
  }

  /* Put away, the notebook shrinks into an icon at the top right, rather than closing across a
     whole side: left of the menu when the menu is there, under the family when they are in the
     way. Its handle is that icon; pressed, the notebook grows back out of it. */
  function dock(h) {
    // the menu open: the notebook's button is inside it, and it shrinks into that
    if (isOpen('menu')) {
      h.classList.remove('as-dock'); h.classList.add('in-menu')
      const r = bookInMenu.getBoundingClientRect()
      body.style.setProperty('--dock-x', `${Math.round(r.left + 18)}px`)
      body.style.setProperty('--dock-y', `${Math.round(r.top + r.height / 2)}px`)
      return
    }
    h.classList.remove('in-menu')
    // everything put away: its own icon, at the top of the side it went to
    const S = 40, m = geom().menu
    let x = homeOf('book') === 'left' ? GAP : innerWidth - GAP - S
    let y = GAP
    const fam = document.querySelector('.family-row')?.getBoundingClientRect()
    if (fam && fam.width && fam.left < x + S && fam.right > x && fam.top < y + S) y = Math.round(fam.bottom + 8)
    // open, the icon is the one in its bar, and this one only says where it will shrink to
    h.classList.toggle('as-dock', !isOpen('book'))
    h.classList.toggle('in-menu', isOpen('book'))
    h.style.setProperty('--hx', `${Math.round(x)}px`)
    h.style.setProperty('--dock-y', `${y}px`)
    h.style.setProperty('--flip', '1')
    body.style.setProperty('--dock-x', `${Math.round(x + S / 2)}px`)
    body.style.setProperty('--dock-y', `${Math.round(y + S / 2)}px`)
  }

  // Full screen: the room stays where it is and keeps moving; the ball alone goes small onto the mic
  // button and is the mic from there -- a press still talks, and it still moves with the voice
  // It is a second small scene (glass.js setMini), drawn in .mini-ball over the mic.
  const mic = () => document.getElementById('voice-mode')
  let miniHost = null
  let leaving = 0                             // when the flight back began, while it flies
  let room = { shift: 0, k: 1 }               // where the big ball goes when full screen ends (place())
  /* The flight between the big ball and the mic: the user sees the ball go from its place to
     the mic, and back. The small scene is drawn over the whole window, so the ball is sharp at every size on the way: it
     starts where the big one is, and flies to the mic on the jelly's own springs -- or back to where the
     big one is headed, and only there does the big one take over again. */
  const bigBall = () => ({ x: innerWidth / 2 + room.shift, y: innerHeight / 2, d: 0.418 * innerHeight * room.k })
  // A little over the button, so it does not reach the buttons beside it (bigger, it sat above the
  // mic and covered the attachments). Never expand if the button widens.
  const micBall = (r) => {
    const size = Math.min(r.width, r.height) || 32
    return { x: r.left + size / 2, y: r.top + r.height / 2, d: size * 1.15 }
  }
  function miniBall() {
    const on = full && isOpen('book')
    body.classList.toggle('book-full', on)
    const v = getVisual()
    if (!on) {
      if (miniHost && !leaving && !fading) {
        leaving = performance.now(); v?.settleFlight?.(true); v?.flyTo?.(v.ballAt?.() || bigBall())
      }
      return
    }
    const m = mic()
    if (!m || !v?.setMini || !v.flyTo) return
    leaving = 0                                // turned back mid-flight: it just flies to the mic again
    v.settleFlight?.(false)
    if (fading) dropMini()                     // back while it was fading out: a fresh one from the big ball
    if (!miniHost) {
      const from = v.ballAt?.() || bigBall()
      miniHost = el('div', 'mini-ball'); body.append(miniHost); v.setMini(miniHost)
      v.flyTo(from, true)
      trackMic()
    }
    v.flyTo(micBall(m.getBoundingClientRect()))
  }
  // The mic moves without the window resizing -- the notebook growing, the composer wrapping -- so while
  // the small ball is out, it follows it; and on the way back, it hands over once it has arrived.
  /* The hand-over at the end of the way back. Without care, two things jump the moment the ball
     comes to rest: the big ball leans after the mouse, up to 24 px, and the
     small one was headed for where it would be without the lean; and the big one has its halo and the
     room's light, the small one was the ball alone. So on the way back the small one follows where the big
     one really is, frame by frame; off the panels it draws the whole scene, as the big one does; and at
     the end the big one takes its motion as it is and the small one goes (glass.js showBall). */
  let micAt = '', fading = 0                  // fading: the timer id behind the small one's exit, or 0
  function dropMini() {
    clearTimeout(fading); fading = 0; micAt = ''
    getVisual()?.setMini?.(null); miniHost?.remove(); miniHost = null
  }
  function trackMic() {
    if (!miniHost || fading) { micAt = ''; return }
    const v = getVisual()
    // Where the panels are this frame: the small one draws the whole scene everywhere else, the same
    // picture as the big scene under it, and only the ball over them (glass-shaders.js aloneRing).
    v?.setHoles?.(Object.keys(panelOf).filter(isOpen).map((n) => panelOf[n].getBoundingClientRect()))
    if (leaving) {
      const to = v?.ballAt?.() || bigBall()
      v?.flyTo?.(to)
      const at = v?.miniAt?.()
      // There is enough: the big one carries on the small one's motion from here (glass.js showBall).
      const there = at && Math.hypot(at.x - to.x, at.y - to.y) < 4 && Math.abs(at.d - to.d) < to.d * 0.04
      if (there || performance.now() - leaving > 1800) {
        leaving = 0
        /* No fade: off the panels the two pictures are the same, and a fade showed two balls when the
           big one's lean moved it on under the small one. The small one goes once the
           big one has REPAINTED with the ball in it -- glass.js calls back after that draw, not after
           two animation frames. Counting frames was right until the scene was capped at thirty a
           second: after that, two frames could pass inside one repaint, the small one left
           while the big one still had nothing, and the ball blinked. A timer is kept behind it so a hidden window, which repaints not at all, can never
           strand the small one on screen. */
        fading = setTimeout(dropMini, 400)
        v?.showBall?.(dropMini)
        return
      }
    } else {
      const r = mic()?.getBoundingClientRect()
      const at = r ? `${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.width)}` : ''
      if (at !== micAt) { micAt = at; miniBall() }
    }
    requestAnimationFrame(trackMic)
  }

  // Back above the ball, it comes down from the top: its sideways transform would otherwise ease from
  // where it sat in the notebook and slide in from the side.
  function dropIn(node) {
    node.style.transition = 'none'
    node.classList.remove('drop-in'); void node.offsetWidth; node.classList.add('drop-in')
    requestAnimationFrame(() => requestAnimationFrame(() => { node.style.transition = '' }))
    node.addEventListener('animationend', () => node.classList.remove('drop-in'), { once: true })
  }

  function place() {
    placePermission()
    body.dataset.menu = slot.menu
    body.dataset.book = slot.book
    const g = geom()
    for (const name of Object.keys(slot)) {
      panelOf[name].style.width = `${Math.round(g[name].w)}px`
      panelOf[name].style.maxWidth = 'none'
      panelOf[name].style.setProperty('--slot-x', `${Math.round(g[name].x)}px`)
    }
    document.documentElement.style.setProperty('--book-wide', `${Math.round(g.book.w)}px`)
    body.dataset.join = g.join
    // Joined, one frame: each part draws its piece of a single edge gradient, the size of the two together.
    if (g.join) {
      const x0 = Math.min(g.menu.x, g.book.x), across = g.menu.w + g.book.w
      for (const n of Object.keys(slot)) {
        panelOf[n].style.setProperty('--join-w', `${Math.round(across)}px`)
        panelOf[n].style.setProperty('--join-off', `${Math.round(x0 - g[n].x)}px`)
      }
    }
    body.dataset.bookHome = homeOf('book')
    // Full screen: the family and the notices go into the notebook, above its tabs; otherwise they are
    // above the ball, where they always were.
    const inBook = full && isOpen('book')
    if (inBook && !bookTop.isConnected) book.el.querySelector('.book-tabs')?.before(bookTop)
    if (familyRow && familyHome) {
      if (inBook) { if (familyRow.parentNode !== bookTop) bookTop.prepend(familyRow) }
      else if (familyRow.parentNode !== familyHome.parent) { familyHome.parent.insertBefore(familyRow, familyHome.next); dropIn(familyRow) }
      paintArrows()
    }
    const notes = document.querySelector('body > .notices, .book-top > .notices')
    if (notes) {
      if (inBook) { if (notes.parentNode !== bookTop) bookTop.append(notes) }
      else if (notes.parentNode !== body) { body.append(notes); dropIn(notes) }
    }
    if (!inBook) bookTop.remove()
    placeHandle(leftHandle, 'menu')
    placeHandle(rightHandle, 'book')
    const { l, r } = edges()
    const shift = (l + r) / 2 - innerWidth / 2
    body.style.setProperty('--shift', `${Math.round(shift)}px`)
    body.style.setProperty('--free-left', `${Math.round(l)}px`)
    body.style.setProperty('--free-right', `${Math.round(innerWidth - r)}px`)
    // A page between two open panels can end up a column too narrow to read. Under that width it
    // stops squeezing and lies over them, with the ground dimmed behind it.
    body.classList.toggle('page-full', pageFull())
    body.classList.toggle('page-over', !pageFull() && r - l < PAGE_MIN)
    // The ball is ~42% of the window's height across; it shrinks to fit a narrower stretch and grows
    // back to that when there is room again, never past it.
    const k = Math.max(0.3, Math.min(1, ((r - l) * 0.9) / (0.42 * innerHeight)))
    body.style.setProperty('--ball-k', k.toFixed(3))
    // In full screen the big ball stays where it was, out of sight, so the flight back has a place to go.
    if (!(full && isOpen('book'))) {
      room = { shift, k }
      getVisual()?.setShift?.(shift)
      getVisual()?.setZoom?.(k)
    }
    miniBall()
  }

  // Put `name` in `where`; the other one moves out of the way, to where it may go.
  function move(name, where) {
    if (!PLACES[name].includes(where) || slot[name] === where) return false
    const other = name === 'menu' ? 'book' : 'menu'
    if (slot[other] === where) {
      const back = slot[name]
      slot[other] = PLACES[other].includes(back) ? back : PLACES[other].find((s) => s !== where)
    }
    slot[name] = where
    bookOff = 0
    place()
    api('/api/layout', { method: 'POST', body: JSON.stringify({ layout: { ...slot } }) }).catch(() => {})
    return true
  }

  const marks = ['left', 'center', 'right'].map((where) => {
    const m = el('div', 'slot-mark')
    m.dataset.slot = where
    document.body.append(m)
    return m
  })
  const slotAt = (name, x) => PLACES[name].length === 2
    ? (x < innerWidth / 2 ? 'left' : 'right')
    : (x < innerWidth / 3 ? 'left' : x > innerWidth * 2 / 3 ? 'right' : 'center')

  // The bar at the top of each panel is what you take hold of. No buttons: drag it, or, from the
  // keyboard, the arrows move it one place.
  for (const [name, panel] of Object.entries(panelOf)) {
    const bar = el('button', 'panel-move')
    bar.type = 'button'
    bar.setAttribute('aria-label', name === 'menu' ? t('layout.move.menu') : t('layout.move.notebook'))
    panel.prepend(bar)
    let from = null
    bar.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return
      bar.setPointerCapture(e.pointerId)
      from = { x: e.clientX, moved: false, x0: xOf(name), w: wide(name), stuck: '' }
      const w = wide(name)
      for (const m of marks) {
        m.classList.toggle('can', PLACES[name].includes(m.dataset.slot))
        m.style.width = `${w}px`
        m.style.left = `${Math.round(m.dataset.slot === 'left' ? GAP : m.dataset.slot === 'right' ? innerWidth - GAP - w : (innerWidth - w) / 2)}px`
      }
    })
    bar.addEventListener('pointermove', (e) => {
      if (!from) return
      const dx = e.clientX - from.x
      if (!from.moved && Math.abs(dx) < 5) return
      if (!from.moved) { from.moved = true; body.classList.add('moving-panel'); panel.classList.add('panel-dragged') }
      // The notebook sticks to the menu the moment it comes within SNAP of it, and shows
      // it: the two are drawn as one while you hold it there.
      let nx = from.x0 + dx
      from.stuck = ''
      if (name === 'book' && isOpen('menu') && isOpen('book')) {
        const m = geom().menu
        if (Math.abs(m.x - (nx + from.w)) < SNAP) { nx = m.x - from.w; from.stuck = 'book-menu' }
        else if (Math.abs(nx - (m.x + m.w)) < SNAP) { nx = m.x + m.w; from.stuck = 'menu-book' }
        from.nx = nx
        body.dataset.join = from.stuck
      }
      panel.style.translate = `${Math.round(nx - from.x0)}px 0`
      const here = slotAt(name, e.clientX)
      for (const m of marks) m.classList.toggle('here', !from.stuck && m.dataset.slot === here)
    })
    const drop = (e) => {
      if (!from) return
      const moved = from.moved, stuck = from.stuck, nx = from.nx, from0w = from.w
      from = null
      // It goes on from where it was let go: dropping the drag's offset first put it back where it had
      // been picked up, and from there it slid to its place -- two moves.
      if (moved) {
        const at = panel.getBoundingClientRect().left
        body.classList.add('resizing-panel')
        panel.style.setProperty('--slot-x', `${Math.round(at)}px`)
        panel.style.translate = ''
        void panel.offsetWidth
        body.classList.remove('resizing-panel')
      }
      body.classList.remove('moving-panel'); panel.classList.remove('panel-dragged')
      for (const m of marks) m.classList.remove('here', 'can')
      panel.style.translate = ''
      if (moved && stuck) {
        // left stuck: it stays there, in the middle, touching the menu
        slot.book = 'center'; closeBy = 'move'; bookOff = 0
        bookOff = nx - (innerWidth - wide('book')) / 2
        place()
        api('/api/layout', { method: 'POST', body: JSON.stringify({ layout: { ...slot } }) }).catch(() => {})
      } else if (moved && name === 'book' && slotAt(name, e.clientX) === 'center' && nx != null) {
        // let go in the middle, away from the menu: it stays where it was let go, apart. It was put back
        // where it had been stuck, and stuck again, so it could hardly be pulled off
        slot.book = 'center'; closeBy = 'move'
        bookOff = nx - (innerWidth - from0w) / 2
        place()
        api('/api/layout', { method: 'POST', body: JSON.stringify({ layout: { ...slot } }) }).catch(() => {})
      } else if (moved) { move(name, slotAt(name, e.clientX)); place() }
    }
    bar.addEventListener('pointerup', drop)
    bar.addEventListener('pointercancel', drop)
    bar.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
      e.preventDefault()
      const order = ['left', 'center', 'right'].filter((w) => PLACES[name].includes(w))
      const next = order[order.indexOf(slot[name]) + (e.key === 'ArrowRight' ? 1 : -1)]
      if (next) move(name, next)
    })
  }

  // The edges you pull to size them. Which ones show depends on where the panel is (layout.css).
  // The notebook only: the menu is one fixed width ("a fixed size, I do not want it to change").
  for (const [name, panel] of Object.entries(panelOf)) {
    if (name === 'menu') continue
    for (const edge of ['start', 'end']) {
      const grip = el('div', 'edge-grip')
      grip.dataset.edge = edge
      grip.setAttribute('role', 'separator')
      grip.setAttribute('aria-orientation', 'vertical')
      grip.setAttribute('aria-label', name === 'menu' ? t('layout.resize.menu') : t('layout.resize.notebook'))
      panel.append(grip)
      let from = null
      grip.addEventListener('pointerdown', (e) => {
        if (e.button !== 0) return
        e.preventDefault(); e.stopPropagation()
        grip.setPointerCapture(e.pointerId)
        closeBy = 'size'
        const g = geom()
        // From what is drawn, so the edge stays under the pointer. At a seam, pulling back leaves a gap
        // that geom() closes again until it is SNAP wide: then it lets go, right where the pointer is.
        const w = g[name].w
        from = { x: e.clientX, w, left: g[name].x, right: g[name].x + g[name].w }
        body.classList.add('resizing-panel')
      })
      grip.addEventListener('pointermove', (e) => {
        if (!from) return
        const dx = e.clientX - from.x
        let w = Math.max(LIMIT[name][0], Math.min(LIMIT[name][1], edge === 'end' ? from.w + dx : from.w - dx))
        // the middle notebook keeps the edge you are not pulling where it was: pulled right it grows
        // right only, and stops at the menu or the window instead of spilling out to the left
        if (name === 'book' && slot.book === 'center') {
          const m = geom().menu, mOpen = isOpen('menu')
          const lo = mOpen && slot.menu === 'left' ? m.x + m.w : GAP
          const hi = mOpen && slot.menu === 'right' ? m.x : innerWidth - GAP
          w = Math.max(LIMIT.book[0], Math.min(w, edge === 'end' ? hi - from.left : from.right - lo))
        }
        // and no wider than the ball's room allows: past it the width stopped but the offset below did
        // not, so the notebook slid off the menu into the ball's side, and the ball and the
        // family got smaller
        if (name === 'book') {
          const mw = isOpen('menu') ? geom().menu.w : 0
          w = Math.max(LIMIT.book[0], Math.min(w, innerWidth - 2 * GAP - ballRoom() - mw))
        }
        // And while a page is open between the panels it keeps its column: every pixel the notebook
        // takes is one the page loses, so the edge stops where the page would be squeezed under
        // PAGE_MIN. Measured from what is drawn now, so the stop does not move as
        // the notebook grows into it.
        if (name === 'book' && isShown(page)) {
          const { l, r } = edges()
          w = Math.max(LIMIT.book[0], Math.min(w, geom().book.w + (r - l) - PAGE_MIN))
        }
        ask[name] = w
        if (name === 'book' && slot.book === 'center') {
          const x = edge === 'end' ? from.left : from.right - w
          bookOff = x - (innerWidth - w) / 2
        }
        place()
      })
      const done = () => { if (from) { from = null; body.classList.remove('resizing-panel') } }
      grip.addEventListener('pointerup', done)
      grip.addEventListener('pointercancel', done)
    }
  }

  const remember = () => {
    try {
      localStorage.setItem('minion.layout', JSON.stringify({ left: !body.classList.contains('left-off'), right: !body.classList.contains('right-off') }))
    } catch {}
  }
  leftHandle.addEventListener('click', () => {
    body.classList.toggle('left-off')
    leftHandle.setAttribute('aria-label', body.classList.contains('left-off') ? t('layout.handle.open-menu') : t('layout.handle.hide-menu'))
    remember(); place()
  })
  // The full-screen button, in the notebook's own bar, before its other buttons.
  const fullBtn = el('button', 'book-full-btn')
  fullBtn.type = 'button'
  const paintFull = () => {
    fullBtn.innerHTML = svg(full ? ICONS.shrink : ICONS.expand, 15)
    fullBtn.setAttribute('aria-label', full ? t('layout.notebook.restore') : t('layout.notebook.full'))
    fullBtn.title = fullBtn.getAttribute('aria-label')
  }
  paintFull()
  // Going full screen and back, the notebook grows (and shrinks) with the ball's flight, not ahead of it
  // so it does not take the ball's place before the ball has moved: .book-flying in layout.css.
  let flying = 0
  fullBtn.addEventListener('click', () => {
    full = !full
    body.classList.add('book-flying'); clearTimeout(flying)
    flying = setTimeout(() => body.classList.remove('book-flying'), 700)
    paintFull(); place()
  })
  // With the menu closed, the notebook's button is in its own bar, next to full screen.
  const bookHide = el('button', 'book-full-btn book-hide-btn')
  bookHide.type = 'button'
  bookHide.innerHTML = svg(ICONS.book, 15)
  bookHide.setAttribute('aria-label', t('layout.notebook.close'))
  bookHide.title = t('layout.notebook.close')
  const corner = el('div', 'book-corner')
  corner.append(bookHide)
  book.el.querySelector('.book-bar')?.append(corner)
  // Full screen sits at the end of the tabs' own row, across from search and download -- not alone in the corner above them. No tabs' row: the corner, as before.
  const tabsRow = book.el.querySelector('.book-tabs')?.parentElement
  if (tabsRow) { fullBtn.classList.add('book-full-end'); tabsRow.append(fullBtn) } else corner.append(fullBtn)
  // One button opens and closes it, always in the same place: in the menu, or in the corner.
  const paintHandle = () => {
    const open = !body.classList.contains('right-off')
    rightHandle.innerHTML = svg(ICONS.book, 18)
    rightHandle.setAttribute('aria-label', t('layout.notebook.open'))
    bookInMenu.setAttribute('aria-pressed', String(open))
    bookInMenu.title = open ? t('layout.notebook.close') : t('layout.notebook.open')
  }
  const toggleBook = () => {
    body.classList.toggle('right-off')
    paintHandle()
    remember(); place()
  }
  const openConversation = () => {
    const minion = getCurrent()
    if (!minion) return
    body.classList.remove('right-off')
    book.go('book')
    openBook(minion.id)
    if (body.classList.contains('paged')) chatDrawer(true)
    paintHandle(); remember(); place()
  }
  // Over a page, the menu's chat item shuts the drawer it opened, as the page's own button does.
  bookInMenu.addEventListener('click', () => {
    if (body.classList.contains('paged') && body.classList.contains('chat-drawer')) chatDrawer(false)
    else openConversation()
  })
  for (const b of [bookHide, rightHandle]) b.addEventListener('click', toggleBook)
  try {
    const held = JSON.parse(localStorage.getItem('minion.layout') || '{}')
    if (held.left === false) body.classList.add('left-off')
    if (held.right === false) body.classList.add('right-off')
  } catch {}
  // While the window is resized the panels keep up at once, like when an edge is pulled: eased, they lagged
  // behind the joined frame's colours, which are set at once: the edge's colour changed before
  // the notebook's edge.
  let resizing = 0
  addEventListener('resize', () => {
    body.classList.add('resizing-panel'); clearTimeout(resizing)
    resizing = setTimeout(() => body.classList.remove('resizing-panel'), 150)
    place()
  })
  paintHandle()
  // the mic is where it ends up only once the notebook has finished moving
  book.el.addEventListener('transitionend', (e) => { if (e.target === book.el) miniBall() })
  new ResizeObserver(place).observe(book.el)
  // A new look can move the panels to the edges (ui/looks.js sets data-look once its sheet is in).
  new MutationObserver(() => { GAP = readGap(); place() })
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-look'] })
  // Where the user left them, from the panel's settings. Until it answers, today's places.
  api('/api/layout').then((held) => {
    if (held && PLACES.menu.includes(held.menu) && PLACES.book.includes(held.book) && held.menu !== held.book) {
      slot.menu = held.menu; slot.book = held.book; place()
    }
  }).catch(() => {})

  /* ---- conversations ----
     The minion on screen's conversations, newest first. One minion, one folder and memory, several
     conversations -- each on the engine it started on. Nothing leaves this list unless the user deletes it. */
  const ENGINE = { claude: 'Claude', codex: 'Codex', antigravity: 'Antigravity' }
  const when = (t) => {
    const d = new Date((t || 0) * 1000)
    const now = new Date()
    const pad = (n) => String(n).padStart(2, '0')
    return d.toDateString() === now.toDateString()
      ? `${pad(d.getHours())}:${pad(d.getMinutes())}`
      : `${pad(d.getDate())}.${pad(d.getMonth() + 1)}`
  }
  let chatsFor = null
  let chatsRequest = 0
  /* Why a press on the list did nothing. The redraw that follows every act used to
     blank it at once, so a refused move read as a dead click (measured); it stays a few seconds. */
  let refusal = ''
  let refusalTimer = null
  function refuse(words) {
    refusal = words
    soon.textContent = words
    clearTimeout(refusalTimer)
    refusalTimer = setTimeout(() => { refusal = ''; if (soon.textContent === words) soon.textContent = lastList.length ? '' : t('layout.chats.none') }, 4000)
  }
  async function act(body) {
    const who = getCurrent()?.id
    if (!who) return null
    try {
      const out = await api('/api/conversation', { method: 'POST', body: JSON.stringify({ minion: who, ...body }) })
      await onConversation?.(who, out)
      return out
    } catch (error) {
      refuse(error?.message && error.status ? error.message : t('layout.chats.act-failed'))
      return null
    } finally {
      refreshChats()
    }
  }
  newChat.addEventListener('click', () => act({ act: 'new' }))

  /* ---- tracks: groups, a colour each, the form in place ----
     One agent, one memory, its conversations gathered under tracks -- each a name and one line that
     joins the agent's instructions in that track's conversations (conversations.py). + on a track
     opens a conversation in it; the pencil changes its name and line, or takes it away (its
     conversations stay, under "Other"). The colour is the track's place in the list. */
  const TRACK_COLOURS = ['var(--tint)', '#7fb3e8', '#8fd19e', '#c79be0', '#e88f8f', '#7fd6cf', '#d9c46a', '#a9b4c2']
  let tracks = []
  let lastList = []
  let editing = null            // null · 'new' · a track id: the form open in the list
  let focusForm = false         // the form was just opened: its name field takes the keys
  let moving = null             // the conversation whose "move to" list is open under it
  async function trackAct(body) {
    const who = getCurrent()?.id
    if (!who) return null
    try {
      const out = await api('/api/conversation', { method: 'POST', body: JSON.stringify({ minion: who, ...body }) })
      editing = null
      return out
    } catch (error) {
      refuse(error?.message && error.status ? error.message : t('layout.chats.act-failed'))
      return null
    } finally {
      refreshChats()
    }
  }

  function trackForm(track) {
    const item = el('li', 'rail-track-form')
    const name = el('input', 'rail-track-name')
    name.maxLength = 40
    name.placeholder = t('layout.tracks.name')
    name.value = track?.name || ''
    const note = el('input', 'rail-track-note')
    note.maxLength = 400
    note.placeholder = t('layout.tracks.note')
    note.value = track?.note || ''
    const buttons = el('div', 'rail-track-buttons')
    const cancel = el('button', 'rail-track-btn', t('layout.tracks.cancel'))
    const save = el('button', 'rail-track-btn ok', t(track ? 'layout.tracks.save' : 'layout.tracks.add'))
    cancel.type = save.type = 'button'
    const close = () => { editing = null; draw() }
    const send = () => {
      if (!name.value.trim()) return name.focus()
      trackAct(track ? { act: 'track-edit', track: track.id, name: name.value, note: note.value }
                     : { act: 'track-add', name: name.value, note: note.value })
    }
    cancel.addEventListener('click', close)
    save.addEventListener('click', send)
    for (const input of [name, note]) {
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); send() }
        if (e.key === 'Escape') { e.preventDefault(); close() }
      })
    }
    if (track) {
      // Two presses, as a conversation's delete: the heading goes, never a conversation with it.
      const remove = el('button', 'rail-track-btn bad', t('layout.tracks.remove'))
      remove.type = 'button'
      let armed = null
      remove.addEventListener('click', () => {
        if (!armed) {
          remove.textContent = t('layout.chats.delete-sure')
          armed = setTimeout(() => { armed = null; remove.textContent = t('layout.tracks.remove') }, 3000)
          return
        }
        clearTimeout(armed)
        trackAct({ act: 'track-remove', track: track.id })
      })
      buttons.append(remove)
    }
    buttons.append(cancel, save)
    item.append(name, note, buttons)
    return item
  }

  function trackHead(track, colour, count) {
    const item = el('li', 'rail-track')
    item.style.setProperty('--track', colour)
    const dot = el('span', 'rail-track-dot')
    const name = el('span', 'rail-track-title', track ? track.name : t('layout.tracks.other'))
    if (track?.note) item.title = track.note
    item.append(dot, name)
    if (!track) { item.classList.add('other'); item.append(el('small', null, String(count))); return item }
    const pencil = el('button', 'rail-track-icon rail-track-edit')
    pencil.type = 'button'
    pencil.setAttribute('aria-label', t('layout.tracks.edit', { name: track.name }))
    pencil.title = t('layout.tracks.edit', { name: track.name })
    pencil.innerHTML = svg(ICONS.pencil, 12)
    pencil.addEventListener('click', () => { editing = track.id; focusForm = true; draw() })
    const plus = el('button', 'rail-track-icon rail-track-new')
    plus.type = 'button'
    plus.setAttribute('aria-label', t('layout.tracks.new-chat', { name: track.name }))
    plus.title = t('layout.tracks.new-chat', { name: track.name })
    plus.innerHTML = svg(ICONS.plus, 13)
    plus.addEventListener('click', () => act({ act: 'new', track: track.id }))
    item.append(pencil, plus)
    return item
  }

  function addTrackRow() {
    const item = el('li', 'rail-track-add')
    const button = el('button', null)
    button.type = 'button'
    button.innerHTML = `${svg(ICONS.plus, 13)}<span>${t('layout.tracks.add-track')}</span>`
    button.addEventListener('click', () => { editing = 'new'; focusForm = true; draw() })
    item.append(button)
    return item
  }

  /* The list as it was when there are no tracks; with tracks, each under its heading in their order and
     the rest under "Other". */
  function draw() {
    const known = new Set(tracks.map((tr) => tr.id))
    const rows = []
    if (!tracks.length) {
      rows.push(...lastList.map((c) => row(c)))
    } else {
      tracks.forEach((track, at) => {
        const colour = TRACK_COLOURS[at % TRACK_COLOURS.length]
        const inIt = lastList.filter((c) => c.track === track.id)
        rows.push(editing === track.id ? trackForm(track) : trackHead(track, colour, inIt.length))
        rows.push(...inIt.flatMap((c) => withMoves(c, colour)))
      })
      const rest = lastList.filter((c) => !known.has(c.track))
      if (rest.length) {
        rows.push(trackHead(null, 'var(--ink-3)', rest.length))
        rows.push(...rest.flatMap((c) => withMoves(c, 'var(--ink-3)')))
      }
    }
    if (moving && !lastList.some((c) => c.id === moving)) moving = null
    rows.push(editing === 'new' ? trackForm(null) : addTrackRow())
    // The list is redrawn whenever the conversations change -- a turn ending among them -- so what the user
    // was typing into an open form is carried into the new one, focus and all.
    const was = chats.querySelector('.rail-track-form')
    const typed = was && [...was.querySelectorAll('input')].map((i) => i.value)
    const at = was && [...was.querySelectorAll('input')].indexOf(document.activeElement)
    chats.replaceChildren(...rows)
    const form = chats.querySelector('.rail-track-form')
    if (form) {
      const inputs = [...form.querySelectorAll('input')]
      if (typed && !focusForm) typed.forEach((v, k) => { if (inputs[k]) inputs[k].value = v })
      // Straight away, not on the next frame: a window that is not painting runs no frames (layout.js
      // arrive), and the first keys would go nowhere.
      if (focusForm) inputs[0]?.focus()
      else if (at >= 0) inputs[at]?.focus()
    }
    focusForm = false
    soon.textContent = refusal || (lastList.length ? '' : t('layout.chats.none'))
    fadeChats()
  }

  function row(convo, colour) {
    const item = el('li', `rail-chat${convo.active ? ' on' : ''}${colour ? ' in-track' : ''}`)
    if (colour) item.style.setProperty('--track', colour)
    const open = el('button', 'rail-chat-open')
    open.type = 'button'
    // The status line's grains beside a
    // conversation that is working or waiting on them -- painted by paintBusy, not by a redraw.
    item.dataset.id = convo.id
    item.dataset.active = String(Boolean(convo.active))
    const busy = el('span', 'rail-chat-busy')
    busy.append(listMark('work', grains))
    const line = el('span', 'rail-chat-line')
    line.append(busy, el('span', 'rail-chat-title', convo.title || t('layout.chats.untitled')))
    open.append(line, el('small', null, [ENGINE[convo.driver] || convo.driver, when(convo.updated)].filter(Boolean).join(' · ')))
    paintRowBusy(item)
    if (!convo.active) open.addEventListener('click', () => act({ act: 'open', id: convo.id }))
    else open.setAttribute('aria-current', 'true')
    // Two presses, the second within a few seconds: a delete is theirs, and it is final.
    const drop = el('button', 'rail-chat-drop')
    drop.type = 'button'
    drop.setAttribute('aria-label', t('layout.chats.delete'))
    drop.innerHTML = svg(ICONS.close, 12)
    let armed = null
    drop.addEventListener('click', () => {
      if (!armed) {
        drop.classList.add('armed')
        drop.textContent = t('layout.chats.delete-sure')
        armed = setTimeout(() => { armed = null; drop.classList.remove('armed'); drop.innerHTML = svg(ICONS.close, 12) }, 3000)
        return
      }
      clearTimeout(armed)
      act({ act: 'delete', id: convo.id })
    })
    if (colour) {
      // Only under tracks: with none there is nowhere to move it to.
      const move = el('button', `rail-chat-move${moving === convo.id ? ' on' : ''}`)
      move.type = 'button'
      move.setAttribute('aria-label', t('layout.chats.move'))
      move.setAttribute('aria-expanded', String(moving === convo.id))
      move.title = t('layout.chats.move')
      move.innerHTML = svg(ICONS.moveTo, 13)
      move.addEventListener('click', () => {
        moving = moving === convo.id ? null : convo.id
        draw()
        chats.querySelector('.rail-move-to')?.focus()
      })
      item.append(open, move, drop)
    } else {
      item.append(open, drop)
    }
    return item
  }

  /* A conversation under another track: the press on its arrows opens, right under it,
     the other tracks with their colours, and "Other" when it is in one. One press moves it; the
     list redraws with it in its new place. */
  function withMoves(convo, colour) {
    const out = [row(convo, colour)]
    if (moving !== convo.id) return out
    const known = new Set(tracks.map((tr) => tr.id))
    const item = el('li', 'rail-move')
    item.setAttribute('role', 'group')
    item.setAttribute('aria-label', t('layout.chats.move'))
    const choice = (label, tint, tid) => {
      const b = el('button', 'rail-move-to')
      b.type = 'button'
      b.style.setProperty('--track', tint)
      b.append(el('span', 'rail-track-dot'), el('span', null, label))
      b.addEventListener('click', () => { moving = null; trackAct({ act: 'move', id: convo.id, track: tid }) })
      return b
    }
    tracks.forEach((track, at) => {
      if (track.id !== convo.track) item.append(choice(track.name, TRACK_COLOURS[at % TRACK_COLOURS.length], track.id))
    })
    if (known.has(convo.track)) item.append(choice(t('layout.tracks.other'), 'var(--ink-3)', ''))
    item.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); moving = null; draw() } })
    out.push(item)
    return out
  }

  /* The page open, read again after a turn (the agent may have changed something it shows), or opened
     afresh for the agent now on screen. */
  function refreshPage() {
    const who = getCurrent()?.id
    if (!who || !isShown(page)) return
    const open = ['profile', 'work'].find((p) => pageItems[p].classList.contains('on'))
    if (!open) return
    const shown = pageBody.firstElementChild
    if (shown?.dataset.minion !== who) openPage(open)
    else shown.reload?.()
  }

  /* Which conversation is at work: the open one is the minion's own seat, any other one runs as
     `<minion>@<id>` (conversations.SEAT). A compaction marks the minion, so the open one. */
  function paintRowBusy(item) {
    const who = getCurrent()?.id
    if (!who) return
    const doing = doingOf(item.dataset.active === 'true' ? who : `${who}@${item.dataset.id}`) || ''
    if (item.dataset.doing === doing) return
    item.dataset.doing = doing
    const mark = item.querySelector('.rail-chat-busy')
    mark?.replaceChildren(listMark(doing === 'waiting' ? 'wait' : 'work', grains))
    mark?.setAttribute('aria-label', doing === 'waiting' ? t('split.state.waiting') : doing ? t('split.state.working') : '')
    if (doing) mark?.setAttribute('role', 'img')
    else mark?.removeAttribute('role')
  }
  function paintBusy() {
    for (const item of chats.querySelectorAll('.rail-chat')) paintRowBusy(item)
  }

  async function refreshChats() {
    const who = getCurrent()?.id
    if (!who) return
    refreshPage()
    const request = ++chatsRequest
    try {
      const data = await api(`/api/conversations?minion=${encodeURIComponent(who)}`)
      if (request !== chatsRequest || getCurrent()?.id !== who) return
      lastList = Array.isArray(data.conversations) ? data.conversations : []
      tracks = Array.isArray(data.tracks) ? data.tracks : []
      if (editing && editing !== 'new' && !tracks.some((tr) => tr.id === editing)) editing = null
      draw()
    } catch {
      if (request === chatsRequest) soon.textContent = t('layout.chats.load-failed')
    }
  }

  /* ---- per minion ---- */
  function wear(minion) {
    if (!minion) return
    chatsOwner.textContent = minion.name
    if (chatsFor !== minion.id) { chatsFor = minion.id; editing = null; chats.replaceChildren(); fadeChats() }
    applyRail(minion)
    refreshChats()
    field?.setAttribute('placeholder', t('layout.composer.placeholder', { name: minion.name }))
    fit()
    if (!book.open) openBook(minion.id)
    requestAnimationFrame(place)
  }

  requestAnimationFrame(place)
  /* ---- the way in ----
     index.html starts the page `laying`: nothing but the dark ground until everything is in its place, so
     the old page never flashes and the family does not travel from the corner to the centre. Two frames
     on -- wear() has placed things by then -- the page shows and plays its one arrival. */
  let arrived = false
  const arrive = () => {
    if (arrived) return
    arrived = true
    body.classList.remove('laying')
    body.classList.add('arriving')
    setTimeout(() => body.classList.remove('arriving'), 900)
  }
  requestAnimationFrame(() => requestAnimationFrame(arrive))
  // A window that is not painting yet runs no frames; the page must still come out once it does.
  setTimeout(arrive, 400)

  return { wear, place, openPage, closePage, refreshChats, paintBusy }
}
