/* Groo — panel logic.

   Small on purpose. The server owns the truth about what state we are in; this
   file's whole job is to put that state on the stage and send what you type.

   The token arrives in the URL fragment -- fragments are never sent to a
   server and never appear in a log -- and it is spent immediately: one POST to
   /api/session trades it for a seat in an HttpOnly cookie, and then it is
   taken out of the address bar. Everything after that is the cookie.

   It has to be a cookie rather than a header, because the two things here that
   cannot set a header are the two that matter: EventSource, which carries the
   live state, and a file opened in its own tab. Both used to carry `?t=` --
   which is the token in browser history, in any screenshot of the address bar,
   and in anything the user ever pastes. */

/* No import of scene.js: nothing here mounts the dust scene since the glass ball replaced it,
   and importing it anyway fetched and parsed it and three.js (~840 KB) on every open.
   dev-sheet.js still imports it for itself. */
import { t, number, percent } from './i18n.js'
import '/tips.js'
import { mountLayout, usageRing } from '/layout.js'
import { mount as mountGlass, BACKGROUNDS, INSIDES } from '/glass.js'
import { markFrom, markGrid } from '/marks.js'
import { makeMenu } from '/menu.js'
import { makeCaption } from '/caption.js'
import { chatCharts } from './board.js'
import { makeTray, picturesIn } from './attached.js'
import { FORMS } from '/forms.js'
import { OPENINGS } from '/openings.js'
import { THINKING } from '/thinking.js'
import { THEMES, themeById } from '/themes.js'
import { LOOKS, DEFAULT_LOOK, lookById, makeLooks } from '/looks.js'
import { makeNotebook } from '/notebook.js'
import { makeFileDesk } from '/filedesk.js'
import { makeDaySheet } from '/daysheet.js'
import { makeCreditSheet } from '/creditsheet.js'
import { makeHatch } from '/hatch.js'
import { makeApproval } from '/approve.js'
import { firstRun, finished, needsFirstRun } from '/firstrun.js'
import { makePreferences, makeSettings, APPEARANCE_KEYS } from '/settings.js'
import { offerShell } from '/shellbar.js'
import { openPowers } from '/powers.js'
import { profilePage } from '/profile.js'
import { makeNotices } from '/notices.js'
import { makeActivity, TOOL_WORDS } from '/activity.js'
import { makeStatusLine, statusFor } from '/statusline.js'
import { kindOf } from '/status-marks.js'
import { toMarkdown, fileName } from '/transcript.js'
import { taskMood, NOTHING, factsFrom, oneWord, moodFor, doingWord } from '/facts.js'
import { ENGINE_NAMES, planMeter, planLines, usageCard } from '/plan.js'
import { MOST, makeSplit, minionOf } from '/split.js'

const token = new URLSearchParams(location.hash.slice(1)).get('t') || ''

const stage = document.getElementById('stage')
const nameEl = document.getElementById('name')
const reply = document.getElementById('reply')
/* Who owns the reply line while an answer is being delivered.

   Everything else on that line -- errors, your own words echoed back, the
   transcript while you are still speaking -- goes through `show()` and lands
   whole, because each of those is one line and already finished. Only the
   minion's answer is paced, and only because a long one used to arrive as a
   wall of text while the voice was still on its first sentence. */
const caption = makeCaption(reply)
const wayOut = document.getElementById('way-out')
const form = document.getElementById('say')
const field = document.getElementById('field')
/* Pictures and files with the message (ui/attached.js): a paste or the attach button. */
const tray = makeTray({
  upload: async (file, name, minion) => {
    await seat()
    const res = await fetch(`/api/upload?minion=${encodeURIComponent(minion)}&name=${encodeURIComponent(name)}`,
                            { method: 'POST', body: file })
    const got = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(got.error || t('app.upload.failed'))
    return got
  },
  onChange: () => form.classList.toggle('ready', Boolean(field.value.trim()) || tray.has(current?.id)),
})
form.insertBefore(tray.el, field)
field.addEventListener('paste', (event) => {
  const pictures = picturesIn(event.clipboardData)
  if (!pictures.length || !current) return
  event.preventDefault()
  tray.add(pictures, current.id)
})
const write = document.getElementById('write')
const disc = document.getElementById('disc')
/* One voice today; the picker exists because the panel has to be able to say
   which one is speaking, and because the model picker will be the same control
   in the same corner. */
const VOICES = [
  { value: 'google', label: 'Google HD' },
  // The only voice here that is told how to speak rather than trained on it:
  // it takes the dialect as an instruction. Slower to start by about a
  // second and rate-limited on the free tier, which is why it sits beside the
  // others rather than replacing them.
  { value: 'gemini', label: 'Gemini' },
]

const backendPick = makeMenu({
  label: t('app.voice.label'),
  items: VOICES,
  value: 'google',
  onPick: async (name) => {
    try {
      showQuota(await api('/api/backend', { method: 'POST', body: JSON.stringify({ name }) }))
    } catch {
      show(t('app.voice.switchFailed'), true)
    }
  },
})
document.getElementById('backend').append(backendPick.el)

/* Which model answers as this minion.

   Per minion rather than one setting for the panel: it
   makes the model part of who a minion is, next to its voice and its colour.
   Empty is a real option and the first one: a minion that has never been given
   a model should use whatever the CLI is set to rather than pinning one just
   by existing.

   It lands on the next turn. A turn already running was launched with the old
   value, and the session it resumes was opened under it. */
/* Titles only: a one-line description under each row is read the first time and
   read past forever, and four of them turn a four-item menu into a paragraph. */
/* No "default" row: it could not explain itself. Every choice here is a model
   by name.

   A minion with nothing saved still has to show something true, so the picker
   opens on whatever the CLI reported it actually used. Picking any row writes
   an explicit model, so the ambiguity only exists until the first choice. */
const MODELS = [
  { value: 'claude-opus-5', label: 'Opus 5' },
  { value: 'claude-sonnet-5', label: 'Sonnet 5' },
]
// As `agy models` listed them on a Google AI Pro plan.
const ANTIGRAVITY_MODELS = [
  { value: 'gemini-3.8-flash-high', label: 'Gemini 3.8 Flash (High)' },
  { value: 'gemini-3.8-flash-medium', label: 'Gemini 3.8 Flash (Medium)' },
  { value: 'gemini-3.1-pro-high', label: 'Gemini 3.1 Pro (High)' },
  { value: 'gemini-3.1-pro-low', label: 'Gemini 3.1 Pro (Low)' },
]
/* Each engine's models, as the engine itself lists them (model_list.py). The lists above stay only for when the engine has not answered yet. */
let engineModels = {}
const handModels = (driver) => (driver === 'codex' ? CODEX_MODELS.map((m) => ({ ...m, short: shortModel(m.label) }))
  : driver === 'antigravity' ? ANTIGRAVITY_MODELS : MODELS)
const modelsFor = (driver, who = current) => {
  const rows = engineModels[driver || 'claude']
  // The newest version of each model only.
  const list = rows?.length ? rows.filter((r) => r.newest !== false).map(modelRow) : handModels(driver)
  // A minion on an older one, or on one the engine no longer lists, still shows what it is on.
  const mine = who?.driver === driver || (!driver && !who?.driver) ? who?.model : ''
  if (mine && !list.some((m) => m.value === mine || mine.startsWith(m.value + '[') || rowFor(mine)?.value === m.value)) {
    const held = rowFor(mine)
    return [...list, held ? modelRow(held) : { value: mine, label: mine }]
  }
  return list
}
/* A minion saved on the full id ("claude-sonnet-5") is on the row the engine lists by alias ("sonnet"). */
function rowFor(model) {
  if (!model) return null
  for (const rows of Object.values(engineModels)) {
    const hit = (rows || []).find((r) => r.value === model || (r.resolved && r.resolved === model))
    if (hit) return hit
  }
  return null
}
/* Why a model is locked and how to open it (creditsheet.js) -- what the mark beside a locked row opens. */
const creditSheet = makeCreditSheet()
document.body.append(creditSheet.el)
/* A locked row stays in the list, greyed, with the mark that explains it (model_list.locked). */
const lockOf = (row) => (row.locked ? { locked: true, why: t('app.model.whyLocked'), onInfo: () => creditSheet.show(row) } : {})
/* One row of the picker: the engine's name for it, and a note when it is on its way out. */
/* ->: the closed button's name for a GPT model; the list
   keeps the full one. Anything else has no short name. */
function shortModel(label) {
  const m = /^GPT-(\d+(?:\.\d+)?)\s+(\S+)$/.exec(String(label || ''))
  return m ? `${m[2]} ${m[1]}` : undefined
}
function modelRow(row) {
  if (!row.retires_at) return { value: row.value, label: row.label, short: shortModel(row.label), ...lockOf(row) }
  const at = new Date(row.retires_at * 1000)
  const day = `${at.getDate()}.${at.getMonth() + 1}`
  const next = (engineModels.codex || []).concat(engineModels.claude || []).find((r) => r.value === row.upgrade)
  return { value: row.value, label: next ? t('app.model.retiresWithNext', { label: row.label, day, next: next.label }) : t('app.model.retires', { label: row.label, day }), short: shortModel(row.label), ...lockOf(row) }
}
async function loadModels() {
  try {
    const got = await api('/api/models')
    engineModels = got?.models || {}
    updateModelPicker()
    // The split's own pickers too: panes put back after a reload are drawn before the list arrives,
    // and nothing else repaints an idle pane -- it said `opus` instead of.
    split?.repaint()
    // An update offered before this page opened is still waiting for their press.
    for (const offer of got?.updates || []) notices.event({ type: 'update', ...offer })
  } catch {}
}
// What the user sees for each engine: the company's product, not the tool's name.
const DRIVER_NAMES = { claude: 'Claude', codex: 'ChatGPT', antigravity: 'Antigravity' }
const driverRows = (list) => list.map((d) => ({ value: d.value, label: DRIVER_NAMES[d.value] || d.label }))
/* What the broker actually promises for this minion, each engine in its own words and NOT merged into one.
   Claude's built-in tools are removed before the process starts; Codex has no such switch, so
   every event is read as it arrives instead -- which catches, it does not prevent. Two guarantees,
   two words, because a page that called both "locked" would be promising the one it does not have. */
const BROKER_BADGE = {
  brokered: { mark: '🔒', word: t('app.broker.brokered.word'), why: t('app.broker.brokered.why') },
  watched: { mark: '👁', word: t('app.broker.watched.word'), why: t('app.broker.watched.why') },
  refused: { mark: '⛔', word: t('app.broker.refused.word'), why: t('app.broker.refused.why') },
}
const brokerNote = (m) => {
  const badge = BROKER_BADGE[m?.broker_mode]
  return badge ? `${badge.mark} ${badge.word} — ${badge.why}` : ''
}
const CODEX_MODELS = [
  { value: 'gpt-6-sample693b28', label: 'GPT-6 sample693b28' },
  { value: 'gpt-5.6-sample8db59f', label: 'GPT-5.6 sample8db59f' },
  { value: 'gpt-5.6-terra', label: 'GPT-5.6 Terra' },
  { value: 'gpt-5.6-luna', label: 'GPT-5.6 Luna' },
  { value: 'gpt-5.5', label: 'GPT-5.5' },
]

let cliModel = ''

function updateModelPicker() {
  // Only the tools this minion may use here (claude_only.py, engines.py); none to choose, no picker.
  const driverBox = document.getElementById('driver')
  if (driverBox && driverOffer) {
    const mine = driverOffer.filter((d) => !current?.drivers_allowed || current.drivers_allowed.includes(d.value))
    driverBox.hidden = mine.length < 2
    if (mine.length >= 2) {
      driverPick.setItems(driverRows(mine))
      driverPick.value = current?.driver || 'claude'
    }
  }
  modelPick.setItems(modelsFor(current?.driver))
  modelPick.value = rowFor(current?.model)?.value || current?.model || ''
  updateEffortPicker()
}

/* How hard the minion thinks -- the levels its model takes, as the engine listed them with the model
   (model_list.py `efforts`). Per engine like the model; empty is the engine's own default. A model
   that takes none (Haiku) has no picker at all rather than one with a single row. Measured
   Claude takes `--effort`, Codex `model_reasoning_effort` (hub.set_effort). */
const EFFORT_WORDS = {
  minimal: t('app.effort.minimal'), low: t('app.effort.low'), medium: t('app.effort.medium'), high: t('app.effort.high'),
  xhigh: t('app.effort.xhigh'), max: t('app.effort.max'), ultra: t('app.effort.ultra'),
}
const EFFORT_HINTS = { low: t('app.effort.lowHint'), max: t('app.effort.maxHint') }
/* A gauge, in the family of the composer's icons: one stroke width, round ends, drawn here. */
const GAUGE = '<svg viewBox="0 0 16 16" width="15" height="15"><path d="M2.6 11.6a5.6 5.6 0 0 1 10.8 0" ' +
  'fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>' +
  '<path d="M8 11.6l2.6-3.6" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>'
function levelsFor(who = current) {
  const row = rowFor(who?.model)
  return row ? row.efforts || [] : []
}
function updateEffortPicker() {
  const box = document.getElementById('effort')
  const levels = levelsFor()
  if (box) box.hidden = !levels.length
  effortPick.setItems([{ value: '', label: t('app.effort.auto'), hint: t('app.effort.autoHint') },
    ...levels.map((l) => ({ value: l, label: EFFORT_WORDS[l] || l, hint: EFFORT_HINTS[l] }))])
  effortPick.value = current?.effort || ''
}
const effortPick = makeMenu({
  label: t('app.effort.label'),
  items: [{ value: '', label: t('app.effort.auto') }],
  value: '',
  icon: GAUGE,
  iconOnly: true,
  onPick: (level) => changeEffort(level),
})
// `target`: the minion it is for -- the one on screen, or a conversation of the split view.
async function changeEffort(level, tell = show, target = current) {
  if (!target) return false
  try {
    const changed = await api('/api/effort', { method: 'POST', body: JSON.stringify({ minion: target.id, effort: level }) })
    if (!changed?.ok) throw new Error(changed?.error || 'effort change failed')
    target.effort = changed.effort
    if (current === target) effortPick.value = target.effort || ''
    return true
  } catch {
    tell(t('app.effort.failed'), true)
    if (current) effortPick.value = current.effort || ''
    return false
  }
}

const modelPick = makeMenu({
  label: t('app.model.label'),
  items: MODELS,
  value: '',
  onPick: (model) => changeModel(model),
})
// The picker and /model go through here, so the two never disagree.
async function changeModel(model, tell = show, target = current) {
  if (!target) return false
  let why = ''   // the server's own reason, when it gave one
  try {
    const changed = await api('/api/model', { method: 'POST', body: JSON.stringify({ minion: target.id, model }) })
    if (!changed?.ok) { why = changed?.error || ''; throw new Error('model change failed') }
    target.model = changed.model
    // A level the new model does not take was dropped by the server; the picker follows.
    if ('effort' in changed) target.effort = changed.effort
    if (current === target) {
      modelPick.value = target.model || ''
      updateEffortPicker()
    }
    return true
  } catch {
    // The server's own reason when it gave one -- a bare "failed" hides why a model was refused.
    tell(why || t('app.model.failed'), true)
    if (current) modelPick.value = current.model || ''
    return false
  }
}
document.getElementById('model').append(modelPick.el)
document.getElementById('effort')?.append(effortPick.el)

/* Which program answers as this minion.

   Per minion, like the model and the ear -- so one minion can be moved to
   Codex while the other seven carry on under Claude, untouched. That is the
   whole reason this is a picker per minion rather than a switch for the panel:
   There must be no conflicts, and the safest way to try a second tool is on
   one minion at a time.

   The rows come from the server, which lists only the tools actually
   installed: offering one that is not there is offering a turn that will fail.
   With one tool on the machine the picker is not drawn at all. */
const driverPick = makeMenu({
  label: t('app.driver.label'),
  items: driverRows([{ value: 'claude' }, { value: 'codex' }]),
  value: 'claude',
  onPick: (name) => changeDriver(name),
})
// The picker and /engine go through here.
async function changeDriver(name, tell = show, target = current) {
  if (!target) return
  try {
    const changed = await api('/api/driver', {
      method: 'POST',
      body: JSON.stringify({ minion: target.id, driver: name }),
    })
    if (!changed?.ok) throw new Error(changed?.error || 'driver change failed')
    target.driver = changed.driver
    target.model = changed.model || ''
    // The broker's promise changed with the engine; holding the old word would say "locked" about
    // a session that is only watched.
    target.broker_mode = changed.broker_mode ?? null
    if (current === target) updateModelPicker()
    // The conversation goes with the engine and the server wrote a line saying so.
    // Awaited, so a line written after it is not wiped by the refill.
    if (book.open && book.minion === target.id) await fillBook(target.id)
    layout?.refreshChats()
    // The conversation belongs to the tool that opened it, so the next turn
    // starts a fresh one. Said out loud rather than discovered.
    // The broker's promise changes with the engine, so it is said in the same breath as the
    // change rather than left for them to discover on the next turn.
    const note = brokerNote(target)
    tell(t('app.driver.switched', { name: target.name, driver: DRIVER_NAMES[name] || name }) + (note ? ' · ' + note : ''))
  } catch {
    tell(t('app.driver.failed'), true)
    if (current) driverPick.value = current.driver || 'claude'
  }
}
document.getElementById('driver').append(driverPick.el)

/* The same three pickers for one conversation of the split view, acting on THAT conversation's minion and not on the one on screen.
   The changes go through the same functions as the composer's, so the two never disagree; `refresh`
   repaints from the minion when something changed it elsewhere. */
// `find`: the minion the pane is -- a second session of one is not in byId.
function pickersFor(id, find = () => byId[id]) {
  const who = find
  const box = (menu, key) => { const el = document.createElement('div'); el.className = `pane-pick pane-${key}`; el.append(menu.el); return el }
  const model = makeMenu({ label: t('app.model.label'), items: MODELS, value: '',
                           onPick: (value) => changeModel(value, show, who()).then(refresh) })
  const effort = makeMenu({ label: t('app.effort.label'), items: [{ value: '', label: t('app.effort.auto') }], value: '',
                            icon: GAUGE, iconOnly: true, onPick: (level) => changeEffort(level, show, who()).then(refresh) })
  const driver = makeMenu({ label: t('app.driver.label'), items: driverRows([{ value: 'claude' }, { value: 'codex' }]), value: 'claude',
                            onPick: (name) => changeDriver(name, show, who()).then(refresh) })
  const els = { model: box(model, 'model'), effort: box(effort, 'effort'), driver: box(driver, 'driver') }
  let was = ''
  function refresh() {
    const m = who()
    if (!m) return
    const mine = (driverOffer || []).filter((d) => !m.drivers_allowed || m.drivers_allowed.includes(d.value))
    const levels = levelsFor(m)
    // Only when something it shows changed: setItems rebuilds a list that may be open.
    const now = JSON.stringify([m.driver, m.model, m.effort, mine.map((d) => d.value), levels, Object.keys(engineModels)])
    if (now === was) return
    was = now
    els.driver.hidden = mine.length < 2 || Boolean(m.driver_locked)
    if (mine.length >= 2) { driver.setItems(driverRows(mine)); driver.value = m.driver || 'claude' }
    model.setItems(modelsFor(m.driver, m))
    model.value = rowFor(m.model)?.value || m.model || ''
    els.effort.hidden = !levels.length
    effort.setItems([{ value: '', label: t('app.effort.auto'), hint: t('app.effort.autoHint') },
      ...levels.map((l) => ({ value: l, label: EFFORT_WORDS[l] || l, hint: EFFORT_HINTS[l] }))])
    effort.value = m.effort || ''
  }
  refresh()
  return { ...els, refresh }
}

/* Only when there is a choice to make.

   The rows are the registry's and are fixed; what the server decides is
   whether both tools are actually installed here. One tool on the machine
   means a picker with one usable row, which is furniture. */
let driverOffer = null
function offerDrivers(list) {
  driverOffer = Array.isArray(list) ? list : []
  document.getElementById('driver').hidden =
    !Array.isArray(list) || list.length < 2 || Boolean(current?.driver_locked)
  // Only the tools installed here are rows: a third tool in the registry is not a third choice until it is
  // on this machine.
  if (Array.isArray(list) && list.length >= 2) {
    driverPick.setItems(driverRows(list))
    driverPick.value = current?.driver || 'claude'
  }
}

/* What the ball is made of.

   Seven shapes and the one it started as, switchable while you look at it --
   because a form like this cannot be chosen from a contact sheet. It
   has to be turning in the window it will live in.

   Panel-wide, not per minion. The colour is who is talking and that is already
   answered; the shape is what the panel looks like, and eight minions each
   with their own geometry would make switching minion a change of scene.

   Titles only in the menu, the same call as the models: a line of description
   under each row is read once and read past forever -- and here the ball
   itself is the description, a fifth of a second after the click.

   The list comes from ui/forms.js rather than being written out here, so
   adding a shape is one entry in one file and the menu follows. */
const SHAPE_KEY = 'minion.shape'
const OPENING_KEY = 'minion.opening'
const THINKING_KEY = 'minion.thinking'
const THEME_KEY = 'minion.theme'
const LOOK_KEY = 'minion.look'
const VOICE_KEY = 'minion.voice'
const SCENE_KEY = 'minion.scene'
const BACKGROUND_KEY = 'minion.background'
const INSIDE_KEY = 'minion.inside'
const SCENES = [{ value: 'glass', label: t('app.scene.glass') }, { value: 'dust', label: t('app.scene.dust') }]

/* Remembered in the browser rather than in settings.json.

   It is a preference about how the panel looks, on the machine it is being
   looked at on -- there is no server decision in it and no other client to
   agree with, so it does not need a route, a seat check, or a place in a file
   the user edits. Every read and write is wrapped: storage throws outright in a
   window with site data blocked, and a picker that cannot remember is still a
   picker while a crash on line one is a black panel. */
function remembered(key, fallback) {
  try {
    return localStorage.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}

const shapePick = makeMenu({
  label: t('app.look.shape'),
  items: FORMS.map((form) => ({ value: form.id, label: form.label })),
  value: remembered(SHAPE_KEY, 'dust'),
  onPick: (id) => {
    // The scene is the authority on what it actually switched to, so what gets
    // remembered is what happened and not what was asked for.
    const applied = visual ? visual.setShape(id) : id
    try {
      localStorage.setItem(SHAPE_KEY, applied)
    } catch { /* it still changed on screen; it just will not survive a reload */ }
    savePreference('shape', applied)
  },
})
// No corner row for it any more: the menu object stays as the record of what is on screen.
document.getElementById('shape')?.append(shapePick.el)

/* And how it arrives, which is a different question from what it is.

   Its own menu rather than shapes-and-openings in one list: any opening
   delivers any shape, so one list would be the product of the two and nobody
   reads forty rows. Two questions, two rows, in the corner the panel keeps its
   questions in.

   Picking one PLAYS it. An opening runs for a second and a half, once, on a
   load -- so a picker that only wrote a setting would be six words and a
   promise, and the choice would be judged on the next launch by someone who
   had forgotten what the user chose. */
const openingPick = makeMenu({
  label: t('app.look.opening'),
  items: OPENINGS.map((opening) => ({ value: opening.id, label: opening.label })),
  value: remembered(OPENING_KEY, 'swarm'),
  onPick: (id) => {
    const applied = visual ? visual.setOpening(id) : id
    try {
      localStorage.setItem(OPENING_KEY, applied)
    } catch { /* it still played; it just will not survive a reload */ }
    savePreference('opening', applied)
  },
})
document.getElementById('opening')?.append(openingPick.el)

/* And what it does while it thinks, which is the one of these three that is
   actually watched.

   An opening runs once, on a launch. This runs on every turn, for as long as
   the answer takes -- so of the three menus in this corner it is the one whose
   choice the user will spend real time looking at. It is last only because it is
   the newest.

   No preview on pick, deliberately: the state belongs to the minion, and
   putting the ball into `thinking` because a menu was opened would be the
   panel claiming something is happening when nothing is. It lands on the next
   question asked, which is never far away. */
const thinkingPick = makeMenu({
  label: t('app.look.thinking'),
  items: THINKING.map((think) => ({ value: think.id, label: think.label })),
  value: remembered(THINKING_KEY, 'threads'),
  onPick: (id) => {
    const applied = visual ? visual.setThinking(id) : id
    try {
      localStorage.setItem(THINKING_KEY, applied)
    } catch { /* it is set for this session either way */ }
    savePreference('thinking', applied)
  },
})
document.getElementById('thinking')?.append(thinkingPick.el)

/* And how the range is painted (ui/themes.js). The page behind the canvas
   follows it, so a dark indigo range does not sit on the default grey-blue. */
let themeNow = remembered(THEME_KEY, 'current')
function paintSky(id) {
  themeNow = id
  const look = themeById(id)
  const root = document.documentElement.style
  // A theme may take its sky from the minion talking, so this runs again on
  // every switch of minion (see wear).
  const sky = look.skyFromMinion && current
    ? `color-mix(in oklab, ${current.color} ${Math.round(look.skyFromMinion * 100)}%, ${look.bg})`
    : look.sky
  if (sky) { root.setProperty('--sky', sky); root.setProperty('--ground-bg', look.bg) }
  else { root.removeProperty('--sky'); root.removeProperty('--ground-bg') }
}
const themePick = makeMenu({
  label: t('app.look.theme'),
  items: THEMES.map((theme) => ({ value: theme.id, label: theme.label })),
  value: remembered(THEME_KEY, 'current'),
  onPick: (id) => {
    const applied = visual ? visual.setTheme(id) : id
    paintSky(applied)
    try {
      localStorage.setItem(THEME_KEY, applied)
    } catch { /* it is set for this session either way */ }
    savePreference('theme', applied)
  },
})
document.getElementById('theme')?.append(themePick.el)

/* How the whole panel looks (ui/looks.js): on the settings page only, like the glass scene's three.
   Put on from this browser's copy at once, so a load does not flash the default before the server
   answers. A look still being built is in the list, locked, so the user can see it is coming. */
const looks = makeLooks({ onError: () => show(t('app.look.loadFailed'), true) })
const LOOK_ITEMS = LOOKS.map((l) => ({ value: l.id, label: l.label, ...(l.soon ? { locked: true, hint: t('app.look.soon') } : {}) }))
const lookPick = makeMenu({ label: t('app.look.look'), items: LOOK_ITEMS, value: lookById(remembered(LOOK_KEY, DEFAULT_LOOK)).id, onPick: () => {} })
looks.apply(lookPick.value)

/* The settings page and the service behind it.

   The look lives in settings.json now, through /api/preferences, with the browser's copy
   kept as the cache the scene is mounted from (so a load does not flash the wrong ball while
   the server is asked). The corner menus above and the page save the same way: one place.

   The engine and model stay on their own per-minion routes; the page only shows them. */
/* The glass scene's own three: which scene, what is behind the ball, what is inside it.
   No corner menus -- they live on the settings page; the picks are kept only as the page's state. */
const scenePick = makeMenu({ label: t('app.look.scene'), items: SCENES, value: remembered(SCENE_KEY, 'glass'), onPick: () => {} })
const backgroundPick = makeMenu({ label: t('app.look.background'), items: BACKGROUNDS.map((b) => ({ value: b.id, label: b.label })),
                                  value: remembered(BACKGROUND_KEY, 'layers'), onPick: () => {} })
const insidePick = makeMenu({ label: t('app.look.inside'), items: INSIDES.map((i) => ({ value: i.id, label: i.label })),
                              value: remembered(INSIDE_KEY, 'smoke'), onPick: () => {} })
const APPEARANCE = {
  look: { key: LOOK_KEY, pick: () => lookPick, label: t('app.look.look'), items: LOOK_ITEMS },
  scene: { key: SCENE_KEY, pick: () => scenePick, label: t('app.look.scene'), items: SCENES },
  background: { key: BACKGROUND_KEY, pick: () => backgroundPick, label: t('app.look.background'), items: BACKGROUNDS.map((b) => ({ value: b.id, label: b.label })) },
  inside: { key: INSIDE_KEY, pick: () => insidePick, label: t('app.look.inside'), items: INSIDES.map((i) => ({ value: i.id, label: i.label })) },
  shape: { key: SHAPE_KEY, pick: () => shapePick, label: t('app.look.shape'), items: FORMS.map((f) => ({ value: f.id, label: f.label })) },
  opening: { key: OPENING_KEY, pick: () => openingPick, label: t('app.look.opening'), items: OPENINGS.map((o) => ({ value: o.id, label: o.label })) },
  thinking: { key: THINKING_KEY, pick: () => thinkingPick, label: t('app.look.thinking'), items: THINKING.map((th) => ({ value: th.id, label: th.label })) },
  theme: { key: THEME_KEY, pick: () => themePick, label: t('app.look.theme'), items: THEMES.map((th) => ({ value: th.id, label: th.label })) },
}
const prefs = makePreferences({
  get: (minionId) => api(`/api/preferences?minion=${encodeURIComponent(minionId)}`),
  post: (body) => api('/api/preferences', { method: 'POST', body: JSON.stringify(body) }),
})

/* Put one look on screen and in the corner menu. `play` only for their own pick: an opening
   chosen from the page plays, one that arrived from the server waits for the next load. */
function applyAppearance(key, value, { play = false } = {}) {
  const entry = APPEARANCE[key]
  if (!entry || typeof value !== 'string') return
  const pick = entry.pick()
  if (pick.value === value && !play) return
  let applied = value
  if (key === 'scene') { if ((visual?.kind || 'dust') !== value || !visual) remountVisual(value) }
  else if (key === 'background' && visual?.setBackground) applied = visual.setBackground(value)
  else if (key === 'inside' && visual?.setInside) applied = visual.setInside(value)
  else if (key === 'shape' && visual) applied = visual.setShape(value)
  else if (key === 'opening' && visual && play) applied = visual.setOpening(value)
  else if (key === 'thinking' && visual) applied = visual.setThinking(value)
  else if (key === 'theme') { if (visual) applied = visual.setTheme(value); paintSky(applied) }
  else if (key === 'look') {
    applied = lookById(value).id
    // Loading is async; if the look's files do not come, the one on screen stays and the menu says so.
    looks.apply(applied).then((on) => {
      if (on === applied) return
      pick.value = on
      try { localStorage.setItem(entry.key, on) } catch { /* on screen for this session */ }
    })
  }
  pick.value = applied
  try { localStorage.setItem(entry.key, applied) } catch { /* on screen for this session */ }
}

async function savePreference(key, value) {
  const result = await prefs.save('appearance', key, value)
  if (result.ok) { if (settingsPage.open) settingsPage.refresh(); return }
  if (result.conflict) show(t('app.prefs.conflict'), true)
  else show(result.error?.status ? t('app.prefs.notSavedWhy', { why: result.error.message }) : t('app.prefs.notSaved'), true)
}

/* On load: the server's look wins once it has one; before that, this browser's old choices
   are moved to it, once. */
async function syncPreferences(minionId) {
  try { await prefs.load(minionId) } catch { return }
  const local = {}
  for (const key of APPEARANCE_KEYS) {
    try { const v = localStorage.getItem(APPEARANCE[key].key); if (v) local[key] = v } catch { /* none */ }
  }
  if (await prefs.migrate(local)) return
  if (!prefs.snapshot?.appearance_saved) return
  for (const key of APPEARANCE_KEYS) applyAppearance(key, prefs.snapshot.appearance[key])
}

/* Compacting on its own at the cap, or left to them (on by default). */
const compactSwitch = document.createElement('button')
compactSwitch.type = 'button'
compactSwitch.className = 'settings-switch'
compactSwitch.setAttribute('role', 'switch')
compactSwitch.setAttribute('aria-label', t('app.compact.auto'))
compactSwitch.setAttribute('aria-checked', 'true')
compactSwitch.append(Object.assign(document.createElement('span'), { className: 'settings-switch-knob' }))
compactSwitch.addEventListener('click', async () => {
  const next = compactSwitch.getAttribute('aria-checked') !== 'true'
  compactSwitch.setAttribute('aria-checked', String(next))
  try {
    await api('/api/compact', { method: 'POST', body: JSON.stringify({ minion: current?.id, auto: next }) })
    if (convSize) { convSize.auto_compact = next; showClaude(lastLimits, lastSpent) }
  } catch {
    compactSwitch.setAttribute('aria-checked', String(!next))
  }
})

const settingsPage = makeSettings({
  prefs,
  makeMenu,
  lists: Object.fromEntries(APPEARANCE_KEYS.map((k) => [k, APPEARANCE[k].items])),
  labels: {
    name: (section, key) => APPEARANCE[key]?.label || key,
    value: (section, key, v) => APPEARANCE[key]?.items.find((i) => i.value === v)?.label || v,
    driver: (id) => DRIVER_NAMES[id] || id || '—',
    model: (id) => [...MODELS, ...CODEX_MODELS].find((m) => m.value === id)?.label || id || t('app.model.default'),
  },
  onApply: applyAppearance,
  /* The permissions window, opened from the minion's own settings. It lives here
     rather than in settings.js because that file does not talk to the server, and because the
     window has to land over the settings sheet that opened it. */
  /* The whole family goes with it: the window has its own picker at the top (the user
     was editing one minion and thought it was another), so the minion being edited is named on the
     screen doing the editing rather than only in the corner it was opened from. */
  onPowers: (id) => openPowers(api, id, { family: () => Object.values(byId) }),
  /* The Accounts section's login (accounts.py): the state from each CLI, and their press
     starting the CLI's own sign-in in their browser. */
  account: {
    read: () => api('/api/accounts'),
    login: (engine, action) => api('/api/accounts', { method: 'POST', body: JSON.stringify({ engine, action }) }),
  },
  /* The user's own keys for the voice services (keystore.py): kept or not is all that
     comes back -- a key goes to the server and never returns. */
  keys: {
    read: () => api('/api/keys'),
    save: (service, key) => api('/api/keys', { method: 'POST', body: JSON.stringify({ service, key }) }),
    forget: (service) => api('/api/keys', { method: 'POST', body: JSON.stringify({ service, forget: true }) }),
  },
  // What the agent on screen keeps about them (profile.js), moved here from the menu.
  memory: () => (current && !current.draft ? profilePage(api, current.id, current.name) : null),
  // The agents' folder, changed after first run (homefolder.py). A new home is a new family, so
  // the page is served again once it is kept.
  home: {
    read: () => api('/api/home'),
    pick: () => api('/api/home', { method: 'POST', body: JSON.stringify({ pick: true }) }),
    choose: (folder) => api('/api/home', { method: 'POST', body: JSON.stringify({ folder }) }),
    reload: () => location.reload(),
  },
  // Bringing things over from Hermes Agent (hermes_import.py): a preview that reads
  // only, then what was ticked. A new agent is a new family row, so the page is served again.
  hermes: {
    look: (folder) => api(`/api/hermes?folder=${encodeURIComponent(folder || '')}`),
    pick: () => api('/api/hermes', { method: 'POST', body: JSON.stringify({ pick: true }) }),
    bring: (want) => api('/api/hermes', { method: 'POST', body: JSON.stringify(want) }),
    reload: () => location.reload(),
  },
  // The panel's language: saved on the server, then the page is served again in it.
  language: {
    read: () => api('/api/languages'),
    choose: (code) => api('/api/language', { method: 'POST', body: JSON.stringify({ language: code }) }),
    reload: () => location.reload(),
  },
  // The error report, copied on their press.
  errors: { read: () => api('/api/error-report') },
  // Engine updates on their own, once the user says yes.
  updates: {
    read: () => api('/api/updates'),
    choose: (auto) => api('/api/updates', { method: 'POST', body: JSON.stringify({ auto }) }),
  },
  // The developer mode (ui/rail.js): the menu hears it from settings.js itself.
  developer: {
    read: () => api('/api/developer'),
    choose: (on) => api('/api/developer', { method: 'POST', body: JSON.stringify({ on }) }),
  },
  parts: {
    voice: document.getElementById('voice'),
    driver: document.getElementById('driver'),
    tongue: document.getElementById('tongue'),
    compact: compactSwitch,
  },
})
document.body.append(settingsPage.el)

/* The notices at the top centre (ui/notices.js): work running on a minion that is not on screen, and
   its finish. Fed from the event stream in listen(); "Go to it" switches to that minion and, for a
   file job, opens its files tab. */
const notices = makeNotices({
  // on a newer engine's notice: that press is the permission.
  onAction: async (payload, failed) => {
    try {
      // A session stopped on a file another one is editing.
      if ('conflict' in payload) {
        const out = await api('/api/conflict', { method: 'POST', body: JSON.stringify({ id: payload.conflict, choice: payload.choice }) })
        if (!out?.ok) failed(out?.error || '')
        return
      }
      // …and its icon, "update on your own": their one answer, not an install.
      const out = 'auto' in payload
        ? await api('/api/updates', { method: 'POST', body: JSON.stringify(payload) })
        : await api('/api/update', { method: 'POST', body: JSON.stringify(payload) })
      if (!out?.ok) failed(out?.error || t('app.update.failed'))
    } catch (why) { failed(why.message || String(why)) }
  },
  nameOf: (id) => byId[minionOf(id)]?.name || id,
  colorOf: (id) => byId[minionOf(id)]?.color || '',
  currentOf: () => current?.id || null,
  onGo: async (id, tab) => {
    const minion = byId[id]
    if (!minion) return
    wear(minion)
    markFamily?.()
    if (tab && tab !== 'book') {
      await openBook(id)
      book.go(tab)
      if (tab === 'files') fillFiles(id)
      else if (tab === 'calendar') fillCalendar(id)
    }
  },
})
document.body.append(notices.el)
/* How the answer comes back: out loud, or only written. The server holds the switch
   for the running app; the browser remembers their choice across restarts. */
const voiceMode = (() => {
  const button = document.getElementById('reply-voice')
  function paint(on) {
    button?.setAttribute('aria-pressed', String(on))
    const words = on ? t('app.voiceMode.on') : t('app.voiceMode.off')
    button?.setAttribute('aria-label', words)
    if (button) button.title = words
  }
  function set(on, { save = false } = {}) {
    paint(on)
    if (save) { try { localStorage.setItem(VOICE_KEY, on ? 'on' : 'off') } catch {} }
    return api('/api/voice', { method: 'POST', body: JSON.stringify({ on }) })
      .then((answer) => paint(typeof answer?.voice === 'boolean' ? answer.voice : on))
      .catch(() => show(t('app.voiceMode.failed'), true))
  }
  button?.addEventListener('click', () => {
    const on = button.getAttribute('aria-pressed') !== 'true'
    if (!on && stage.dataset.state === 'speaking') api('/api/interrupt', { method: 'POST', body: '{}' }).catch(() => {})
    set(on, { save: true })
  })
  document.getElementById('voice-mode')?.addEventListener('click', () => toggleListening())
  return { set }
})()

function toggleListening(minionId = current?.id) {
  const listening = Boolean(factsOf(minionId).listening)
  if (listening) {
    api('/api/listening', { method: 'POST', body: JSON.stringify({ on: false }) }).catch(() => {})
  } else {
    api('/api/listening', { method: 'POST', body: JSON.stringify({ on: true, minion: minionId }) })
      .catch(() => show(t('app.mic.failed'), true))
  }
}
/* The listen button, which is one control with two words -- never two buttons.
   Driven by the state the server reports, so it goes back to "Listen" whether the microphone was
   closed by them, by an error, or by the turn that took what the user said. */
function paintListen(on) {
  const button = document.getElementById('voice-mode')
  if (!button) return
  button.setAttribute('aria-pressed', String(on))
  const words = on ? t('app.listen.stop') : t('app.listen.start')
  const label = button.querySelector('span')
  if (label) label.textContent = words
  button.setAttribute('aria-label', words)
  button.title = words
}
paintListen(false)

const settingsOpen = document.getElementById('settings-open')
settingsOpen.addEventListener('click', () => { if (current) settingsPage.show(current.id, settingsOpen) })
// The window's top bar: the keep-awake eye, the profile and the settings (ui/shellbar.js).
offerShell({ api, openSettings: (section) => { if (current) settingsPage.show(current.id, settingsOpen, section) } })
const meter = document.getElementById('meter')
const meterFill = document.getElementById('meter-fill')
const meterText = document.getElementById('meter-text')
const doing = document.getElementById('doing')
const ask = document.getElementById('ask')
const askText = document.getElementById('ask-text')
const account = document.getElementById('account')
const accountFill = document.getElementById('account-fill')
const accountText = document.getElementById('account-text')
const family = document.getElementById('family')

let current = null          // the minion we are talking to
let voiceSeat = null        // a second session of it that has the voice, in the split view
paintSky(themeNow)
let busy = false
let midTurn = false         // working or speaking, on the minion on screen
/* What each minion is doing, from the server's state events -- as facts, not as one word.
   A minion can be working and speaking in the same moment, and four of them
   can be working while you are looking at a fifth. The stage draws the one on screen; the row
   draws all of them.

       stateOf[id] = { working, speaking, listening, waiting, run_id, run_state } */
const stateOf = {}
const factsOf = (id) => stateOf[id] || NOTHING
/* The run whose lines the user can still take back: a turn that is going, not one waiting on them. */
const liveRunOf = (id) => (factsOf(id).working && factsOf(id).run_id) || null
/* The steps a minion has taken this run, and the short line about them. */
const activity = makeActivity()
let turnOf = null           // the minion whose turn the last minion-less event belongs to
let readingFor = null       // a reply being read back on request, for this minion
/* The last thing each minion said, which is the thing it is saying while it speaks.

   A reply that is being spoken can be stopped whether or not the user was the one who asked for it to be
   read. Only `/api/read-aloud` publishes `reading`, so without this the first answer of a
   turn would speak with its button still offering to read.
   The speaking flag on the minion's state says when; this map says which. */
const lastSaid = new Map()
let visual = null           // the glass ball or the particle field, or null without WebGL

/* One of the two scenes into the room. The glass ball is the base; the dust scene stays
   one setting away. A glass ball that cannot start falls back to the dust rather than to nothing. */
function mountVisual(kind) {
  const host = document.getElementById('field-host')
  let made = null
  if (kind !== 'dust') {
    try {
      made = mountGlass(host, { color: current?.color || '#e2a03f',
                                background: remembered(BACKGROUND_KEY, 'layers'),
                                inside: remembered(INSIDE_KEY, 'smoke') })
    } catch (why) { console.error(why); made = null }
  }
  // The dust scene is not offered any more. Without WebGL2 the CSS disc stays in charge.
  document.body.classList.toggle('scene-glass', made?.kind === 'glass')
  return made
}

function remountVisual(kind) {
  visual?.destroy?.()
  visual = mountVisual(kind)
  stage.classList.toggle('webgl', Boolean(visual))
  stage.classList.toggle('flat', !visual)
  if (visual && current) visual.setColor(current.color)
  if (visual) visual.setMood(stage.dataset.state || 'idle')
}

/* Reopening the panel hands the tab a new token in the fragment, and changing
   only the fragment does not reload the page — so the old tab would sit there
   holding a dead token. Watch for it and reload. */
addEventListener('hashchange', () => location.reload())

/* The handshake, once, and everything waits on it.

   A promise rather than an ordering rule: every call below goes through here,
   so nothing can be written later that races the seat by accident.

   It runs even with no token in the fragment, and that is the point: the token
   is spent on the first load and taken out of the address bar, so every reload
   after that has nothing to send. The server answers "you are already seated"
   to the cookie the tab is still holding. Without this, F5 would log them out
   -- and F5 is the most-pressed key in this project. */
let seated = null
/* Whether this copy is being built rather than used. The only thing the page
   does differently is report how long it took to draw itself -- see
   reportFirstFrame, and timing.py for why that is nobody else's business. */
let dev = false
function seat() {
  if (!seated) {
    seated = fetch('/api/session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token }),
    }).then(async (res) => {
      if (!res.ok) throw new Error(String(res.status))
      dev = Boolean((await res.json().catch(() => ({}))).dev)
      // Spent. Out of the address bar, so it is not in history and not in a
      // screenshot. replaceState does not fire hashchange, so the reload
      // watcher above stays armed for the next time the panel is reopened.
      // The query stays: `?shell=bar` tells a reload it is still inside the window (ui/shellbar.js).
      if (location.hash) history.replaceState(null, '', location.pathname + location.search)
      return true
    })
  }
  return seated
}

async function api(path, options = {}) {
  await seat()
  const res = await fetch(path, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) }
  })
  if (!res.ok) {
    let message = ''
    try {
      const body = await res.json()
      if (typeof body.error === 'string') message = body.error
    } catch { /* A non-JSON error still has its HTTP status. */ }
    const error = new Error(message || t('app.request.failed', { status: res.status }))
    error.status = res.status
    error.serverMessage = message
    throw error
  }
  return res.status === 204 ? null : res.json()
}

function show(text, isError = false, mine = false) {
  // Anything written straight to the line wins over a paced answer: an error
  // or a fresh transcript while the last reply is still unrolling means the
  // last reply is no longer what the line is for.
  caption.stop()
  reply.textContent = text
  reply.classList.toggle('err', isError)
  reply.classList.toggle('mine', mine)   // what you said, quieter than the answer
  reply.classList.add('in')
  if (!mine) toNotebook(text, isError)
}

/* The layout hides the line under the ball (layout.css), so an error or a notice written there reached
   nobody. In the layout it is also a line in the notebook, on screen only, not saved.
   What you said is not: the notebook already has it. The same line twice in a row is written once. */
let lastLine = { text: '', at: 0 }
function toNotebook(text, isError) {
  try {
    if (!text || !document.body.classList.contains('layout') || !book.open) return
    const now = Date.now()
    if (text === lastLine.text && now - lastLine.at < 5000) return
    lastLine = { text, at: now }
    book.add({ who: 'tool', tool: isError ? '✕' : '•', text, err: isError }, byId)
  } catch {}   // before the notebook exists (boot), the line is all there is
}

/* One line, replaced as it works — the same thing Claude Code shows in its
   status line, from the session's own summaries. */
function busyWith(text) {
  doing.textContent = text || ''
  doing.classList.toggle('in', Boolean(text))
  paintStatus()
}

/* The line above the composer (statusline.js): the current minion's state, its
   step, and its jobs still running -- `job` events, one entry per running job, per minion. */
const statusLine = makeStatusLine(document.getElementById('status-line'))
const jobsOf = new Map()
const statusTools = new Map()
function trackJob(event) {
  const who = event.minion || ''
  const held = jobsOf.get(who) || new Map()
  const key = `${event.job}:${event.key || ''}`
  if (event.running) held.set(key, event.job)
  else held.delete(key)
  jobsOf.set(who, held)
  if (who === current?.id) paintStatus()
}
function paintStatus() {
  const id = current?.id
  // A tool waiting on their permission is waiting too: that request comes as its own `permission`
  // event and never touches the minion's flags (hub.py sets `waiting` only for a question).
  const facts = factsOf(id)
  const permission = Boolean(asking && asking.minion === id)
  const waiting = facts.waiting || permission
  const jobs = [...(jobsOf.get(id)?.values() || [])]
  const kind = kindOf({ facts: { ...facts, waiting }, tool: statusTools.get(id) || '', jobs: jobs.length })
  statusLine.paint({ ...statusFor({ facts: { ...facts, waiting, permission }, doing: doing.textContent, jobs }), kind })
  visual?.setKind?.(performance.now() < stoppingUntil ? '' : kind)
  if (permission && !facts.listening && !facts.speaking) visual?.setMood?.('waiting')

}

const TASK_END = {
  failed: t('app.taskEnd.failed'), cancelled: t('app.taskEnd.cancelled'), interrupted: t('app.taskEnd.interrupted'),
  waiting_permission: t('app.taskEnd.waitingPermission'),
}

let asking = null
function showPermission(request) {
  asking = request || null
  paintStatus()
  if (!request) { ask.hidden = true; return }
  const word = TOOL_WORDS[request.tool] || request.tool
  // Whose request, by name: it was always one minion's name, whichever minion asked.
  askText.textContent = t('app.permission.asks', { name: byId[minionOf(request.minion)]?.name || t('app.minion.fallback'), tool: word })
  ask.style.setProperty('--ask-tint', byId[minionOf(request.minion)]?.color || 'var(--tint)')
  const detail = document.getElementById('ask-detail')
  // Old engines send a JSON tool input; show the action's description first.
  let description = request.detail || ''
  try {
    const input = JSON.parse(description)
    if (input && typeof input === 'object') description = [input.description, input.command].filter((v) => typeof v === 'string' && v.trim()).join('\n\n') || description
  } catch { /* Already plain text. */ }
  detail.textContent = description || t('app.permission.unknown')
  document.getElementById('ask-scope').textContent = t('app.permission.scope')
  ask.title = request.tool || ''
  ask.hidden = false
  layout?.place()
}

async function decide(decision) {
  ask.hidden = true
  notices.event({ type: 'permission-done', minion: asking?.minion })
  asking = null
  paintState(factsOf(current?.id))
  paintStatus()
  try { await api('/api/permission', { method: 'POST', body: JSON.stringify({ decision }) }) }
  catch { show(t('app.permission.failed'), true) }
}

document.getElementById('ask-once').addEventListener('click', () => decide('once'))
document.getElementById('ask-always').addEventListener('click', () => decide('always'))
document.getElementById('ask-deny').addEventListener('click', () => decide('deny'))

const WAY_OUT = {
  listening: t('app.wayOut.listening'),
  thinking: t('app.wayOut.thinking'),
  speaking: t('app.wayOut.speaking'),
}

let was = null
// A press that stops a run or a voice: the server stops in ~0.3 s (measured), but the
// state label is hidden in the new layout and the ball took ~1.8 s to let go, so it read as
// and the user pressed again -- and the second press, landing on idle, opened the microphone.
// Now the ball lets go at the press, and presses in the next moments are swallowed.
const STOP_HOLD_MS = 1200
let stoppingUntil = 0

/* A soft two-note rise when the mic opens, so the user knows it is listening without looking.
   Quiet on purpose: it plays right before the user speaks. */
let cueContext = null
function listenCue() {
  try {
    cueContext ||= new AudioContext()
    if (cueContext.state === 'suspended') cueContext.resume()
    const start = cueContext.currentTime + 0.01
    for (const [offset, pitch] of [[0, 660], [0.075, 990]]) {
      const tone = cueContext.createOscillator()
      const gain = cueContext.createGain()
      tone.type = 'sine'
      tone.frequency.value = pitch
      gain.gain.setValueAtTime(0, start + offset)
      gain.gain.linearRampToValueAtTime(0.07, start + offset + 0.012)
      gain.gain.exponentialRampToValueAtTime(0.0001, start + offset + 0.16)
      tone.connect(gain).connect(cueContext.destination)
      tone.start(start + offset)
      tone.stop(start + offset + 0.18)
    }
  } catch {}
}

/* One state event off the stream: remembered for its minion, drawn if that minion is on screen.

   An event with no minion on it used to put EVERY minion back to idle. With several of them
   working that is somebody else's turn being wiped off the page, so it is ignored now -- the
   server names the minion on every state it sends. */
function onState(event) {
  if (!event?.minion) return
  const was = factsOf(event.minion)
  const facts = factsFrom(event, was)
  if (!was.working || !facts.working) statusTools.delete(event.minion)
  stateOf[event.minion] = facts
  if (facts.working || facts.speaking) turnOf = event.minion
  // A run that has just ended says what it did with the files, instead of freezing on whatever
  // step happened to be last.
  if (was.working && !facts.working && !facts.waiting) {
    const done = activity.outcome(event.minion)
    activity.clear(event.minion)
    if (event.minion === current?.id) {
      busyWith(done)
      if (done) setTimeout(() => { if (!factsOf(current?.id).working) busyWith('') }, 6000)
    }
  }
  // A reply that is being spoken offers to stop, on its own row in the notebook -- the same button
  // `/api/read-aloud` lights up, lit by the voice itself this time. Cleared only when the user did not
  // ask for this one to be read: `readingFor` runs on its own `reading` events and owns its state.
  if (event.minion === book?.minion) {
    book.live?.(liveRunOf(event.minion))
    const saying = lastSaid.get(event.minion)
    if (facts.speaking && saying) book.setReading?.(saying, true)
    else if (!facts.speaking && readingFor !== event.minion) book.setReading?.(null, false)
  }
  // catchUp() comes here without the stream: the pane's ball and word follow either way.
  split?.event({ type: 'state', minion: event.minion })
  layout?.paintBusy?.()
  markFamily()
  drawState()
}

function drawState() {
  if (!current) return
  const facts = factsOf(current.id)
  paintState({ ...facts, speaking: facts.speaking || readingFor === current.id })
  paintStatus()
}



const STATE_WORDS = {
  idle: t('app.state.idle'), listening: t('app.state.listening'),
  thinking: t('app.state.thinking'), speaking: t('app.state.speaking'),
  waiting: t('app.state.waiting'),
}

function paintState(facts) {
  const state = oneWord(facts)
  const previous = was
  was = state
  stage.dataset.state = state
  // The facts as well as the word, because "both at once" is a thing the CSS can now say.
  stage.dataset.working = String(Boolean(facts.working))
  stage.dataset.speaking = String(Boolean(facts.speaking))
  stage.dataset.waiting = String(Boolean(facts.waiting))
  document.getElementById('state-label').textContent =
    (facts.working && facts.speaking) ? t('app.state.workingSpeaking') :
    (facts.working && facts.listening) ? t('app.state.workingListening') :
    (STATE_WORDS[state] || t('app.state.unknown'))
  disc.setAttribute('aria-label', {
    idle: t('app.disc.idle'), listening: t('app.disc.listening'), waiting: t('app.disc.waiting'),
    thinking: t('app.disc.thinking'), speaking: t('app.disc.speaking'),
  }[state] || t('app.disc.fallback'))
  // While a stop is landing, the ball stays let go even if a late event still says thinking.
  const letGo = performance.now() < stoppingUntil && (facts.working || facts.speaking)
  if (visual) visual.setMood(letGo ? 'idle' : moodFor(facts))
  paintListen(Boolean(facts.listening))
  if (facts.listening && previous !== 'listening') listenCue()
  busy = Boolean(facts.listening)
  // Mid-sentence is working or speaking. Listening is not: the mic is open and
  // nothing has been said yet. Locking the family there left the switcher dead
  // for most of the time the panel was up, which read as a broken control.
  midTurn = Boolean(facts.working || facts.speaking)
  if (state === 'idle') busyWith('')
  // The box stays open while it works: another instruction mid-task is the point.
  field.disabled = Boolean(facts.listening)
  // The way out, while there is something to get out of. Shown rather than
  // documented: the user had a key and a gesture and no reason to know either.
  wayOut.textContent = WAY_OUT[state] || ''
  wayOut.classList.toggle('in', Boolean(WAY_OUT[state]))

  // A turn that has just ended may have rewritten the plan or filed a
  // document -- that is most of what these minions do. So whatever tab is
  // open re-reads itself instead of going on showing what was true before the user
  // asked for something. Only after thinking or speaking: listening ends without the minion
  // having touched a single file.
  const finished = (previous === 'thinking' || previous === 'speaking') && state === 'idle'
  void finished
  if (finished && book.open && book.minion) {
    fillPanel(book.panel, book.minion)
    // And the strip itself: a minion that just wrote its first note has
    // earned a tab it did not have when the notebook was opened.
    livePanels(book.minion).then((live) => book.retab(byId, live)).catch(() => {})
  }
}

/* One button per minion. Clicking one is not a mode switch inside a single
   session — it points the panel at a different process, in a different folder,
   with a different memory. */
/* One label for the whole row, filled in by whichever face you are pointing at.
   The browser's own tooltip did this before, badly: it waits a second, it is
   styled by Windows rather than by the panel, and it cannot carry the minion's
   colour. `title` is gone for that reason -- `aria-label` still names the
   button for a screen reader, which is the part `title` was not doing. */
const kinLabel = document.createElement('span')
kinLabel.className = 'tip kin-label'
kinLabel.setAttribute('aria-hidden', 'true')

/* Put a floating label under the thing it describes, and keep it on screen.

   Shared by the family row and by every other tip, because they are the same
   object: a small card that says what you are pointing at. Centring is on the
   target; the clamp only runs when the window reports a width it could be
   clamped into -- one reporting none, minimised or not yet on screen, turns
   the two bounds inside out and throws the card off the left edge. */
function place(card, target, origin) {
  // `origin` is what `left` is measured from, and it is not always an element:
  // a `position: fixed` card is placed against the viewport, so it passes
  // nothing and the offset is zero. Subtracting a box from a fixed element is
  // how the account card ended up 150 pixels off the left edge of a window it
  // was supposed to be at the right of.
  const from = origin ? origin.getBoundingClientRect() : { left: 0 }
  const at = target.getBoundingClientRect()
  const half = card.offsetWidth / 2
  const margin = 8
  const wide = document.documentElement.clientWidth || innerWidth || 0
  let centre = at.left + at.width / 2
  if (wide > card.offsetWidth + margin * 2) {
    centre = Math.min(Math.max(centre, half + margin), wide - half - margin)
  }
  card.style.left = `${centre - from.left}px`
}

/* The same card, for anything carrying `data-tip`.

   The meter, the account line and the keyboard button were still using the
   browser's `title`: a second-long wait, the system's font, and no way to
   carry the panel's own look -- which is exactly what was replaced on the
   minions and then left in place three elements away. One design, everywhere
   something explains itself. */
const tip = document.createElement('span')
tip.className = 'tip tip-float'
tip.setAttribute('aria-hidden', 'true')
document.body.append(tip)

function showTip(target) {
  const name = target.dataset.tip
  if (!name) return
  tip.replaceChildren(
    Object.assign(document.createElement('b'), { textContent: name }),
    ...(target.dataset.tipSub
      ? [Object.assign(document.createElement('span'), { textContent: target.dataset.tipSub })]
      : []),
  )
  tip.classList.add('in')
  const at = target.getBoundingClientRect()
  tip.style.top = `${at.bottom + 8}px`
  place(tip, target, null)
}

function hideTip() { tip.classList.remove('in') }

for (const event of ['pointerenter', 'focus']) {
  document.addEventListener(event, (e) => {
    const target = e.target?.closest?.('[data-tip]')
    if (target) showTip(target)
  }, true)
}
for (const event of ['pointerleave', 'blur']) {
  document.addEventListener(event, (e) => {
    if (e.target?.closest?.('[data-tip]')) hideTip()
  }, true)
}

function tellAbout(minion, button) {
  if (!minion) { kinLabel.classList.remove('in'); return }
  kinLabel.style.setProperty('--kin', minion.color)
  kinLabel.replaceChildren(
    Object.assign(document.createElement('b'), { textContent: minion.name }),
    Object.assign(document.createElement('span'), { textContent: minion.field }),
  )
  kinLabel.classList.add('in')

  // Under the face you are pointing at, not parked at the start of the row: a
  // label that never moves makes you look from the icon to a fixed corner and
  // back, while one that arrives beneath your pointer is read without looking
  // away. `left` is written inline because through a custom property it lost
  // to the rule's fallback, and a tooltip is not worth finding out why.
  place(kinLabel, button, family)
}


/* The way back to a draft when there is no finished agent yet. The panel opens on the
   draft rather than the first-run sheet (firstrun.needsFirstRun), and the face in the row is only a
   dashed ring: this line says what it is and opens the creation page where it was left, the same
   way back the sheet gave. Gone as soon as one agent is finished. */
const draftLine = document.createElement('button')
draftLine.type = 'button'
draftLine.className = 'draft-line'
draftLine.hidden = true
document.body.append(draftLine)
function drawDraftLine(minions) {
  const left = finished(minions) ? null : (minions || []).find((m) => m?.draft)
  draftLine.hidden = !left
  if (!left) return
  draftLine.textContent = t('app.draft.line', { name: left.name || left.id })
  draftLine.onclick = () => carryOn(left)
}

/* One way back to a draft: the line, its face in the row and the button by its name
   all open the creation page where it was left. The face and the button used to open the old
   hatch sheet, a second and different page for the same draft. */
function carryOn(draft) {
  if (layout) return layout.openPage('newborn', { from: draft })
  hatch.show({ ...draft, found: true, draft: true })
}

function drawFamily(minions, fresh = true) {
  drawDraftLine(minions)
  family.replaceChildren(...minions.map((m, index) => {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'kin'
    // Its own mark if it has one, otherwise the emoji it has always had. A
    // minion made tonight appears in the row tonight.
    // Its own drawn mark if it has one; otherwise one made from its emoji, so
    // a minion born tonight is grains in a row of grains instead of the only
    // sticker on the shelf. The emoji itself is the last resort.
    // Drawn for it, then drawn for its kind, then made from its emoji.
    // A bead in the minion's colour and its name: the logos and their picker are gone.
    const bead = document.createElement('span')
    bead.className = 'kin-bead'
    const label = document.createElement('span')
    label.className = 'kin-name'
    label.textContent = m.name
    button.append(bead, label)
    // Half made. Said on the face, because a minion that is not finished and
    // one that is look identical from outside, and the difference is the whole
    // of whether it works.
    // Said by the edge of the face, not by a badge on top of it. A fifteen
    // pixel disc in the corner of a thirty-four pixel face is not a spanner
    // to anyone looking at it -- it reads as a strange circle over
    // a minion, because at that size the
    // spanner inside is three strokes of nothing. The dashed ring says the
    // same thing in the language the panel already uses for something that
    // is provisional, and it says it without covering the drawing.
    if (m.draft) button.classList.add('kin-draft')
    button.setAttribute('aria-label', `${m.name} — ${m.field}`)
    button.dataset.id = m.id
    button.style.setProperty('--kin', m.color)
    // Each face arrives just after the one before it. Only on the first draw:
    // the row is rebuilt on nothing else, so this cannot become a flicker.
    // Each face arrives just after the one before it -- on the first draw
    // only. A row that re-staggers every time the family changes would make
    // one minion being born look like all of them being born again.
    button.style.setProperty('--rank', fresh ? String(index) : '0')

    // Pointer and keyboard both, or the label is a thing only a mouse can see.
    button.addEventListener('click', () => {
      // An unfinished minion opens its own setup rather than a conversation.
      // Talking to something that is still being assembled is not a thing the user
      // asked for and not a thing it can do well.
      if (m.draft) return carryOn(byId[m.id] || m)
      // Opening one beside: the mark beside the row was pressed, then this face.
      if (split?.picking) { if (!split.add(m.id, button)) split.pick(false); return }
      if (split?.on) return split.bring(m.id)
      if (m.id === current?.id) return
      // Switching away with the mic open would leave it open on the minion you
      // just left, listening for someone who is no longer there.
      if (stage.dataset.state === 'listening') {
        api('/api/listening', { method: 'POST', body: JSON.stringify({ on: false }) }).catch(() => {})
      }
      wear(m)
      caption.stop()
      reply.classList.remove('in')
      busyWith('')
    })
    // The right button (and the keyboard's menu key) on a face: a side conversation, or edit it.
    button.addEventListener('contextmenu', (event) => {
      if (m.draft) return
      event.preventDefault()
      faceMenu(byId[m.id] || m, button)
    })
    return button
  }))
  family.append(kinLabel)
  // Leaving the row by any route clears the label, including the case a
  // per-button `pointerleave` misses: the pointer jumping straight out of the
  // window while a face is still under it.
  family.addEventListener('pointerleave', () => tellAbout(null))
}

/* The menu of a face. It takes the place of the mark that sat beside the row: a side
   conversation opens the way that mark then a face did (split.add -- for the minion already on screen,
   it asks: a new conversation or an old one). The same list look as the panel's other menus. */
const FACE_ICONS = {
  beside: '<rect x="2.5" y="3" width="11" height="10" rx="2"/><path d="M8 3v10"/><path d="M10.2 8h1.6M11 7.2v1.6"/>',
  edit: '<path d="M3.5 12.5l.6-2.6 6.6-6.6a1.4 1.4 0 0 1 2 2l-6.6 6.6z"/><path d="M9.6 4.4l2 2"/>',
}
let faceMenuOpen = null
function shutFaceMenu() {
  faceMenuOpen?.remove()
  faceMenuOpen = null
  removeEventListener('pointerdown', outsideFaceMenu, true)
}
function outsideFaceMenu(event) { if (faceMenuOpen && !faceMenuOpen.contains(event.target)) shutFaceMenu() }
function faceMenu(m, anchor) {
  shutFaceMenu()
  const list = document.createElement('ul')
  list.className = 'menu-panel seat-chooser face-menu'
  list.setAttribute('role', 'menu')
  list.setAttribute('aria-label', m.name)
  list.style.setProperty('--tint', m.color)
  const row = (label, paths, run, off = false) => {
    const li = document.createElement('li')
    li.className = 'menu-option'
    li.setAttribute('role', 'menuitem')
    li.tabIndex = -1
    if (off) li.setAttribute('aria-disabled', 'true')
    const name = document.createElement('span')
    name.className = 'menu-name'
    name.innerHTML = `<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`
    name.append(label)
    li.append(name)
    const go = () => { if (off) return; shutFaceMenu(); run() }
    li.addEventListener('click', go)
    li.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); go() } })
    return li
  }
  const full = split ? split.ids.length >= MOST : true
  list.append(
    row(t('split.menu.beside'), FACE_ICONS.beside, () => { if (split && !split.add(m.id, anchor)) split.pick(false) }, full),
    row(t('split.menu.edit'), FACE_ICONS.edit, () => openPowers(api, m.id, { family: () => Object.values(byId) })),
  )
  list.addEventListener('keydown', (event) => {
    const rows = [...list.querySelectorAll('.menu-option')]
    const at = rows.indexOf(document.activeElement)
    if (event.key === 'Escape') { event.preventDefault(); shutFaceMenu(); anchor.focus() }
    else if (event.key === 'ArrowDown') { event.preventDefault(); rows[(at + 1) % rows.length]?.focus() }
    else if (event.key === 'ArrowUp') { event.preventDefault(); rows[(at - 1 + rows.length) % rows.length]?.focus() }
  })
  document.body.append(list)
  faceMenuOpen = list
  const at = anchor.getBoundingClientRect()
  const width = list.offsetWidth
  list.style.left = `${Math.max(12, Math.min(innerWidth - width - 12, at.left + at.width / 2 - width / 2))}px`
  list.style.top = `${at.bottom + 8}px`
  list.querySelector('.menu-option:not([aria-disabled])')?.focus()
  addEventListener('pointerdown', outsideFaceMenu, true)
}

/* The mark on each face in the row: working, waiting for an answer, or nothing.
   Four minions can be working while you are looking at a fifth, and the row is where that is said. */
function markFamily() {
  for (const button of family.querySelectorAll('.kin')) {
    const doing = doingWord(factsOf(button.dataset.id))
    button.dataset.doing = doing
    const name = byId[button.dataset.id]?.name || ''
    const said = doing === 'waiting' ? t('app.family.waiting', { name })
      : doing === 'working' ? t('app.family.working', { name }) : ''
    if (said) button.title = said
    else button.removeAttribute('title')
  }
  markCurrent()
}

function markCurrent() {
  // By id, not by the label text. This used to compare `aria-label` against the
  // name, so the moment the label gained the minion's trade after a dash -- nothing matched any more and the panel stopped showing which
  // minion you were talking to. A label is written for a person to read; it is
  // the wrong thing to key anything on.
  for (const button of family.querySelectorAll('.kin')) {
    button.setAttribute('aria-current', String(button.dataset.id === current?.id))
  }
}

/* Which language this minion is listened to in. Drawn from the minion, so it
   is absent for the six who only ever speak Arabic and there is no dead
   control on the page for them. */
const tongueBox = document.getElementById('tongue')

function drawTongue(minion) {
  const modes = minion.tongue?.modes || {}
  const names = Object.keys(modes)
  tongueBox.hidden = names.length < 2
  tongueBox.replaceChildren(...(tongueBox.hidden ? [] : names.map((name) => {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'tongue-mode'
    button.textContent = modes[name].label || name
    button.setAttribute('aria-pressed', String(name === minion.tongue.use))
    button.addEventListener('click', () => pickTongue(minion, name))
    return button
  })))
}

async function pickTongue(minion, mode) {
  if (minion.tongue.use === mode) return
  const before = minion.tongue.use
  minion.tongue.use = mode
  drawTongue(minion)
  try {
    await api('/api/tongue', { method: 'POST', body: JSON.stringify({ minion: minion.id, mode }) })
  } catch {
    // Put it back rather than leave the page claiming a language the ear is
    // not listening in -- a wrong control here is worse than none.
    minion.tongue.use = before
    drawTongue(minion)
    show(t('app.tongue.failed'), true)
  }
}

/* The notebook, and the button that opens it.

   Kept on the server rather than only in this page: the reply is written down
   before it is spoken, so a voice that fails does not take the words with it,
   and reloading does not erase a conversation. */
// The files tab's side (ui/filedesk.js).
const desk = makeFileDesk({ book: () => book, api, seat, show, nameOf: (id) => byId[id]?.name })
const bookOptions = {
  ...desk.handlers,
  onExport: (minion) => exportConversation(minion),
  // The charts an answer drew: the program's numbers, read now, and their pin to the board.
  chartsFor: (minion, ids) => chatCharts(api, minion, ids),
  // A reshaping option under a reply, pressed: sent as their next message, the same
  // road the box takes -- so it joins a running turn the same way, and a draft in the box is left alone.
  onCarryOn: (minion, on) => api('/api/carry-on', { method: 'POST', body: JSON.stringify({ minion, on }) })
    .then((res) => { if (!res?.ok) show(res?.error || t('app.generic.failed'), true) })
    .catch(() => show(t('app.server.unreachable'), true)),
  onRefine: (minion, text) => api('/api/ask', { method: 'POST', body: JSON.stringify({
    minion, text, request_id: crypto.randomUUID() }) })
    .then(() => { if (suggestions.delete(minion) && current?.id === minion) paintSuggestion() })
    .catch((error) => show(error.status ? error.message : t('app.server.unreachable'), true)),
  // A waiting message taken back. The line leaves and the words come back through the
  // `unsaid` event, the same road a stopped run's waiting words take; here only the refusal is said.
  onUnsend: (minion, guidanceId, retry) => api('/api/guidance-cancel', {
    method: 'POST', body: JSON.stringify({ minion, guidance_id: guidanceId }) })
    .then((res) => { if (!res?.cancelled) show(t('app.unsend.tooLate')) })
    .catch(() => { retry?.(); show(t('app.unsend.failed'), true) }),
  // One the running turn already has: the turn stops, and the words come back the same
  // `unsaid` road. Refused once the turn is over -- it did its work on them by then.
  onTakeBack: (minion, id, retry) => api('/api/take-back', {
    method: 'POST', body: JSON.stringify({ minion, id }) })
    .then((res) => { if (!res?.ok) { retry?.(); show(res?.error || t('app.unsend.failed'), true) } })
    .catch(() => { retry?.(); show(t('app.unsend.failed'), true) }),
  onStop:() => api('/api/stop', {method: 'POST', body: JSON.stringify({ minion: current?.id })}).catch(() => show(t('app.stop.failed'), true)),
  onInterrupt: () => api('/api/interrupt', {method: 'POST', body: '{}'}).catch(() => show(t('app.interrupt.failed'), true)),
  onReadAloud: (minion, id) => api('/api/read-aloud', {method: 'POST', body: JSON.stringify({ minion, id })})
    .catch((error) => {
      book.setReading?.(null, false)
      show(error.status ? error.message : t('app.readAloud.failed'), true)
    }),
  onAnswer: (minion, id, answers, text) => sendAnswer(minion, id, answers, text),
  /* A file a minion linked to, read into the notebook's own reader (instead of
     handing it to obsidian://). The path travels in the query and comes back as name and text --
     the page never gets a folder to draw, and a refusal names none either (notefile.py). */
  onOpenNote: (minion, path) => api(`/api/note-file?minion=${encodeURIComponent(minion)}`
    + `&path=${encodeURIComponent(path)}`),
  onClose: () => {
    bookOpen.setAttribute('aria-pressed', 'false')
  },
  // A panel loads its own content when it is opened, not when the notebook
  // is. Returning to the notebook re-reads it, because the minion may have
  // said something while another tab was in front of it.
  onPanel: (id) => { fillPanel(id, book.minion) },
  onRefresh: () => fillPanel(book.panel, book.minion),
  // One entry, opened out. Not the whole day: the user clicked this line, and
  // a dialog that answers with four other things is answering a question
  // the user did not ask.
  onEntry: (iso, entry, from) => sheet.show(iso, [entry], from),
  onPick: () => { pickForFiles = true; chooser.click() },
  onCalendarScope: (value) => {
    try { localStorage.setItem(CALENDAR_SCOPE_KEY, value) } catch { /* for this page only */ }
    fillCalendar(book.minion)
  },
  // The empty calendar offers to have a plan built. It writes the sentence
  // into the box and puts the cursor after it -- it does not send. Asking a
  // minion something on their behalf is not the panel's to do.
  onAsk: (text) => {
    book.hide()
    bookOpen.setAttribute('aria-pressed', 'false')
    // Through typing() rather than straight at the field: the box is hidden
    // until it is asked for, and writing into a hidden box put the sentence
    // somewhere the user could not see and focus somewhere that was not there.
    typing(true)
    field.value = text
    form.classList.add('ready')
    field.setSelectionRange(text.length, text.length)
  },
}
// Named, because the conversations side by side (ui/split.js) each take the same handlers.
const book = makeNotebook(bookOptions)
document.body.append(book.el)
const bookOpen = document.getElementById('book-open')
const byId = {}

let bookLoading = null
let bookRequest = 0
/* A conversation was opened, started or deleted from the left panel. Its notebook takes the
   page, and when it was on another engine the minion moved with it. */
async function onConversation(minionId, out) {
  const minion = byId[minionId]
  if (minion && out?.driver && out.driver !== minion.driver) {
    minion.driver = out.driver
    minion.model = out.model || ''
    if (current?.id === minionId) updateModelPicker()
  }
  loadContext(minionId)
  // Awaited, so a command's line written after it (/resume) is not wiped by the refill.
  if (book.open && book.minion === minionId) await fillBook(minionId)
}

/* The conversation on screen, as a Markdown file the user keeps (`/export` in
   Claude Code). Read from the server, not from the page, so a stretch the page folded or has not drawn
   yet is in it. The panel opens in their own browser, where a download is an ordinary save. */
// Ctrl+F searches the conversation while the notebook is open. By the key's place, not its letter:
// on an Arabic layout that key types.
document.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && !event.altKey && event.code === 'KeyF' && book.open && book.panel === 'book' && book.developer) {
    event.preventDefault()
    book.search()
  }
})

async function exportConversation(minionId, tell = show) {
  const data = await api(`/api/notes?minion=${encodeURIComponent(minionId)}`)
  const notes = Array.isArray(data.notes) ? data.notes : []
  if (!notes.length) return tell(t('app.export.empty'), true)
  const name = byId[minionOf(minionId)]?.name || ''
  const last = notes.reduce((t, n) => Math.max(t, Number(n.at) || 0), 0)
  const file = new Blob([toMarkdown(notes, { minionName: name, toolWords: TOOL_WORDS })],
                        { type: 'text/markdown;charset=utf-8' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(file)
  link.download = fileName(name, last)
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(link.href), 4000)
  tell(t('app.export.saved', { file: link.download }))
}

async function fillBook(minionId) {
  const request = ++bookRequest
  const loading = bookLoading = {minion: minionId, entries: []}
  book.message(t('app.book.loading'))
  try {
    const data = await api(`/api/notes?minion=${encodeURIComponent(minionId)}`)
    if (request !== bookRequest || book.minion !== minionId) return
    if (!Array.isArray(data.notes)) throw new Error('Invalid notebook response')
    const seen = new Set(data.notes.filter(e => e.id).map(e => e.id))
    const extra = loading.entries.filter(e => !e.id || !seen.has(e.id))
    book.live?.(liveRunOf(minionId))
    book.fill([...data.notes, ...extra], byId)
    book.stalled?.(data.stalled)
    if (bookLoading === loading) bookLoading = null
  } catch {
    if (request !== bookRequest || book.minion !== minionId) return
    book.message(t('app.book.loadFailed'),
                 () => fillBook(minionId))
    if (bookLoading === loading) bookLoading = null
  }
}

/* One day, opened out over the page, with a way to change what is in it.

   Every call carries the line as it was read; the server refuses if the file
   has moved on since. That is the whole safety of this: the panel never
   writes to a line it has not just confirmed. */
const sheet = makeDaySheet({
  onEdit: async (entry, text, item) => {
    const res = await post('/api/entry', {
      minion: entry.minion || book.minion, act: 'edit', path: entry.path, line: entry.line,
      was: entry.raw, text,
    })
    if (!res.ok) return sheet.failed(item, await said(res, t('app.entry.editFailed')))
    const data = await res.json()
    sheet.settled(item, t('app.entry.edited'), data.token)
    fillCalendar(book.minion)
  },
  onDelete: async (entry, item) => {
    const res = await post('/api/entry', {
      minion: entry.minion || book.minion, act: 'delete', path: entry.path, line: entry.line,
      was: entry.raw,
    })
    if (!res.ok) return sheet.failed(item, await said(res, t('app.entry.deleteFailed')))
    const data = await res.json()
    sheet.settled(item, t('app.entry.deleted'), data.token)
    fillCalendar(book.minion)
  },
  onUndo: async (token, item) => {
    // The undo token names its own line; the minion only has to be one the server knows.
    const res = await post('/api/entry', { minion: book.minion, act: 'undo', token })
    if (!res.ok) return sheet.failed(item, await said(res, t('app.entry.undoFailed')))
    sheet.settled(item, t('app.entry.undone'))
    fillCalendar(book.minion)
  },
})
document.body.append(sheet.el)

/* A connector call held by the gate waits on this sheet for their yes (ui/approve.js).
   Refusing opens the chat with that agent, which is where the user says what to change. */
const approval = makeApproval({
  // Called later, not read now: both are declared further down this file.
  api: (...args) => api(...args), post: (...args) => post(...args),
  names: (id) => byId[id]?.name || byId[minionOf(id)]?.name || id,
  faces: (id) => (byId[id] || byId[minionOf(id)])?.emoji || '',
  onTalk: (id) => {
    const minion = byId[id] || byId[minionOf(id)]
    if (minion && minion.id !== current?.id) wear(minion)
    field.focus()
  },
})
document.body.append(approval.el)

/* A new minion being asked for. The dialog is the whole ceremony: nothing
   in the program creates one except the button at the end of it. */
async function hatchWrite(act, entry) {
  const res = await post('/api/newborn', { act, entry })
  if (!res.ok) return hatch.failed(await said(res, t('app.hatch.failed')))
  const made = await res.json()
  hatch.done(made.name || t('app.minion.fallback'), made.draft)
}

const hatch = makeHatch({
  onCreate: (entry) => hatchWrite('create', entry),
  // Stopping half way is the normal case, so it is a button rather than a
  // thing the user has to avoid. The minion lands in the row wearing a mark that
  // says it is not finished, and the mark is how the user finds their way back.
  onDraft: (entry) => hatchWrite('draft', entry),
  onDismiss: async () => {
    await post('/api/newborn', { act: 'dismiss' }).catch(() => {})
  },
})
document.body.append(hatch.el)

async function askedForOne() {
  try {
    const data = await api('/api/proposal')
    if (data.proposal && !hatch.open) hatch.show(data.proposal)
  } catch { /* nothing pending, or the panel is between tokens */ }
}

/* ---- files ------------------------------------------------------------

   The server's refusals are sentences, not codes: "the file is over 50 MB"
   tells them what to do about it and "400" does not. api() throws the status
   and drops the body, so anything that can be refused for a reason reads the
   body itself. */
const post = async (path, body) => {
  await seat()
  return fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}


async function said(res, fallback) {
  try { return (await res.json()).error || fallback } catch { return fallback }
}

// Moved to ui/filedesk.js, named here because the page calls them by name.
function fillFiles(minionId) { return desk.fillFiles(minionId) }
function upload(list, minionId) { return desk.upload(list, minionId) }

const chooser = document.createElement('input')
chooser.type = 'file'
chooser.multiple = true
chooser.hidden = true
let chooseFor = null            // a conversation of the split view that asked for files
let pickForFiles = false        // the Files page's own upload: into the folder, not with a message
chooser.addEventListener('change', () => {
  const picked = [...chooser.files]
  chooser.value = ''            // so the same file twice in a row still fires
  const to = chooseFor || book.minion || current?.id
  // The box's attach button: the files go with the next message, as a paste does.
  if (!chooseFor && !pickForFiles && current && to === current.id) tray.add(picked, to)
  else upload(picked, to)
  chooseFor = null
  pickForFiles = false
})
// A chooser closed without a pick fires no change: the Files page's flag must not outlive it.
chooser.addEventListener('cancel', () => { pickForFiles = false; chooseFor = null })
document.body.append(chooser)

/* The frame itself. Made here rather than written into index.html because
   nothing but this behaviour ever refers to it. */
const frame = document.createElement('div')
frame.className = 'drop-frame'
frame.setAttribute('aria-hidden', 'true')
document.body.append(frame)

const carries = (event) => [...(event.dataTransfer?.types || [])].includes('Files')

/* Dropping works anywhere on the page and in any tab -- a file has to land
   somewhere obvious, and the notebook is not always open. The frame takes the
   minion's colour, because what a drop decides is *whose* folder it goes to.
   Counted rather than toggled: dragleave fires for every child element the
   pointer crosses, and a plain toggle makes the frame flicker. */
let dragging = 0
addEventListener('dragenter', (event) => {
  if (!carries(event)) return
  event.preventDefault()
  if (dragging++ === 0) document.body.classList.add('dropping')
})
addEventListener('dragover', (event) => { if (carries(event)) event.preventDefault() })
addEventListener('dragleave', (event) => {
  if (!carries(event)) return
  if (--dragging <= 0) { dragging = 0; document.body.classList.remove('dropping') }
})
addEventListener('drop', async (event) => {
  if (!carries(event)) return
  event.preventDefault()
  dragging = 0
  document.body.classList.remove('dropping')
  const who = current?.id
  if (!who) return
  // Only a minion with a files tab has anywhere to show it landing. Dropping
  // on one that has not been given the tab would put the file in a folder
  // nothing on screen can open.
  if (!(byId[who]?.panels || []).includes('files')) {
    return show(t('app.files.none'), true)
  }
  // The Files page, not a tab of the conversation: the conversation has no tabs now.
  if (layout) layout.openPage('files')
  else {
    if (!book.open) {
      book.show(who, byId)
      bookOpen.setAttribute('aria-pressed', 'true')
    }
    book.go('files')
  }
  await fillFiles(who)
  await upload([...(event.dataTransfer?.files || [])], who)
})

async function fillFocus(minionId) {
  try {
    book.fillFocus(await api(`/api/focus?minion=${encodeURIComponent(minionId)}`))
  } catch {
    show(t('app.focus.loadFailed'), true)
  }
}

/* Reminders at the top: when you have an appointment, it comes up. The calendars have
   dates, not hours, so a date is said twice: the day before and on the day. Each one
   once -- remembered in the page's storage by date, title and which of the two -- and read again every
   half hour, so a panel left open overnight still says the morning's. */
const REMINDED = 'minion.notices.reminded'
async function remindFromCalendars() {
  let said = {}
  try { said = JSON.parse(localStorage.getItem(REMINDED) || '{}') || {} } catch { said = {} }
  const who = Object.values(byId).filter((m) => (m.panels || []).includes('calendar'))
  const seen = new Set()
  for (const m of who) {
    let data
    try { data = await api(`/api/calendar?minion=${encodeURIComponent(m.id)}`) } catch { continue }
    if (!data?.today) continue
    const today = data.today
    const next = new Date(`${today}T12:00:00Z`)
    next.setUTCDate(next.getUTCDate() + 1)
    const tomorrow = next.toISOString().slice(0, 10)
    for (const e of data.events || []) {
      const when = e.date === today ? 'today' : e.date === tomorrow ? 'tomorrow' : null
      if (!when || !e.title) continue
      const key = `${e.date}|${e.title}|${when}`
      if (said[key] || seen.has(key)) continue
      seen.add(key)
      said[key] = today
      notices.event({ type: 'reminder', minion: m.id, minionName: e.kind === 'deadline' ? '' : m.name,
                      title: e.title, date: e.date, when, kind: e.kind })
    }
  }
  // Only what is still about today or later is worth remembering.
  const cut = new Date(Date.now() - 3 * 86400000).toISOString().slice(0, 10)
  for (const [key, day] of Object.entries(said)) if (day < cut) delete said[key]
  try { localStorage.setItem(REMINDED, JSON.stringify(said)) } catch { /* not kept: said again next load */ }
}
setInterval(() => { if (Object.keys(byId).length) remindFromCalendars() }, 30 * 60 * 1000)

/* The calendar's scope: this minion's dates, or everyone's in one calendar. Remembered
   in the page. In each minion's file is read the same way as its own tab reads it, and every
   entry and phase carries whose it is -- so the day sheet edits the right minion's line. */
const CALENDAR_SCOPE_KEY = 'minion.calendar.scope'
function calendarScope() {
  try { return localStorage.getItem(CALENDAR_SCOPE_KEY) === 'all' ? 'all' : 'mine' } catch { return 'mine' }
}
let calendarRequest = 0
async function fillCalendar(minionId) {
  const request = ++calendarRequest
  const scope = calendarScope()
  book.calendar.setScope(scope)
  try {
    if (scope !== 'all') {
      const data = await api(`/api/calendar?minion=${encodeURIComponent(minionId)}`)
      if (request !== calendarRequest) return
      return book.fillCalendar(data, byId[minionId]?.name)
    }
    const who = Object.values(byId).filter((m) => (m.panels || []).includes('calendar'))
    const all = await Promise.all(who.map((m) => api(`/api/calendar?minion=${encodeURIComponent(m.id)}`)
      .then((data) => ({ m, data })).catch(() => ({ m, data: null }))))
    if (request !== calendarRequest) return
    const events = []
    const spans = []
    const seen = new Set()
    let today = null
    for (const { m, data } of all) {
      if (!data) continue
      today = today || data.today
      for (const e of data.events || []) {
        // The shared deadlines file is read by every minion; one deadline is one entry.
        const key = e.kind === 'deadline' ? `d|${e.date}|${e.title}` : `${m.id}|${e.date}|${e.title}`
        if (seen.has(key)) continue
        seen.add(key)
        events.push({ ...e, minion: e.kind === 'deadline' ? (e.minion || m.id) : m.id,
                      minionName: e.kind === 'deadline' ? '' : m.name, minionColor: m.color })
      }
      for (const s of data.spans || []) spans.push({ ...s, minion: m.id, minionName: m.name, color: m.color })
    }
    book.fillCalendar({ events, spans: spans.sort((a, b) => (a.from > b.from ? 1 : -1)), today, files: [] }, '')
  } catch {
    show(t('app.calendar.loadFailed'), true)
  }
}

/* Whichever tab is in front asks for its own contents. A tab nobody opened
   costs nothing, which is the point of fetching here rather than on show(). */
async function fillPanel(id, minionId) {
  if (!minionId) return
  if (id === 'book') return fillBook(minionId)
  if (id === 'calendar') return fillCalendar(minionId)
  if (id === 'files') return fillFiles(minionId)
  if (id === 'focus') return fillFocus(minionId)
}

/* Which tabs this minion has anything in. Asked for rather than assumed: the
   answer changes as the minion works, and drawing a tab that opens onto
   nothing is the thing the plan warned about from the first page. */
async function livePanels(minionId) {
  try {
    const data = await api(`/api/panels?minion=${encodeURIComponent(minionId)}`)
    return data.panels || []
  } catch {
    return []          // fall back to what the minion declares
  }
}

let bookOpening = 0
async function openBook(minionId) {
  const opening = ++bookOpening
  // Show the panel before scanning the vault for available tabs.
  book.show(minionId, byId)
  bookOpen.setAttribute('aria-pressed', 'true')
  await Promise.all([
    fillPanel(book.panel, minionId),
    book.panel === 'book' ? Promise.resolve() : fillBook(minionId),
    livePanels(minionId).then((panels) => {
      if (opening !== bookOpening || !book.open || book.minion !== minionId) return
      book.retab(byId, panels)
    }),
  ])
}

bookOpen.addEventListener('click', () => {
  if (book.open) {
    book.hide()
    bookOpen.setAttribute('aria-pressed', 'false')
  }
  else if (current) openBook(current.id)
})

/* The way back to an unfinished minion. On the name rather than on the face:
   the face in the row is 30 pixels of drawing and a second control inside it
   would be a target nobody can hit. */
const finish = document.createElement('button')
finish.type = 'button'
finish.className = 'name-finish'
finish.textContent = t('app.draft.finish')
finish.hidden = true
finish.addEventListener('click', () => {
  if (current) carryOn(current)
})
nameEl.after(finish)

/* What the user had typed and not sent, per minion -- kept across a reload or a restart of the panel,
   not only across switching minion. Written on every keystroke and on the way out. */
const DRAFTS_KEY = 'minion.drafts'
const drafts = new Map((() => {
  try { return Object.entries(JSON.parse(localStorage.getItem(DRAFTS_KEY) || '{}')) } catch { return [] }
})())
function keepDrafts() {
  if (current) drafts.set(current.id, field.value)
  const kept = Object.fromEntries([...drafts].filter(([, text]) => text && text.trim()))
  try { localStorage.setItem(DRAFTS_KEY, JSON.stringify(kept)) } catch { /* kept for this page only */ }
}
field.addEventListener('input', keepDrafts)
addEventListener('pagehide', keepDrafts)

/* Words handed back to the box -- a message the user took back, or one a stopped run never sent. Added
   under whatever the user has started typing, never over it. */
function intoBox(text) {
  field.value = field.value.trim() ? `${field.value}\n${text}` : text
  field.dispatchEvent(new Event('input'))
  form.classList.toggle('ready', Boolean(field.value.trim()))
  typing(true)
  field.setSelectionRange(field.value.length, field.value.length)
}
/* What a minion looks like on screen: its name, its colour, the tint the ball wears, the
   placeholder and the window's title. Split out of wear() because it is needed on its
   own: when the user edits the minion the user is already talking to, the save has nothing to switch to and
   the panel kept wearing the old name and the old colour until a reload. Everything else wear()
   does -- the conversation, the notebook, the pickers -- belongs to MOVING to a minion, not to
   the minion changing under them. */
function reface(minion) {
  if (!minion) return
  nameEl.textContent = minion.name
  document.getElementById('minion-field').textContent = minion.field || ''
  document.documentElement.style.setProperty('--tint', minion.color)
  if (visual) visual.setColor(minion.color)
  field.placeholder = t('app.composer.placeholder', { name: minion.name })
  document.title = `${minion.name} · Groo`
  layout?.wear(minion)
}

/* The minion on screen, kept in this browser so a reload comes back to it. A convenience of this
   window only, like the look above: no route, nothing in a file. A minion that is gone falls back
   to the first. */
const CURRENT_KEY = 'minion-on-screen'

/* `seat`: the conversation of it the voice is with, when that is a second session in the split view -- the page's one minion is still the minion itself. */
function wear(minion, seat = minion.id) {
  voiceSeat = seat !== minion.id ? seat : null
  try { localStorage.setItem(CURRENT_KEY, minion.id) } catch { /* the first one after a reload */ }
  queueMicrotask(() => notices.refresh())
  convSize = null
  queueMicrotask(() => loadContext(minion.id))
  if (current) drafts.set(current.id, field.value)
  field.value = drafts.get(minion.id) || ''
  current = minion
  tray.show(minion.id)                // its own pictures waiting above the box, not the last agent's
  form.classList.toggle('ready', Boolean(field.value.trim()) || tray.has(minion.id))
  // The meter speaks for this minion's engine (plan.js).
  showClaude(lastLimits, lastSpent)
  paintSky(themeNow)
  finish.hidden = !minion?.draft
  drawTongue(minion)
  // Each minion has its own notebook, so switching means fetching the other
  // one rather than adding to the page that is already open.
  if (book.open) openBook(minion.id)
  // The picker follows the minion, because the setting belongs to the minion.
  updateModelPicker()
  // The picker follows the minion here too: the tool belongs to the minion.
  driverPick.value = minion.driver || 'claude'
  reface(minion)
  markFamily()
  paintSuggestion()
  api('/api/watch', { method: 'POST', body: JSON.stringify({ minion: seat }) }).catch(() => {})
  drawState()
}

/* ---- input ------------------------------------------------------------- */

field.addEventListener('input', () => {
  form.classList.toggle('ready', field.value.trim().length > 0)
})

/* Typing still works, but it is the fallback now: the face is the way in. */

const pendingSubmissions = new Map()
/* Commands typed into the box. The panel runs them itself, on every engine. */
const COMMANDS = [
  { name: '/help', says: t('app.cmd.help') },
  { name: '/clear', says: t('app.cmd.clear') },
  { name: '/new', says: t('app.cmd.new') },
  { name: '/resume', says: t('app.cmd.resume') },
  { name: '/compact', says: t('app.cmd.compact') },
  // Claude's only: Codex's own app has no such meter, so the panel does not show one there.
  { name: '/context', says: t('app.cmd.context'), engines: ['claude'] },
  { name: '/usage', says: t('app.cmd.usage') },
  { name: '/model', says: t('app.cmd.model') },
  { name: '/engine', says: t('app.cmd.engine') },
  { name: '/stop', says: t('app.cmd.stop') },
  { name: '/export', says: t('app.cmd.export') },
]
const ALIASES = { '/cost': '/usage', '/status': '/usage', '/driver': '/engine' }
// The commands the engine of the minion on screen has.
function commandsHere() {
  const engine = current?.driver || 'claude'
  return COMMANDS.filter((c) => !c.engines || c.engines.includes(engine))
}
// → Sonnet 5: by value or label, whole or in part, among what this engine offers.
function findChoice(list, word) {
  const w = word.toLowerCase()
  return list.find((c) => c.value.toLowerCase() === w || c.label.toLowerCase() === w)
    || list.find((c) => c.value.toLowerCase().includes(w) || c.label.toLowerCase().includes(w))
}
function enginesHere() {
  const all = driverOffer || [{ value: 'claude', label: 'Claude Code' }]
  return all.filter((d) => !current?.drivers_allowed || current.drivers_allowed.includes(d.value))
}
/* The minion's own skills are commands too, as in Claude Code: `/pdf make this a pdf`. The
   server sends the engine the skill's text with their words under it, on every engine and in the lock.
   Asked when the user types a slash, and again after a minute, so a skill given a moment ago shows up. */
const skillShelf = new Map()   // minion id -> { at, list }
async function loadSkills(minionId) {
  const held = skillShelf.get(minionId)
  if (held && Date.now() - held.at < 60000) return held.list
  skillShelf.set(minionId, { at: Date.now(), list: held?.list || [] })
  try {
    const data = await api(`/api/my-skills?minion=${encodeURIComponent(minionId)}`)
    skillShelf.set(minionId, { at: Date.now(), list: data.skills || [] })
  } catch {}
  return skillShelf.get(minionId).list
}
function skillsHere() { return (current && skillShelf.get(current.id)?.list) || [] }
function isSkill(text) {
  const typed = text.slice(1).split(/\s/, 1)[0].toLowerCase()
  return skillsHere().some((s) => s.name.toLowerCase() === typed)
}
const slash = document.createElement('ul')
slash.className = 'slash-menu'
slash.hidden = true
form.append(slash)
let slashOn = 0   // the highlighted row: arrows move it, Enter runs it
function runSlash(name) {
  // A skill waits for what the user wants done with it; a command of the panel runs at once.
  if (isSkill(name)) { field.value = `${name} `; paintSlash(); field.dispatchEvent(new Event('input')); return }
  field.value = name; paintSlash(); form.requestSubmit()
}
function markSlash(index) {
  const rows = [...slash.children]
  if (!rows.length) return
  slashOn = (index + rows.length) % rows.length
  rows.forEach((row, i) => row.classList.toggle('on', i === slashOn))
  rows[slashOn].scrollIntoView({ block: 'nearest' })
}
function paintSlash() {
  const typed = field.value.trim()
  const asking = typed.startsWith('/') && !typed.includes(' ')
  if (asking && current && !skillShelf.has(current.id)) loadSkills(current.id).then(paintSlash)
  const own = skillsHere().map((s) => ({ name: `/${s.name}`, says: s.says || s.title, skill: true }))
  const shown = asking
    ? [...commandsHere(), ...own].filter((c) => c.name.toLowerCase().startsWith(typed.toLowerCase()) && c.name !== typed) : []
  slash.replaceChildren(...shown.map((c, i) => {
    const item = document.createElement('li')
    const pick = document.createElement('button')
    pick.type = 'button'
    pick.tabIndex = -1   // the caret stays in the box; the arrows do the choosing
    pick.dataset.name = c.name
    pick.append(Object.assign(document.createElement('b'), { textContent: c.name }),
                Object.assign(document.createElement('span'), { textContent: c.says }))
    if (c.skill) pick.append(Object.assign(document.createElement('i'), { textContent: t('app.skill.tag') }))
    pick.addEventListener('mousedown', (event) => event.preventDefault())
    pick.addEventListener('click', () => runSlash(c.name))
    pick.addEventListener('mousemove', () => { if (slashOn !== i) markSlash(i) })
    item.append(pick)
    return item
  }))
  slash.hidden = !shown.length
  if (shown.length) markSlash(0)
}
field.addEventListener('input', paintSlash)
/* What the user might say next, greyed in the empty box; Tab or → takes it (as Claude Code
   does). The minion writes it as the last line of its answer and hub.py cuts it out (split_suggestion).
   One per minion, gone once the user sends anything. */
const suggestions = new Map()
function paintSuggestion() {
  if (!current) return
  const next = suggestions.get(current.id)
  field.placeholder = next ? `${next}   ⇥ Tab` : t('app.composer.placeholder', { name: current.name })
}
function takeSuggestion() {
  const next = current && suggestions.get(current.id)
  if (!next || field.value) return false
  field.value = next
  suggestions.delete(current.id)
  paintSuggestion()
  field.dispatchEvent(new Event('input'))
  field.setSelectionRange(next.length, next.length)
  return true
}
form.addEventListener('submit', () => {
  if (current && suggestions.delete(current.id)) paintSuggestion()
}, true)

// Capture, so it runs before layout.js's Enter-sends and the page's Escape-stops.
field.addEventListener('keydown', (event) => {
  if (slash.hidden && (event.key === 'Tab' || event.key === 'ArrowRight') && !event.isComposing
      && !event.shiftKey && takeSuggestion()) {
    event.preventDefault()
    event.stopImmediatePropagation()
    return
  }
  // The last thing the user sent, back into an empty box to change and send again -- as a
  // terminal does. Only when the box is empty, so the arrow still moves through what the user is writing.
  if (slash.hidden && event.key === 'ArrowUp' && !event.isComposing && !field.value && current) {
    const last = book.minion === current.id ? book.lastMine() : ''
    if (last) {
      event.preventDefault()
      intoBox(last)
      return
    }
  }
  if (slash.hidden || event.isComposing) return
  const keys = { ArrowDown: 1, ArrowUp: -1 }
  if (event.key in keys) markSlash(slashOn + keys[event.key])
  else if ((event.key === 'Enter' && !event.shiftKey) || event.key === 'Tab') {
    runSlash(slash.children[slashOn]?.querySelector('button')?.dataset.name || field.value.trim())
  } else if (event.key === 'Escape') slash.hidden = true
  else return
  event.preventDefault()
  event.stopImmediatePropagation()
}, true)

/* A command's answer is a line in the notebook, under the command that asked for it: the line under
   the ball is hidden in the layout, and an answer nobody sees reads as a command that did nothing.
   Local to the screen, not saved in the conversation. */
function commandSays(minionId, name) {
  return (text, isError = false) => {
    if (!(book.open && book.minion === minionId)) return show(text, isError)
    book.add({ who: 'tool', tool: isError ? `${name} ✕` : name, text, err: isError }, byId)
  }
}

async function command(text) {
  const minionId = current.id
  const [typed, ...rest] = text.split(/\s+/)
  const name = ALIASES[typed.toLowerCase()] || typed.toLowerCase()
  const arg = rest.join(' ').trim()
  const tell = commandSays(minionId, name)
  field.value = ''
  form.classList.remove('ready')
  paintSlash()
  try {
    if (name === '/help') {
      const own = (await loadSkills(minionId)).map((s) => ({ name: `/${s.name}`, says: t('app.skill.says', { says: s.says || s.title }) }))
      if (book.open && book.minion === minionId) {
        for (const c of [...commandsHere(), ...own]) book.add({ who: 'tool', tool: c.name, text: c.says }, byId)
      } else show([...commandsHere(), ...own].map((c) => `${c.name} ${c.says}`).join(' · '))
    } else if (name === '/clear') {
      // The conversation on screen is deleted, not set aside: the next message starts a new one.
      const data = await api(`/api/conversations?minion=${encodeURIComponent(minionId)}`)
      const open = (data.conversations || []).find((c) => c.active)
      if (!open) return tell(t('app.cmd.clearNone'))
      const out = await api('/api/conversation', { method: 'POST', body: JSON.stringify({ minion: minionId, act: 'delete', id: open.id }) })
      await onConversation(minionId, out)
      layout?.refreshChats()
      tell(t('app.cmd.cleared'))
    } else if (name === '/new') {
      const out = await api('/api/conversation', { method: 'POST', body: JSON.stringify({ minion: minionId, act: 'new' }) })
      await onConversation(minionId, out)
      layout?.refreshChats()
    } else if (name === '/resume') {
      const data = await api(`/api/conversations?minion=${encodeURIComponent(minionId)}`)
      const before = (data.conversations || []).find((c) => !c.active)
      if (!before) return tell(t('app.cmd.resumeNone'))
      const out = await api('/api/conversation', { method: 'POST', body: JSON.stringify({ minion: minionId, act: 'open', id: before.id }) })
      await onConversation(minionId, out)
      layout?.refreshChats()
      tell(t('app.cmd.resumed', { title: before.title || t('app.cmd.untitled') }))
    } else if (name === '/compact') {
      await api('/api/compact', { method: 'POST', body: JSON.stringify({ minion: minionId }) })
    } else if (name === '/context' && (current.driver || 'claude') !== 'claude') {
      tell(t('app.cmd.contextClaudeOnly'))
    } else if (name === '/context') {
      await loadContext(minionId)
      tell(contextLine() || t('app.cmd.contextNone'))
    } else if (name === '/usage') {
      try { showQuota(await api('/api/quota')) } catch {}
      tell((account.dataset.tipSub || t('app.usage.none')).split(BREAK).join(' · '))
    } else if (name === '/model') {
      const list = modelsFor(current.driver)
      if (!arg) {
        const now = list.find((m) => m.value === current.model)?.label || current.model || t('app.model.default')
        return tell(t('app.cmd.modelNow', { now, list: list.map((m) => m.label).join(' · ') }))
      }
      const pick = findChoice(list, arg)
      if (!pick) return tell(t('app.cmd.modelUnknown', { name: arg, list: list.map((m) => m.label).join(' · ') }), true)
      if (pick.locked) { pick.onInfo?.(); return tell(t('app.cmd.modelLocked', { model: pick.label }), true) }
      if (await changeModel(pick.value, tell)) tell(t('app.cmd.modelSwitched', { name: current.name, model: pick.label }))
    } else if (name === '/engine') {
      const list = enginesHere()
      if (!arg) {
        return tell(t('app.cmd.engineNow', {
          engine: DRIVER_NAMES[current.driver || 'claude'] + (brokerNote(current) ? ' · ' + brokerNote(current) : ''),
          list: list.map((d) => d.label).join(' · ') }))
      }
      const pick = findChoice(list, arg)
      if (!pick) return tell(t('app.cmd.engineUnknown', { name: arg, list: list.map((d) => d.label).join(' · ') }), true)
      if (pick.value === (current.driver || 'claude')) return tell(t('app.cmd.engineAlready', { name: current.name, engine: pick.label }))
      await changeDriver(pick.value, tell)
    } else if (name === '/export') {
      await exportConversation(minionId, tell)
    } else if (name === '/stop') {
      const facts = factsOf(minionId)
      if (!facts.working && !facts.speaking && !facts.waiting) return tell(t('app.cmd.stopNone'))
      stopPressed()
      if (facts.speaking) await api('/api/interrupt', { method: 'POST', body: '{}' })
      await api('/api/stop', { method: 'POST', body: JSON.stringify({ minion: minionId }) })
    } else if ((await loadSkills(minionId)).some((s) => `/${s.name.toLowerCase()}` === name)) {
      // Sent before the shelf had arrived: it is a skill after all, so it goes as a message.
      field.value = text
      form.requestSubmit()
    } else {
      field.value = text
      tell(t('app.cmd.unknown'), true)
    }
  } catch (error) {
    tell(error.status ? error.message : t('app.server.unreachable'), true)
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault()
  const text = field.value.trim()
  if ((!text && !tray.has(current?.id)) || busy || !current) return
  // One of this minion's skills goes as a message: the server hands the engine the skill with it.
  if (text.startsWith('/') && !text.includes('\n') && !isSkill(text)) return command(text)
  // Another minion working is no longer a reason to refuse anything, and neither is this one:
  // the server hands the words to the run that is going, at its own safe point.
  const minionId = current.id
  const joining = factsOf(minionId).working
  //: the run stops and these words are the next turn.
  const now = joining && event.submitter?.classList.contains('send-now')
  field.value = ''
  keepDrafts()
  form.classList.remove('ready')
  caption.stop()
  reply.classList.remove('in')
  try {
    // Its pictures and files ride at the end, a line each (ui/attached.js); an upload still going is waited for.
    const files = await tray.lines(minionId)
    const message = [text, ...files].filter(Boolean).join('\n')
    if (!message) throw Object.assign(new Error(t('app.upload.failed')), { status: 400 })
    const key = `${minionId}:${message}`
    if (!pendingSubmissions.has(key)) pendingSubmissions.set(key, crypto.randomUUID())
    await api(now ? '/api/ask-now' : '/api/ask', { method: 'POST', body: JSON.stringify({ minion: minionId, text: message, request_id: pendingSubmissions.get(key) }) })
    pendingSubmissions.delete(key)
    tray.clear(minionId)
    // Said once, plainly: it is not being ignored and it did not start anything over.
    if (joining && !now) show((current?.id === minionId ? '' : byId[minionOf(minionId)]?.name + ': ') + t('app.ask.joined'))
  } catch (error) {
    if (current?.id === minionId) {
      if (!field.value) field.value = text
      form.classList.toggle('ready', Boolean(field.value.trim()))
    } else if (!drafts.get(minionId)) drafts.set(minionId, text)
    show(error.status ? t('app.ask.failedWhy', { why: error.message }) : t('app.ask.unreachable'), true)
  }
})

/* A question card in the notebook, answered.

   ONE call now, and it carries the ids. It used to be two -- write the answers
   on the card, then send the reply like any new message -- and the second one was refused whenever
   the minion still counted as working, which is exactly when a minion has just asked something.
   An answer is not a new task: it belongs to the run that asked, and the run and question ids on
   the way out are what keep it from reaching any other run. */
async function sendAnswer(minionId, id, answers, text) {
  if (suggestions.delete(minionId) && current?.id === minionId) paintSuggestion()
  try {
    await api('/api/answer', { method: 'POST', body: JSON.stringify({
      minion: minionId, id, answers, reply: text, run_id: factsOf(minionId).run_id || null }) })
  } catch (error) {
    show(error.status ? error.message : t('app.answer.failed'), true)
    if (book.minion === minionId) fillBook(minionId)
  }
}

/* The face is the whole interaction. Tap once and it listens; tap again and it
   answers; tap while it is talking and it stops. One target, three meanings,
   each one obvious from what it is doing at that moment. */
function stopPressed() {
  stoppingUntil = performance.now() + STOP_HOLD_MS
  visual?.setMood('idle')
}

disc.addEventListener('click', () => {
  const state = stage.dataset.state
  // The press after a stop is the same intent pressed twice, not.
  if (performance.now() < stoppingUntil) return
  if (state === 'speaking') {
    stopPressed()
    api('/api/interrupt', { method: 'POST', body: '{}' }).catch(() => {})
  } else if (state === 'thinking') {
    // A minion that went off reading half the vault: one tap stops the run
    // without ending the conversation -- that one, and nobody else.
    stopPressed()
    api('/api/stop', { method: 'POST', body: JSON.stringify({ minion: current?.id }) }).catch(() => {})
  } else if (state === 'listening') {
    api('/api/listening', { method: 'POST', body: JSON.stringify({ on: false }) }).catch(() => {})
  } else if (state === 'idle') {
    api('/api/listening', { method: 'POST', body: JSON.stringify({ on: true, minion: current?.id }) })
      .catch(() => show(t('app.mic.failed'), true))
  }
})

/* Escape gets them out of whatever is happening, whatever that is.

   The user pressed by accident, it listened, and stopping the microphone was what
   sent the question -- so the press became a turn and there was nothing that
   would call it back. Tapping the sphere while it thinks has always stopped
   the run, but nothing on screen said so and an invisible gesture is not a
   way out of a mistake.

   One key, three meanings, and it never sends anything: listening throws the
   recording away, thinking stops the run, speaking stops the voice. */
addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return
  const state = stage.dataset.state
  if (state === 'listening') {
    api('/api/listening', { method: 'POST', body: JSON.stringify({ on: false, drop: true }) })
      .catch(() => {})
  } else if (state === 'thinking') {
    stopPressed()
    api('/api/stop', { method: 'POST', body: JSON.stringify({ minion: current?.id }) }).catch(() => {})
  } else if (state === 'speaking') {
    stopPressed()
    api('/api/interrupt', { method: 'POST', body: '{}' }).catch(() => {})
  } else if (book.open) {
    book.hide()
    bookOpen.setAttribute('aria-pressed', 'false')
  }
})

/* Space does the same thing, so the hand can stay off the mouse. It is a
   toggle, not a hold: a key you have to keep down is the sister program's job. */
addEventListener('keydown', (event) => {
  // Space talks to the sphere -- unless the user is typing, in which case space is
  // a space. The guard was `form.hidden`, which knew about the one text box
  // that existed when it was written; every field added since (the day sheet,
  // the setup dialog) silently lost its space bar. The user hit it writing a logo
  // description and got no spaces at all. A shortcut has to ask where the
  // keystroke was going, not which box it knows about.
  if (event.code === 'Space' && form.hidden && !typingInto(event.target)) {
    event.preventDefault()
    if (stage.dataset.state === 'thinking') {
      toggleListening()
    } else if (stage.dataset.state === 'speaking') {
      // Cutting in: the voice
      // stops and then the microphone opens, in that order, so it does not hear the minion's last
      // word. The sphere keeps its one meaning -- a tap while it speaks only stops the voice.
      const who = current?.id
      api('/api/interrupt', { method: 'POST', body: '{}' })
        .catch(() => {})
        .then(() => api('/api/listening', { method: 'POST', body: JSON.stringify({ on: true, minion: who }) }))
        .catch(() => show(t('app.mic.failed'), true))
    } else {
      disc.click()
    }
  }
})

/* ---- which voice, and how much of it is left --------------------------- */

/* Claude's chip, and the card behind it.

   Like Claude Code's own popup: a bar per allowance, its percentage, and when it
   resets. That is a better answer than token totals -- tokens are what was
   spent, and what the user actually needs to know is how much is left before the
   panel stops answering.

   The numbers come from the CLI's rate-limit events. Whatever they carry is
   rendered; whatever they do not is left out rather than filled in with a
   guess, and the field names are logged once per window so a shape change
   shows up as a line in the log instead of a bar stuck at zero.

   Windows are kept apart. The five-hour and the weekly arrive as separate
   events, and a single slot meant the second erased the first. */

/* A real newline, written once: an escape inside a generated file is one
   round of quoting away from becoming the thing it was escaping. */
const BREAK = String.fromCharCode(10)

const WINDOW_NAMES = {
  five_hour: t('app.window.fiveHour'),
  fiveHour: t('app.window.fiveHour'),
  session: t('app.window.session'),
  weekly: t('app.window.weekly'),
  week: t('app.window.weekly'),
  opus_weekly: t('app.window.opusWeekly'),
}

function windowName(key) {
  return WINDOW_NAMES[key] || key
}

/* A percentage out of whatever the event calls its parts. Returns null when
   the event does not carry the numbers at all, so the caller can say nothing
   rather than say zero. */
function usedShare(info) {
  if (!info) return null
  const pick = (...names) => {
    for (const name of names) {
      const v = info[name]
      if (typeof v === 'number') return v
    }
    return null
  }
  const percent = pick('percentUsed', 'percent_used', 'usedPercent', 'utilization')
  if (percent !== null) return percent > 1 ? Math.round(percent) : Math.round(percent * 100)
  const used = pick('used', 'usedTokens', 'consumed')
  const limit = pick('limit', 'total', 'maxTokens', 'allowed')
  if (used !== null && limit) return Math.round((used / limit) * 100)
  return null
}

function resetClock(info) {
  const at = info && (info.resetsAt || info.resets_at)
  if (!at) return ''
  const when = new Date(at * (at > 1e12 ? 1 : 1000))
  const hours = Math.round((when - Date.now()) / 3600000)
  const clock = `${String(when.getHours()).padStart(2, '0')}:${String(when.getMinutes()).padStart(2, '0')}`
  return hours > 20 ? t('app.reset.inDays', { clock, days: Math.round(hours / 24) }) : clock
}

/* How big the conversation on screen is: read after every turn and on every switch. */
let convSize = null
let lastLimits = null
let lastSpent = null
// Each subscription's usage, read from the engines by the server (plan_usage.py).
let lastPlan = null
async function loadContext(minionId) {
  try {
    const data = await api(`/api/context?minion=${encodeURIComponent(minionId)}`)
    if (current?.id !== minionId) return
    convSize = data
    compactSwitch.setAttribute('aria-checked', String(data.auto_compact !== false))
    showClaude(lastLimits, lastSpent)
  } catch {}
}
function contextLine() {
  if (!convSize?.tokens) return ''
  const k = (v) => t('app.num.thousands', { n: number(Math.round(v / 1000)) })
  const mode = convSize.auto_compact === false ? t('app.context.manual') : t('app.context.auto')
  return convSize.limit
    ? t('app.context.lineOf', { size: k(convSize.tokens), limit: k(convSize.limit), mode })
    : t('app.context.line', { size: k(convSize.tokens), mode })
}

/* The spent window that still stops Claude, as [key, event], or null. Mirrors allowance.blocked. */
function spentWindow(windows) {
  const open = ['allowed', 'allowed_warning']
  return windows.find(([, e]) => {
    if (!e || e.status !== 'rejected' || open.includes(e.info?.overageStatus)) return false
    const at = e.resets_at || e.info?.resetsAt
    return !(at && at * 1000 <= Date.now())
  }) || null
}

function showClaude(limits, spent) {
  lastLimits = limits
  lastSpent = spent
  const windows = Object.entries(limits || {})
  const shares = windows
    .map(([key, event]) => [key, usedShare(event && event.info), resetClock(event && event.info)])
    .filter(([, share]) => share !== null)

  // The tightest allowance drives the bar, because it is the one that will
  // stop the conversation first. The rest are in the card.
  const worst = shares.reduce((a, b) => (b[1] > (a ? a[1] : -1) ? b : a), null)
  const limited = windows.some(([, e]) => e && e.status && e.status !== 'allowed')

  // Manual compaction and a conversation at its limit: the meter is the only thing that will say so.
  const full = convSize?.auto_compact === false && convSize.limit && convSize.tokens >= convSize.limit * 0.9
  account.classList.toggle('warn', limited || full || Boolean(worst && worst[1] >= 85))
  account.classList.toggle('off', !worst && !limited)
  accountFill.style.width = `${worst ? Math.min(100, worst[1]) : 0}%`
  // A percentage needs an allowance to be a percentage of, and the CLI only
  // reports one when it is close to a limit -- so most of the time there is
  // nothing to draw and the meter read "—", which looks
  // broken. The turns and tokens are counted from every reply, always, so
  // that is what it says instead: a real number rather than a blank.
  const turns = spent && spent.turns
  // Spent (/): the meter says so and when it comes back, the same rule the
  // server stops turns by (allowance.py) -- rejected, no extra usage paying on, reset not yet passed.
  const out = spentWindow(windows)
  clearTimeout(showClaude.again)
  if (out) {
    const at = out[1].resets_at || out[1].info?.resetsAt
    // Redrawn at the reset time, so the meter frees itself when Claude does.
    if (at) showClaude.again = setTimeout(() => showClaude(lastLimits, lastSpent), Math.max(0, at * 1000 - Date.now()) + 1000)
    account.classList.add('warn')
    accountFill.style.width = '100%'
  }
  // Used up: only the share, and the ring red -- when it comes back is in the card.
  accountText.textContent = out
    ? percent(100)
    : worst
      ? t('app.account.share', { share: worst[1], window: windowName(worst[0]) })
      : (limited ? t('app.account.limited') : turns ? t('app.account.turns', { n: number(turns) }) : '—')

  const lines = shares.map(([key, share, clock]) =>
    t('app.account.window', { window: windowName(key), share }) + (clock ? t('app.account.renews', { clock }) : ''))
  if (spent && spent.turns) {
    const n = (v) => number(Math.round(v))
    lines.push(t('app.account.spentLine', { turns: n(spent.turns), tokens: n(spent.input + spent.output) }))
  }
  const size = contextLine()
  if (size) lines.unshift(size)
  if (!shares.length) {
    // Say why there is no bar, rather than leaving them to guess whether the
    // panel is broken or the plan is untouched.
    lines.push(t('app.account.noLimits'))
  }
  account.dataset.tipSub = lines.length ? lines.join(BREAK) : t('app.account.noNumbers')

  // What the engine itself says about the plan (a meter for Codex and for
  // Claude). It speaks for the engine of the minion on screen, and the card lists both. Claude's
  // own "rejected" event above still wins while it lasts: it is the engine refusing right now.
  const engine = current?.driver || 'claude'
  account.dataset.tip = ENGINE_NAMES[engine] || engine
  const meter = planMeter(lastPlan, engine)
  account.classList.toggle('spent', Boolean(out))
  if (meter && !(engine === 'claude' && out)) {
    account.classList.toggle('spent', Boolean(meter.spent))
    account.classList.remove('off')
    account.classList.toggle('warn', meter.warn || full)
    accountFill.style.width = `${meter.percent}%`
    accountText.textContent = meter.text
    if (meter.spent?.resets_at) {
      showClaude.again = setTimeout(() => showClaude(lastLimits, lastSpent),
        Math.max(0, meter.spent.resets_at * 1000 - Date.now()) + 1000)
    }
  } else if (!meter && engine !== 'claude') {
    // Nothing read yet for this engine: say nothing rather than Claude's numbers under its name.
    account.classList.add('off')
    account.classList.remove('warn')
    accountFill.style.width = '0%'
    accountText.textContent = '—'
  }
  // Only the engine on screen: a customer may hold one subscription and not the other.
  const planned = planLines(lastPlan && lastPlan[engine] ? { [engine]: lastPlan[engine] } : null)
  if (planned.length) {
    const rest = lines.filter((line) => line !== t('app.account.noLimits'))
    account.dataset.tipSub = [...planned, ...rest].join(BREAK)
  }
  // The usage card over the ring (layout.js), drawn from this and nothing else.
  account.usage = usageCard(lastPlan, engine, convSize?.minion && convSize.minion !== current?.id ? null : convSize)
  account.dispatchEvent(new CustomEvent('usage'))
  for (const update of paneMeters.values()) update()
}

/* The usage ring for one conversation of the split view: the same ring and card as the composer's, for the plan of THAT minion's engine. On
   the engine of the minion on screen it says what the composer's says (Claude's own refusal included);
   on the other it reads the plan as the server last read it. No context size here: that is only known
   for the conversation on screen. */
const paneMeters = new Map()
function usageFor(id, find = () => byId[id]) {
  const source = { account: document.createElement('div'), fill: document.createElement('span'), text: document.createElement('span') }
  source.account.append(source.fill, source.text)
  const update = () => {
    const m = find()
    if (!m) return
    const engine = m.driver || 'claude'
    const same = engine === (current?.driver || 'claude')
    const meter = planMeter(lastPlan, engine)
    const spent = same ? account.classList.contains('spent') : Boolean(meter?.spent)
    const share = spent ? 100 : same ? (parseFloat(accountFill.style.width) || 0) : (meter?.percent || 0)
    source.fill.style.width = `${share}%`
    source.text.textContent = spent ? percent(100) : same ? accountText.textContent : (meter?.text || '—')
    source.account.classList.toggle('spent', spent)
    source.account.classList.toggle('warn', same ? account.classList.contains('warn') : Boolean(meter?.warn))
    source.account.usage = usageCard(lastPlan, engine, null)
    source.account.dispatchEvent(new CustomEvent('usage'))
  }
  const el = usageRing(source)
  paneMeters.set(id, update)
  update()
  return { el, update, stop: () => { if (paneMeters.get(id) === update) paneMeters.delete(id) } }
}

/* The card's own controls: compacting on its own, and at what size. */
document.addEventListener('usage-edit', async (e) => {
  const change = e.detail || {}
  try {
    await api('/api/compact', { method: 'POST', body: JSON.stringify({ minion: current?.id, ...change }) })
    if ('auto' in change) compactSwitch.setAttribute('aria-checked', String(change.auto))
  } catch (why) {
    show(t('app.compact.failed', { why: why.message || why }), true)
  }
  if (current?.id) loadContext(current.id)
})

function showQuota(q) {
  if (!q) return
  lastPlan = q.plan || lastPlan
  showClaude(q.limits, q.spent)
  if (q.cli_model && q.cli_model !== cliModel) {
    cliModel = q.cli_model
    // Only moves a picker that has nothing of its own to show.
    // This legacy quota value is shared across sessions, so it cannot label
    // the currently selected minion's model reliably.
  }
  backendPick.value = q.backend
  // Say when this is not the voice the user picked. The panel falls back on its own
  // when a service refuses -- which is the right thing to do mid-sentence --
  // but it left them hearing a voice the user had not chosen with nothing on screen
  // saying so, wondering whether the model had changed underneath them.
  const voiceRow = document.getElementById('backend')
  voiceRow.classList.toggle('borrowed', Boolean(q.auto_switched))
  voiceRow.dataset.tip = q.auto_switched ? t('app.voice.fallback') : t('app.voice.label')
  voiceRow.dataset.tipSub = q.auto_switched
    ? t('app.voice.fallbackWhy', { why: q.switch_reason || t('app.voice.chosenFailed') })
    : t('app.voice.tipSub')
  // Each voice has a different thing to watch: Gemini a per-minute cap,
  // Google a monthly free allowance, the standby nothing at all.
  if (q.backend === 'google') {
    const used = q.google?.chirp3
    meter.classList.remove('off')
    const share = used ? Math.min(100, used.percent) : 0
    meterFill.style.width = share + '%'
    meter.classList.toggle('full', share >= 100)
    meterText.textContent = share >= 100 ? t('app.quota.used') : t('app.quota.monthly', { share })
    // Into the card, not into a `title`. The exact figures are the reason
    // anyone hovers this, and they were the last thing still being handed to
    // the browser to draw.
    meter.dataset.tipSub = used
      ? t('app.quota.chars', { used: number(used.used), allowed: number(used.allowed) })
      : t('app.quota.free')
    return
  }

  meter.dataset.tip = t('app.quota.tip')
  meter.dataset.tipSub = t('app.quota.tipSub')

  const gemini = q.backend === 'gemini'
  meter.classList.toggle('off', !gemini)
  if (!gemini) {
    // Only Gemini counts requests; nothing else reaches here.
    meterFill.style.width = '0%'
    meterText.textContent = t('app.quota.unlimited')
    return
  }
  const percent = Math.min(100, q.percent)
  meterFill.style.width = percent + '%'
  meter.classList.toggle('full', q.used >= q.limit)
  meterText.textContent = q.used >= q.limit
    ? t('app.quota.freesIn', { s: Math.ceil(q.frees_in) })      // when it frees up matters more than the number
    : t('app.quota.percent', { n: percent })
}

async function pollQuota() {
  // The allowance refills on a rolling minute, so the number moves on its own
  // even when nothing is happening. Cheap enough to just ask.
  if (!document.hidden) {
    try { showQuota(await api('/api/quota')) } catch {}
  }
  setTimeout(pollQuota, 3000)
}

/* The keyboard is the exception now, not the default. It arrives when asked
   for and leaves on Escape, so the sphere is never sitting behind a box. */
let layout = null           // the two-panel layout (ui/layout.js): the composer never hides there
let split = null            // two or three conversations side by side (ui/split.js), made in start()
function typing(on) {
  if (layout) {
    if (on) { field.focus(); requestAnimationFrame(() => field.focus()) } else field.blur()
    return
  }
  form.hidden = !on
  write.setAttribute('aria-pressed', String(on))
  // A field that was display:none a moment ago may not take focus yet, so try
  // now and again on the frame that paints it.
  if (on) { field.focus(); requestAnimationFrame(() => field.focus()) }
  else { field.value = ''; form.classList.remove('ready') }
}

write.addEventListener('click', () => typing(form.hidden))

/* Is this keystroke somebody's typing? Any field, anywhere on the page,
   including ones inside dialogs this file has never heard of. */
function typingInto(target) {
  if (!(target instanceof HTMLElement)) return false
  return target.isContentEditable
    || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
}

addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !form.hidden) typing(false)
})

/* ---- live state -------------------------------------------------------- */

/* What the backend says is running, now. Called on the way in and every time the event stream
   reconnects: a run does not belong to this page, and nothing the page does ends one. */
async function catchUp() {
  try {
    const data = await api('/api/runs')
    const running = new Set()
    for (const run of data?.runs || []) {
      running.add(run.minion)
      onState({ minion: run.minion, working: run.working, speaking: run.speaking,
                listening: run.listening, waiting: run.waiting || run.run_state === 'waiting_user',
                run_id: run.run_id, run_state: run.run_state })
      if (run.minion === current?.id && run.detail) busyWith(run.detail)
    }
    // Anything the page thought was working and the backend does not know about is over.
    for (const id of Object.keys(stateOf)) {
      if (!running.has(id) && (factsOf(id).working || factsOf(id).waiting)) {
        onState({ minion: id, working: false, speaking: false, listening: false, waiting: false })
      }
    }
  } catch {}
}

function listen() {
  // No token on this URL any more -- the cookie goes with it, which is the
  // whole reason the handshake exists.
  const source = new EventSource('/api/events')

  source.onmessage = (message) => {
    const event = JSON.parse(message.data)
    notices.event(event)
    // End motions already exist in the glass scene; scope them to this agent's live run.
    const ended = event.type === 'task' ? event.task : null
    const endMood = taskMood(ended, current?.id, factsOf(current?.id).run_id)
    if (endMood) {
      visual?.setKind?.('')
      visual?.setMood?.(endMood)
    }
    // The work page (ui/work.js) follows each step and what it gave back, live.
    if ((event.type === 'activity' && event.tool) || event.type === 'tool-result') {
      document.dispatchEvent(new CustomEvent('work-step', { detail: event }))
    }
    if (event.type === 'job' && event.job) trackJob(event)
    if (event.type === 'state') onState(event)
    else if (event.type === 'reading') {
      readingFor = event.on ? event.minion : (readingFor === event.minion ? null : readingFor)
      book.setReading?.(event.id || null, Boolean(event.on && event.minion === book.minion))
      drawState()
    }
    else if (event.type === 'level') { if (visual) visual.setLevel(event.value) }
    // Their voice, not the minion's: it moves the sphere while the user talks.
    else if (event.type === 'mic') { if (visual) visual.setMic(event.value) }
    else if (event.type === 'quota') showQuota(event)
    else if (event.type === 'activity') {
      // Every step is kept, per minion; what is SHOWN is the short version of the last few
      // (ui/activity.js). Four reads of one file are one line, not four.
      const who = event.minion || current?.id
      if (event.run_id && liveRunOf(who) && event.run_id !== liveRunOf(who)) return
      if (event.tool && event.minion) statusTools.set(event.minion, event.tool)
      const line = event.tool ? activity.push(who, event.tool, event.detail, event.run_id)
                              : activity.say(who, event.detail)
      if (who === current?.id) busyWith(line)
    }
    else if (event.type === 'permission') showPermission(event)
    // A limit event carries the account's state but not the spend, so the
    // last known totals are asked for rather than dropped -- the chip showing
    // "limited" and forgetting the numbers is a worse state than either.
    else if (event.type === 'limit') api('/api/quota').then(showQuota).catch(() => {})
    else if (event.type === 'plan') { lastPlan = event.plan; showClaude(lastLimits, lastSpent) }
    else if (event.type === 'models') { engineModels = event.models || {}; updateModelPicker(); split?.repaint() }
    else if (event.type === 'backend') backendPick.value = event.name
    // Saved somewhere else (another window, or the page itself a moment ago). Read it again;
    // a draft the user has not saved stays theirs.
    else if (event.type === 'preferences' && event.revision !== prefs.revision && current) {
      prefs.load(current.id).then(() => {
        if (!Object.keys(prefs.draft).length) for (const key of APPEARANCE_KEYS) applyAppearance(key, prefs.snapshot.appearance[key])
        if (settingsPage.open) settingsPage.refresh()
      }).catch(() => {})
    }
    // One was made. It joins the row now rather than at the next restart.
    else if (event.type === 'family') greetNewcomers(event.added)
    // One has been proposed, and the question is waiting.
    else if (event.type === 'proposal') askedForOne()
    else if (event.type === 'action') approval.take(event)
    // While the user is still talking. Same line the final transcript lands on, so
    // the words settle in place instead of jumping somewhere else when the user
    // stops -- and marked, because a sentence that is still being revised
    // should not look as certain as one that is finished.
    else if (event.type === 'saying') { show(event.text, false, true); reply.classList.add('draft'); liveWords(event) }
    else if (event.type === 'heard') { show(event.text, false, true); reply.classList.remove('draft'); liveWords(event) }

    /* The answer. Handed to the caption rather than dropped on the line:
       it comes out a sentence at a time, in step with the voice if there is
       one and typed at reading speed if there is not. The full text still
       goes to the notebook below, which is where an answer is kept. */
    else if (event.type === 'said' && event.who !== 'you' && (event.minion || current?.id) === current?.id) {
      reply.classList.remove('err', 'mine', 'draft')
      caption.say(event.text)
    }
    // And the piece the player is saying right now, from hub.py. The words on
    // the line become the words in the air, to the syllable -- same string.
    else if (event.type === 'caption' && (!event.minion || event.minion === current?.id)) caption.piece(event.text)
    // Into the notebook as well as onto the line, for whichever minion it
    // belongs to -- and only drawn if that is the one being read.
    // `said` only. A spoken sentence arrives as `heard` first and `said`
    // second, and taking both wrote every question twice.
    if (event.type === 'said') {
      const who = event.minion || current?.id
      // Which row the voice is on, for the stop button on it.
      if ((event.who || 'you') !== 'you' && event.id) {
        lastSaid.set(who, event.id)
        if (who === book.minion && factsOf(who).speaking) book.setReading?.(event.id, true)
      }
      if ((event.who || 'you') === 'you' && who === current?.id) layout?.refreshChats()
      if (book.open && book.minion === who) {
        const entry = {id: event.id, who: event.who || 'you', text: event.text, questions: event.questions,
                       answers: event.answers, answer_to: event.answer_to, at: event.at,
                       queued: event.queued, guidance_id: event.guidance_id, run_id: event.run_id}
        if (bookLoading?.minion === who) bookLoading.entries.push(entry)
        book.add(entry, byId)
      }
    } else if (event.type === 'task' && event.task && book.open && event.task.minion === book.minion) {
      // Where a turn ended up, in the notebook (instead of the tasks tab). A turn that
      // finished normally already says so with its answer; only the other endings get a line.
      // However it ended, words still being written are not coming: that row goes.
      if (event.task.state !== 'running') { book.unwrite(); book.live?.(null, event.task.id) }
      const word = TASK_END[event.task.state]
      // `plain`: how a turn ended is not a step, and must never be folded into the run of steps
      // above it -- it is the one line in that stretch the user is looking for.
      if (word) book.add({ who: 'tool', plain: true, tool: word, text: String(event.task.detail || '').slice(0, 240) }, byId)
    } else if (event.type === 'activity' && event.tool && book.open && event.minion === book.minion) {
      // The tool's own name, not the Arabic for it: the notebook reads it (one place for this
      // line and for the same line coming back out of the saved conversation) and groups by what
      // kind of thing it is.
      const entry = {id: event.id, who: 'tool', tool: event.tool, text: event.detail || ''}
      if (event.view) entry.view = event.view
      if (bookLoading?.minion === event.minion) bookLoading.entries.push(entry)
      book.add(entry, byId)
    } else if (event.type === 'unsaid' && event.minion) {
      if (book.minion === event.minion) book.unsaid(event.id)
      // A pane's words go back into its own box (ui/split.js), not into this one as well.
      if (!split?.has(event.minion)) {
        if (event.minion === current?.id) intoBox(event.text || '')
        else drafts.set(event.minion, [drafts.get(event.minion), event.text].filter(Boolean).join('\n'))
      }
    } else if (event.type === 'sent' && event.minion && book.minion === event.minion) {
      book.sent(event.id)
    } else if (event.type === 'writing' && book.open && event.minion === book.minion
               && bookLoading?.minion !== event.minion) {
      // The reply as far as it is written, redrawn in place; the finished `said` replaces it.
      book.writing(event.minion, event.text, byId)
    }
    else if (event.type === 'context' && event.minion === current?.id) {
      convSize = { ...(convSize || {}), tokens: event.tokens, limit: event.limit, base: event.base, cap: event.cap }
      showClaude(lastLimits, lastSpent)
    }
    else if (event.type === 'answered' && event.minion && book.minion === event.minion) {
      book.answered(event.id, event.answers || [], byId)
    }
    // A job the allowance cut off, and whether it carries on by itself when it renews.
    else if (event.type === 'stalled' && event.minion) {
      if (book.minion === event.minion) book.stalled(event)
      // Words the user had waiting for the allowance, taken back: into their box, unless the user is writing there.
      if (event.returned && current?.id === event.minion && !split?.on && !field.value.trim()) {
        field.value = event.returned
        field.dispatchEvent(new Event('input'))
        form.classList.add('ready')
      } else if (event.returned && current?.id !== event.minion && !drafts.get(event.minion)) {
        drafts.set(event.minion, event.returned)
      }
    }
    else if (event.type === 'suggest' && event.minion) {
      if (event.text) suggestions.set(event.minion, event.text)
      if (event.minion === current?.id) paintSuggestion()
    }
    else if (event.type === 'error') { book.settle(); show(event.message, true) }
    else if (event.type === 'note') { book.settle(); show(event.message) }
    // Last, so a state is already in stateOf when the pane reads it.
    split?.event(event)
  }

  /* While the user talks, straight into the notebook of the minion the user is talking to.
     The line under the ball is hidden by the
     layout; the notebook is where the user is looking. */
  function liveWords(event) {
    const who = event.minion || current?.id
    if (!event.text || !book.open || book.minion !== who) return
    book.draft(event.text, byId)
  }

  // A dropped stream means the app closed. Retry quietly rather than showing
  // an error for something that fixes itself when it comes back.
  source.onerror = () => {
    document.getElementById('state-label').textContent = t('app.stream.lost')
    source.close(); setTimeout(listen, 1500)
  }
  // A stream that came back missed whatever happened while it was away.
  // And a panel that restarted forgot the second sessions beside: they are asked for again.
  source.onopen = () => { catchUp(); split?.reopen() }
}

// Tell the launcher when the panel is actually on screen.
//
// Two frames, not one: the first callback runs before that frame is painted,
// so reporting there times the scheduling and not the seeing. The second runs
// after the first frame has been composited, which is the moment the user can
// look at the window and find something in it.
//
// Sent once per page load. It is the only honest end for a startup number --
// every other stage is the program talking to itself.
function reportFirstFrame() {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    api('/api/booted', {
      method: 'POST',
      body: JSON.stringify({
        at: Date.now(),
        webgl: Boolean(visual),
        // Everything the browser spent before our code ran at all: process
        // start, profile load, the page and its modules over the wire.
        page_ms: Math.round(performance.now()),
        // Their window, not the one being tested in.
        //
        // A black band along the edges turned out to be the scene sized from
        // the window while the canvas was laid out by a scrollbar-free host,
        // and it was invisible in every measurement taken here because the
        // testing browser had no scrollbars. Recorded from now on so the next
        // report of a display difference starts with their numbers.
        view: (() => {
          const root = document.documentElement
          const cv = document.querySelector('.field-host canvas')
          const r = cv && cv.getBoundingClientRect()
          return {
            win: [innerWidth, innerHeight],
            client: [root.clientWidth, root.clientHeight],
            scroll: [root.scrollWidth, root.scrollHeight],
            canvas: r ? [Math.round(r.x), Math.round(r.y),
                         Math.round(r.width), Math.round(r.height)] : null,
            buffer: cv ? [cv.width, cv.height] : null,
            dpr: devicePixelRatio,
          }
        })(),
      }),
    }).catch(() => {})     // a startup that cannot be logged still started
  }))
}

/* A minion made while the panel was open.

   The row is redrawn rather than appended to, because a new minion can arrive
   anywhere in the order and the row is cheap to rebuild. Whoever was selected
   stays selected: being switched to a stranger mid-thought because a file
   changed on disk would be the panel deciding who the user is talking to. */
async function greetNewcomers(added = []) {
  try {
    const data = await api('/api/minions')
    if (!data.minions?.length) return
    for (const m of data.minions) byId[m.id] = m
    drawFamily(data.minions, false)
    split?.prune(new Set(data.minions.map((m) => m.id)))
    // The one we were talking to, by id -- the object itself is a new one now.
    const staying = data.minions.find((m) => m.id === current?.id)
    // Its name or its colour may be what changed (the edit window saves through the same event),
    // so the one on screen is worn again rather than only ticked in the row.
    if (staying) { current = staying; reface(staying); markFamily() }
    else if (data.minions[0]) wear(data.minions[0])
    const names = added.map((id) => byId[id]?.name).filter(Boolean)
    if (names.length) show(t('app.family.joined', { names: names.join(t('app.list.and')) }), false)
  } catch { /* the row it already has is still true */ }
}

async function start() {
  // Opened in the shape it was left in, rather than built as dust and
  // switched a frame later -- the second way is a visible flicker of the wrong
  // ball on every single load.
  visual = mountVisual('glass')
  // One of the two, always. The stylesheet keeps the flat disc, the waves and
  // the charge ring invisible until it is told which world it is in -- so the
  // circle from the first design stops flashing on screen during the few
  // hundred milliseconds it takes the canvas to come up, and still appears in
  // full on a machine that has no WebGL to fall back from.
  stage.classList.add(visual ? 'webgl' : 'flat')
  // Only while building. Outside that the endpoint is not registered at all,
  // and a POST to a route that is not there is a console error nobody can act
  // on.
  seat().then(() => { if (dev) reportFirstFrame() }).catch(() => {})

  // The opening is over. Taking the class off is not cosmetic: while it is on,
  // anything that lands in the family row animates in on a boot delay -- which
  // is right for the minions drawn during the first second and wrong for the
  // one made at four in the afternoon. Two seconds past the last
  // keyframe, so a slow first fetch still gets its cascade -- and the last
  // keyframe moved when the whole panel was halved (the corners now
  // finish at 2540ms), so this moved with it -- and again, when the
  // opening was halved once more (the corners now finish at 1270ms). It is a
  // consequence of those numbers, not a number of its own.
  setTimeout(() => document.body.classList.remove('boot'), 3300)

  try {
    const data = await api('/api/minions')
    // Asked only when there is no finished agent: a draft in a chosen home opens the panel.
    const home = finished(data.minions) ? null : await api('/api/home').catch(() => null)
    if (needsFirstRun({ home, minions: data.minions })) {
      // No family yet: a fresh copy. The first run asks where the agents will live and makes the
      // first one (firstrun.js); the line under the ball says so for anyone the sheet does not reach.
      document.body.classList.remove('laying')
      show(t('app.family.none'), true)
      return firstRun({ api, post, drafts: data.minions.filter((m) => m.draft) })
    }
    for (const m of data.minions) byId[m.id] = m
    // Before wear(), which sets the picker to the minion it draws.
    offerDrivers(data.drivers)
    drawFamily(data.minions)
    layout = mountLayout({ book, api, getCurrent: () => current, getVisual: () => visual, fillFiles, openBook,
                           doingOf: (key) => doingWord(factsOf(key)),
                           approvals: approval, askAgent: async (text, { send = false } = {}) => {
                             if (!send) { intoBox(text); field.focus(); return }
                             // A page action is its own message, preserving an unfinished draft and attachments.
                             const id = current?.id
                             if (!id) return
                             try {
                               await api('/api/ask', { method: 'POST', body: JSON.stringify({ minion: id, text, request_id: crypto.randomUUID() }) })
                             } catch (error) { show(error.status ? error.message : t('app.ask.unreachable'), true) }
                           },
                           settingsOpen: document.getElementById('settings-open'), chooser, onConversation })
    const first = byId[remembered(CURRENT_KEY, '')] || data.minions[0]
    wear(first)
    split = makeSplit({
      api, factsOf, bookOptions, taskEnd: TASK_END,
      // Its own row under every box: the pickers for its minion, its mic, its files, and
      // the speaker, which is one switch for the whole panel and only mirrored here.
      tools: {
        pickers: pickersFor,
        listen: (id) => toggleListening(id),
        attach: (id) => { chooseFor = id; chooser.click() },
        speaker: document.getElementById('reply-voice'),
        usage: usageFor,
      },
      family: () => byId,
      tell: (text) => show(text, true),
      voiceId: () => voiceSeat || current?.id,
      // The user wrote to that one: the voice and the page's one minion go with it (hub._on_screen). A
      // second session of a minion takes the voice as itself, and the page the minion.
      onVoice: (id) => {
        const minion = byId[minionOf(id)]
        if (minion && id !== (voiceSeat || current?.id)) wear(minion, id)
      },
      // The big ball is put away while the panes are up; each has its own.
      onEnter: () => visual?.pause?.(true),
      onLeave: (id) => {
        visual?.pause?.(false)
        // Back to one conversation: the minion's own, whichever of its sessions was kept.
        const minion = byId[minionOf(id)]
        if (minion && (minion.id !== current?.id || voiceSeat)) wear(minion)
        drawState()
      },
      ball: () => (visual?.kind === 'glass'
        ? { background: remembered(BACKGROUND_KEY, 'layers'), inside: remembered(INSIDE_KEY, 'smoke') } : null),
    })
    // No mark beside the row any more: a side conversation is on a face's own menu (faceMenu).
    // In the capsule, beside the dashed face it is about: over the page it sat on the row and on
    // the notices, see-through, and could not be read on a light sky.
    document.querySelector('.family-capsule')?.append(draftLine)
    split.restore()             // the panes the user had before the reload
    paintListen(false)          // the row was rebuilt by mountLayout a line ago
    syncPreferences(first.id)
    showQuota(data.quota)
    showPermission(data.pending)
    approval.load()             // the gate's calls already waiting before this page existed
    if (data.pending) notices.event({ type: 'permission', ...data.pending })
    for (const card of data.conflicts || []) notices.event({ type: 'conflict', ...card })   // edits held for the user
    pollQuota()
    loadModels()
    remindFromCalendars()
    onState(data.state || {})
    notices.event({ type: 'state', ...(data.state || {}) })
    // And whatever was already running before this page existed. A run lives in the backend, so
    // opening, reloading or reconnecting asks it rather than guessing from events it missed.
    catchUp()
    // Writing first, voice as the extra: off until the user turns it on.
    voiceMode.set(remembered(VOICE_KEY, 'off') === 'on')
    listen()
    // A proposal that was written while the panel was shut is still a
    // question waiting for an answer, so it is asked on the way in too.
    askedForOne()
  } catch {
    // Nothing got laid out: the old page shows the words rather than an empty screen.
    document.body.classList.remove('laying', 'layout')
    show(t('app.token.invalid'), true)
  }
}

start()
