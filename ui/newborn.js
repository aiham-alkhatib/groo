/* Making a minion from one sentence.

   THE FIRST VERSION ASKED FIVE QUESTIONS AND THAT WAS THE BUG

   A name, an id, a face, what it does in two words, and how it talks.
   Something is wrong with each: the id is the
   program's problem, "what it does in two words" is not a question anyone can
   answer, and the character is the one thing a minion has always chosen for
   itself -- a box that types one for it breaks the oldest habit in this
   family. Every one of them wrote its own.

   WHAT IT ASKS NOW

   One question: what do you want it to do? The user writes it in their own words, presses the
   button, and a whole minion comes back -- name, face, character, and the
   skills off this machine's shelf that fit it. Then the user edits anything the user likes
   and presses the other button.

   The design costs one engine call, made on that press and never while the user
   types. There is a second door for anyone who already knows what they want --
   "fill it in myself" -- which costs nothing and asks for two fields.

   A lone open question leaves people not knowing what to type, so
   the question carries its own instructions: what this page is, and what
   goes in the box. A page whose whole design is "ask a person one open
   question" has to say what a good answer looks like, or the open question is
   just a blank wall.

   Under them is the starter shelf (ui/starters.js): whole ready descriptions,
   searched by keyword, that fill the box when pressed -- the place a person
   goes when they cannot describe what they want, or do not yet know. Type
   "health" and the food, exercise and habits ones come up; type "business" and the
   business ones do. It is also the doorway to specialist minions, which is why
   the list lives in its own file and this page only draws it.

   The face is picked from a shelf -- every face laid out side by side, picked by
   looking. The skills are cards with what each one does, under a search box,
   because a bare name means nothing to anyone who cannot see what a skill is.

   THE FACE IS NOT REQUIRED, AND THE ID IS NOT ASKED FOR

   Nothing picked means the egg, and the egg means the minion has not chosen
   yet. The id is worked out and never shown here; it lives in the minion's
   settings if the user ever wants to change it.

   AND NOTHING HERE WRITES

   `POST /api/newborn` is the only thing in this program that makes a minion,
   and it runs because a person pressed the button at the foot of this page.
   The minion it makes arrives able to do nothing -- rule 3 -- so the last thing
   this page offers is the door to the permissions screen. That door does not open by
   itself: it is
   a button. A minion holding nothing is safe, so nothing about the grant is
   urgent enough to take the moment away from them. */

import { shelf as faces } from './shapes.js'
import { shelf as starterShelf, READY, READY_POWERS } from './starters.js'
import { t, lang } from './i18n.js'
import { explainIn } from './ask.js'

// The starter shelf in the language of the page: an English page showing Arabic briefs
// is a shelf nobody on it can read.
const { starters: STARTERS, categories: CATEGORIES, search } = starterShelf(lang)

/* The ready agents first, and the ideas shelf without them or the starters they took in
   as tracks: a starter that is now a track of a ready agent would be the same job twice on one page. */
const AGENTS = READY.map((id) => STARTERS.find((s) => s.id === id)).filter(Boolean)
const AWAY = new Set(AGENTS.flatMap((s) => [s.id, ...(s.absorbs || [])]))
const IDEAS = STARTERS.filter((s) => !AWAY.has(s.id))
const IDEA_SHELVES = Object.entries(CATEGORIES).filter(([key]) => IDEAS.some((s) => s.cat === key))

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}

const FALLBACK = ['#5cd6c0', '#f07a9c', '#8fd15c', '#d1a05c', '#7c9cff', '#e05c5c', '#c05cf0', '#5cb8f0']
// The face a minion wears until it has picked one. An egg, on purpose.
const UNHATCHED = '\u{1F423}'

/* `from` is a draft to carry on: the page opens on its second step with what was
   saved -- the description, the name, the face, the colour, the switches and the skills -- and
   finishing it writes over the same id instead of making a second minion beside it. */
export function newbornPage(api, { onMade, from } = {}) {
  const wrap = el('div', 'newborn')

  /* ================================ step one: pick or describe ========== */
  /* Three ways in, in the order most people need them:

       1. a ready agent -- one press, and the second step opens filled: its tracks, its panel, its board
          and its skills, with no design call and nothing to write;
       2. their own words -- the box and the design call, as before;
       3. ideas -- the old shelf of briefs, folded away, for the one who does not know what to write.

     There is no card of instructions over the box: the names and the order say what
     this page is, and the help is one press away. */
  const ask = el('div', 'newborn-ask')

  let taken = ''                   // the starter whose text is in the box now
  let tracks = []                  // a ready agent's tracks (starters.js), born with it
  let readySkills = []             // and its skills, as index ids: fetched from their source at the birth
  let board = ''                   // and its board ('companies'), made empty at its birth
  let rail = []                    // and its side panel's pages (ui/rail.js); none is files and profile

  // What a starter carries besides its words, taken whenever its text goes into the box.
  function takeStarter(s) {
    want.value = s.text
    taken = s.id
    tracks = Array.isArray(s.tracks) ? s.tracks.map((tr) => ({ name: tr.name, note: tr.note || '' })) : []
    board = s.board || ''
    rail = Array.isArray(s.rail) ? [...s.rail] : []
    readySkills = Array.isArray(s.skills) ? s.skills.filter((k) => typeof k === 'string' && k.includes(':')) : []
  }

  /* ---- the ready agents ---- */
  const readyBox = el('section', 'newborn-ready')
  readyBox.append(el('h3', 'newborn-section-h', t('newborn.ready.title')))
  const readyList = el('div', 'newborn-ready-list')
  for (const s of AGENTS) {
    const row = el('button', 'newborn-agent')
    row.type = 'button'
    row.dir = 'auto'
    if (s.color) row.style.setProperty('--kin', s.color)
    const disc = el('span', 'newborn-agent-face', s.emoji)
    disc.setAttribute('aria-hidden', 'true')
    const words = el('span', 'newborn-agent-words')
    words.append(el('b', 'newborn-agent-name', s.title))
    const lanes = el('span', 'newborn-agent-tracks')
    for (const tr of s.tracks || []) lanes.append(el('span', null, tr.name))
    words.append(lanes)
    const go = el('span', 'newborn-agent-go')
    go.setAttribute('aria-hidden', 'true')
    row.append(disc, words, go)
    row.addEventListener('click', () => makeReady(s))
    readyList.append(row)
  }
  readyBox.append(readyList)

  /* ---- their own words ---- */
  const own = el('section', 'newborn-own')
  const ownHead = el('div', 'newborn-own-head')
  const ownTitle = el('h3', 'newborn-section-h', t('newborn.own.title'))
  ownTitle.id = 'newborn-own-title'
  const helpButton = el('button', 'newborn-help')
  helpButton.type = 'button'
  helpButton.textContent = '?'
  helpButton.setAttribute('aria-label', t('newborn.guide.box.title'))
  helpButton.title = t('newborn.guide.box.title')
  helpButton.setAttribute('aria-haspopup', 'dialog')
  helpButton.setAttribute('aria-expanded', 'false')
  ownHead.append(ownTitle, helpButton)

  /* What goes in the box, in a small window behind the (it was a card of eight lines above the
     box, then a list that dropped open under the title). */
  helpButton.addEventListener('click', () => explainIn(t('newborn.guide.box.title'), t('help.newborn.box'), helpButton))

  const want = el('textarea', 'newborn-input newborn-want')
  want.rows = 3
  want.dir = 'auto'
  want.placeholder = t('newborn.want.placeholder')
  want.setAttribute('aria-labelledby', ownTitle.id)

  const askFoot = el('div', 'newborn-ask-foot')
  const design = el('button', 'skill-get', t('newborn.ask.design'))
  design.type = 'button'
  const byHand = el('button', 'skill-chip', t('newborn.ask.byHand'))
  byHand.type = 'button'
  const askSay = el('p', 'newborn-say')
  askSay.setAttribute('role', 'status')
  askSay.textContent = t('newborn.ask.costs')
  askFoot.append(askSay, byHand, design)
  own.append(ownHead, want, askFoot)

  /* ---- ideas ----

     The starter shelf (ui/starters.js): whole briefs, searched by keyword, that fill the box when
     pressed -- the place a person goes when they cannot describe what they want. Folded: the ready agents above are the first answer, and fifty cards open under them leave
     a person lost. Searched by keyword rather than by title, because the word a
     person types is almost never the word a title is written in; the synonyms live in each starter's `keys`. */
  const shelfBox = el('details', 'newborn-starters')
  const shelfSummary = el('summary', 'newborn-starters-summary')
  shelfSummary.append(el('span', 'newborn-section-h', t('newborn.ideas.title')),
    el('small', 'newborn-hint', String(IDEAS.length)))
  shelfBox.append(shelfSummary)
  const shelfFind = el('input', 'newborn-search')
  shelfFind.type = 'search'
  shelfFind.placeholder = t('newborn.starters.search.placeholder')
  shelfFind.setAttribute('aria-label', t('newborn.starters.search.label'))

  const cats = el('div', 'newborn-cats')
  const catButtons = new Map()
  let cat = 'all'
  const starterList = el('div', 'newborn-starter-list')
  const starterSay = el('small', 'newborn-hint')
  starterSay.setAttribute('role', 'status')

  function paintStarters() {
    // The matching itself is starters.js's -- the page draws the shelf, it does
    // not own the rule for finding things on it, and the test checks the same
    // one the page runs.
    const asked = shelfFind.value.trim()
    const found = search(asked).filter((s) => !AWAY.has(s.id) && (asked || cat === 'all' || s.cat === cat))
    if (!found.length) {
      starterList.replaceChildren(el('p', 'skills-empty', t('newborn.starters.empty')))
    } else {
      starterList.replaceChildren(...found.map((s) => {
        const card = el('button', 'newborn-starter')
        card.type = 'button'
        card.dir = 'auto'
        card.setAttribute('aria-pressed', String(taken === s.id))
        card.append(el('span', 'newborn-starter-face', s.emoji))
        const words2 = el('span', 'newborn-starter-words')
        words2.append(el('b', 'newborn-starter-title', s.title), el('small', 'newborn-starter-hint', s.hint))
        card.append(words2)
        card.addEventListener('click', () => {
          takeStarter(s)
          paintStarters()
          // The text is the point, and it is above them: put it back on screen
          // and in the box, so the next thing the user does is read and edit it.
          want.scrollIntoView({ block: 'center', behavior: 'smooth' })
          want.focus()
          want.setSelectionRange(want.value.length, want.value.length)
        })
        return card
      }))
    }
    // Searching looks across every shelf on purpose: a word the user typed should not
    // be hidden by a tab the user happens to be standing on.
    starterSay.textContent = asked
      ? t('newborn.starters.count.found', { found: found.length, total: IDEAS.length, word: asked })
      : ''
  }

  for (const [key, label] of [['all', t('newborn.starters.category.all')], ...IDEA_SHELVES]) {
    const tab = el('button', 'newborn-cat', label)
    tab.type = 'button'
    tab.setAttribute('aria-pressed', String(key === cat))
    tab.addEventListener('click', () => {
      cat = key
      shelfFind.value = ''
      for (const [other, button] of catButtons) button.setAttribute('aria-pressed', String(other === cat))
      paintStarters()
    })
    catButtons.set(key, tab)
    cats.append(tab)
  }
  // Typing searches every shelf, so the tabs have to say so rather than leave a
  // shelf lit while the results are coming from all of them.
  shelfFind.addEventListener('input', () => {
    if (shelfFind.value.trim() && cat !== 'all') {
      cat = 'all'
      for (const [other, button] of catButtons) button.setAttribute('aria-pressed', String(other === 'all'))
    }
    paintStarters()
  })
  shelfBox.append(shelfFind, cats, starterList, starterSay)
  paintStarters()

  // Every idea is a track of a ready agent now, or gone: a folded box that opens on
  // nothing is not drawn. A starter added later brings it back.
  ask.append(readyBox, own, ...(IDEAS.length ? [shelfBox] : []))

  /* ================================ step two: the minion =============== */
  const shape = el('div', 'newborn-shape')
  shape.hidden = true

  /* The face and the colour behind the disc: a ready or designed agent arrives wearing
     both, and ninety faces open above its name were the first thing on the page. One press opens them. */
  const top = el('div', 'newborn-top')
  const disc = el('button', 'newborn-face')
  disc.type = 'button'
  disc.title = t('newborn.look.change')
  disc.setAttribute('aria-label', t('newborn.look.change'))
  disc.setAttribute('aria-expanded', 'false')
  const glyph = el('span', 'newborn-glyph')
  disc.append(glyph)

  const faceBox = el('div', 'newborn-colour')
  faceBox.hidden = true
  faceBox.id = 'newborn-look'
  disc.setAttribute('aria-controls', faceBox.id)
  disc.addEventListener('click', () => {
    faceBox.hidden = !faceBox.hidden
    disc.setAttribute('aria-expanded', String(!faceBox.hidden))
    if (!faceBox.hidden) faceShelf.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: 'nearest' })
  })
  faceBox.append(el('span', 'newborn-key', t('newborn.face.label')))

  /* The shelf, not a dropdown. Eighteen glyphs behind a select
     was the smallest possible version of a choice that is made by looking; the
     old dialog already had the full sheet, so it is the same sheet here. The
     first cell is the egg -- let it choose for itself -- and it is what a page nobody
     touches sends. */
  let face = ''                    // '' = no choice made; the egg goes out
  const faceShelf = el('div', 'newborn-faces')

  function faceCell(value, label) {
    const cell = el('button', 'newborn-face-cell', value || UNHATCHED)
    cell.type = 'button'
    cell.dataset.face = value
    if (label) { cell.title = label; cell.classList.add('newborn-face-none') }
    cell.setAttribute('aria-label', label || value)
    cell.setAttribute('aria-pressed', String(value === face))
    cell.addEventListener('click', () => setFace(value))
    return cell
  }

  function paintFaces(extra = '') {
    const all = extra && !faces().includes(extra) ? [extra, ...faces()] : faces()
    faceShelf.replaceChildren(faceCell('', t('newborn.face.none')), ...all.map((g) => faceCell(g)))
  }

  function setFace(value) {
    face = value
    for (const cell of faceShelf.children) cell.setAttribute('aria-pressed', String(cell.dataset.face === value))
    paint()
  }

  const swatches = el('div', 'newborn-swatches')
  const pick = el('input', 'newborn-pick')
  pick.type = 'color'
  pick.setAttribute('aria-label', t('newborn.colour.pick'))
  const hex = el('input', 'newborn-hex')
  hex.type = 'text'
  hex.dir = 'ltr'
  hex.spellcheck = false
  hex.maxLength = 7
  hex.setAttribute('aria-label', t('newborn.colour.hex'))
  const colourRow = el('div', 'newborn-colour-row')
  colourRow.append(pick, hex)
  faceBox.append(faceShelf, el('span', 'newborn-key', t('newborn.colour.label')), swatches, colourRow)

  // The labels say it; the lines under them went (rule).
  const form = el('div', 'newborn-form')
  const fields = {}
  function field(key, label) {
    const box = el('label', 'newborn-field')
    box.append(el('span', 'newborn-key', label))
    const input = el('input', 'newborn-input')
    input.type = 'text'
    input.dir = 'auto'
    box.append(input)
    fields[key] = input
    form.append(box)
    return input
  }
  const nameIn = field('name', t('newborn.name.label'))
  const fieldIn = field('field', t('newborn.field.label'))
  top.append(disc, form)

  // What it said about itself, and why it is shaped this way. Read only: the user
  // asked that nobody type a character for a minion, and that the place to
  // change one is the minion's own settings, afterwards.
  const said = el('div', 'newborn-said')
  said.hidden = true

  /* The skills, as cards with a search box over them.

     They were chips with the description hidden in a `title`, on a shelf of
     thirty-six, nobody could
     tell what a skill is or what it does. A tooltip is not an answer to that,
     and neither is a name like `pdf` on its own. So: what a skill is, in a
     line; what each one does, on its card; and a box to find one by name when
     the user already knows which the user wants. */
  const skillsBox = el('div', 'newborn-skills')
  const skillsHead = el('div', 'newborn-skills-head')
  skillsHead.append(el('span', 'newborn-key', t('newborn.skills.label')))
  // What a skill is, behind a like the box's guide (it was a paragraph over the shelf).
  const skillsHelp = el('button', 'newborn-help', '?')
  skillsHelp.type = 'button'
  skillsHelp.title = t('newborn.skills.what.title')
  skillsHelp.setAttribute('aria-label', t('newborn.skills.what.title'))
  skillsHelp.setAttribute('aria-haspopup', 'dialog')
  skillsHelp.setAttribute('aria-expanded', 'false')
  skillsHelp.addEventListener('click', () =>
    explainIn(t('newborn.skills.what.title'), t('help.newborn.skills'), skillsHelp))
  const skillsFind = el('input', 'newborn-search')
  skillsFind.type = 'search'
  skillsFind.placeholder = t('newborn.skills.search.placeholder')
  skillsFind.setAttribute('aria-label', t('newborn.skills.search.label'))
  skillsHead.append(skillsHelp, skillsFind)
  const skillsShelf = el('div', 'newborn-skill-list')
  const skillsNote = el('small', 'newborn-hint', t('newborn.skills.loading'))
  skillsBox.append(skillsHead, skillsShelf, skillsNote)

  const foot = el('div', 'newborn-foot')
  const say = el('p', 'newborn-say')
  say.setAttribute('role', 'status')
  const back = el('button', 'skill-chip', t('newborn.back'))
  back.type = 'button'
  const later = el('button', 'skill-chip', t('newborn.draft'))
  later.type = 'button'
  const make = el('button', 'skill-get', t('newborn.make'))
  make.type = 'button'
  foot.append(say, back, later, make)

  // A ready agent's tracks, under its name: its conversations will already sit under these.
  const tracksSay = el('p', 'newborn-tracks')
  tracksSay.hidden = true

  // No rule card over the button any more: what it can do is said in the box above, before the press.
  shape.append(top, faceBox, tracksSay, said, skillsBox, foot)
  wrap.append(ask, shape)

  /* ================================ state ============================== */
  let entry = { color: FALLBACK[0], _palette: FALLBACK, _taken: [] }
  let shelfSkills = []           // every skill on this machine
  let assigned = {}              // skill id -> the minions that hold it
  let groupSaid = []             // the five switches, in words (from powers.py)
  let alwaysSaid = []            // what every agent can do whatever the switches say
  let quiet = {}                 // what a minion gets when nothing designed it
  const chosen = new Set()
  let busy = false
  let done = false
  let ticking = null             // the seconds counter while the engine is out

  function setColour(value, from) {
    const hue = String(value || '').trim().toLowerCase()
    if (!/^#[0-9a-f]{6}$/.test(hue)) return false
    entry.color = hue
    disc.style.setProperty('--kin', hue)
    for (const s of swatches.children) s.setAttribute('aria-pressed', String(s.dataset.color === hue))
    if (from !== pick) pick.value = hue
    if (from !== hex) hex.value = hue
    return true
  }

  function palette() {
    const free = entry._palette?.length ? entry._palette : FALLBACK
    swatches.replaceChildren(...[entry.color, ...free.filter((c) => c !== entry.color)].slice(0, 9).map((c) => {
      const s = el('button', 'newborn-swatch')
      s.type = 'button'
      s.dataset.color = c
      s.style.setProperty('--kin', c)
      s.setAttribute('aria-label', c)
      s.addEventListener('click', () => setColour(c))
      return s
    }))
  }

  function count() {
    skillsNote.textContent = t('newborn.skills.count', { chosen: chosen.size, total: shelfSkills.length })
  }

  // The chosen ones that are not on this machine yet: a ready agent's, waiting to be fetched.
  const toFetch = () => [...chosen].filter((id) => !id.startsWith('store:') && !shelfSkills.some((s) => s.id === id))
  // The index's sources by the names their shelves carry (skills.py labels), not their prefixes.
  const SOURCES = { official: 'Anthropic', hermes: 'Hermes Agent', composio: 'Composio', superpowers: 'Superpowers' }
  const fetchCard = (id) => {
    const source = id.slice(0, id.indexOf(':'))
    return { id, name: id.slice(id.indexOf(':') + 1), description: t('newborn.skills.fetch', { source: SOURCES[source] || source }) }
  }

  function paintSkills() {
    if (!shelfSkills.length && !toFetch().length) {
      skillsShelf.replaceChildren(el('p', 'skills-empty', t('newborn.skills.none')))
      skillsNote.textContent = ''
      return
    }
    const words = skillsFind.value.trim().toLowerCase()
    const fits = (s) => !words || `${s.name || ''} ${s.id} ${s.description || ''}`.toLowerCase().includes(words)
    // The picked ones first: on a shelf of thirty-six, what the design chose
    // has to be visible without hunting for it.
    const order = [...toFetch().map(fetchCard), ...shelfSkills].filter(fits)
      .sort((a, b) => Number(chosen.has(b.id)) - Number(chosen.has(a.id)))
    if (!order.length) {
      skillsShelf.replaceChildren(el('p', 'skills-empty', t('newborn.skills.noMatch')))
    } else {
      skillsShelf.replaceChildren(...order.map((skill) => {
        const card = el('button', 'newborn-skill')
        card.type = 'button'
        card.dir = 'auto'
        card.setAttribute('aria-pressed', String(chosen.has(skill.id)))
        card.append(el('b', 'newborn-skill-name', skill.name || skill.id))
        card.append(el('small', 'newborn-skill-desc', skill.description || t('newborn.skills.noDescription')))
        card.addEventListener('click', () => {
          if (chosen.has(skill.id)) chosen.delete(skill.id)
          else chosen.add(skill.id)
          card.setAttribute('aria-pressed', String(chosen.has(skill.id)))
          count()
        })
        return card
      }))
    }
    count()
  }

  function missing() {
    if (!nameIn.value.trim()) return t('newborn.missing.name')
    return ''
  }

  function paint() {
    glyph.textContent = face || UNHATCHED
    if (busy || done) return
    const why = missing()
    make.disabled = Boolean(why)
    later.disabled = Boolean(why)
    say.classList.remove('bad', 'good')
    say.textContent = why
  }

  function show(step) {
    ask.hidden = step !== 'ask'
    shape.hidden = step !== 'shape'
    if (step === 'shape') queueMicrotask(() => nameIn.focus())
    else queueMicrotask(() => want.focus())
  }

  /* Fill the second step from a design, or from nothing at all. */
  /* The switches that are on, in the words the settings screen uses for them.
     `undefined` means nothing was designed, so the server's quiet set is what it
     will actually get -- and that is what has to be read out, not a blank. */
  function grantedWords(said) {
    const on = said && typeof said === 'object' ? said : quiet
    return [...groupSaid.filter((g) => on?.[g.key]), ...alwaysSaid].map((g) => g.said)
  }

  function dress(from) {
    nameIn.value = from?.name || ''
    fieldIn.value = from?.field || ''
    // A face the design picked that is not on the shelf is still its face: it
    // goes on the front of the shelf so it can be seen and kept.
    face = from?.emoji || ''
    paintFaces(face)
    if (face) {
      const worn = faceShelf.querySelector('[aria-pressed="true"]')
      if (worn) queueMicrotask(() => worn.scrollIntoView({ block: 'nearest' }))
    }
    entry.id = from?.id || ''
    // Only when there is one: filling by hand must not wipe the default tone the
    // blank arrived with, and nobody types a character here on purpose.
    if (from?.style) entry.style = from.style
    /* What the design thinks it needs to do its job. Filling by
       hand leaves these undefined, and the server then gives it the quiet set --
       so `dress(null)` must clear them rather than keep the last design's. */
    entry.powers = from?.powers && typeof from.powers === 'object' ? from.powers : undefined
    entry.folders = Array.isArray(from?.folders) ? from.folders : undefined
    chosen.clear()
    for (const id of from?.skills || []) chosen.add(id)
    /* A ready agent's own skills come with it whatever the design picked. One already
       downloaded is chosen by its shelf id; one that is not stays chosen by its index id, shows as a
       card that says it will be fetched, and is brought from its pinned source at the birth. */
    for (const id of readySkills) {
      const onShelf = `store:${id.slice(id.indexOf(':') + 1)}`
      chosen.add(shelfSkills.some((s) => s.id === onShelf) ? onShelf : id)
    }
    said.replaceChildren()
    said.hidden = !(from?.style || from?.why)
    if (from?.why) said.append(el('p', 'skill-p', from.why))
    if (from?.style) {
      said.append(el('b', 'skill-h', t('newborn.said.style.title')))
      said.append(el('p', 'skill-note', from.style))
    }
    /* And what it will be able to do. Shown before the button rather than after
       the fact: the screen that used to ask them this is gone, so this line is the
       only place the user sees the grant while the user can still walk away from it. */
    const granted = grantedWords(entry.powers)
    if (granted.length || entry.folders?.length) {
      said.hidden = false
      said.append(el('b', 'skill-h', t(from?.ready ? 'newborn.said.powers.ready' : 'newborn.said.powers.title')))
      said.append(el('p', 'skill-note', granted.length ? granted.join(' · ') : t('newborn.said.powers.none')))
      if (entry.folders?.length) {
        said.append(el('p', 'skill-note', t('newborn.said.folders', { folders: entry.folders.join(' · ') })))
      }
    }
    skillsFind.value = ''
    paintSkills()
    paint()
  }

  /* The id, which is never asked for. The design picks one; filling by hand
     does not, and an Arabic name cannot become a Latin id without a guess this
     page has no business making. So: numbered, free, and changeable later.
     Held to the same shape newborn.py's ID_OK holds it to. */
  function idFor() {
    const taken = entry._taken || []
    const wanted = String(entry.id || '').trim().toLowerCase()
    // The draft being finished keeps its own id: it is taken by itself.
    if (/^[a-z][a-z0-9-]{0,31}$/.test(wanted) && (!taken.includes(wanted) || wanted === from?.id)) return wanted
    for (let n = 2; n < 99; n += 1) {
      if (!taken.includes(`minion-${n}`)) return `minion-${n}`
    }
    return 'minion-99'
  }

  function collect() {
    return {
      ...entry,
      id: idFor(),
      name: nameIn.value.trim(),
      field: fieldIn.value.trim(),
      // Left as the egg when the user leaves the shelf alone: the minion picks its
      // own, and this is what it wears until it does.
      emoji: face || UNHATCHED,
      // Kept with a draft so it opens again where it was left (newborn.create keeps them as words).
      want: want.value.trim(),
      skills: [...chosen],
      // Switch keys and project names, never tool names and never paths --
      // newborn.create turns them into both, and only from its own shelf.
      // Left out entirely when nothing designed them, which is how the server
      // tells "the user wanted nothing" apart from "nobody was asked".
      ...(entry.powers ? { powers: entry.powers } : {}),
      ...(entry.folders ? { folders: entry.folders } : {}),
      // A ready agent's tracks: names and lines only. The server seeds them into its conversations.
      ...(tracks.length ? { tracks } : {}),
      ...(board ? { board } : {}),
      ...(rail.length ? { rail } : {}),
    }
  }

  /* The ready agent's tracks, said under the box so the user knows what the user is getting: its conversations
     will already sit under these. Gone with the next starter that has none. */
  function paintTracks() {
    if (!tracksSay) return
    tracksSay.replaceChildren()
    tracksSay.hidden = !tracks.length
    if (!tracks.length) return
    tracksSay.append(el('b', null, t('newborn.tracks.with', { count: tracks.length })))
    for (const tr of tracks) {
      const chip = el('span', 'newborn-track', tr.name)
      chip.dir = 'auto'
      if (tr.note) chip.title = tr.note
      tracksSay.append(chip)
    }
  }

  /* Skills are given after the minion exists, because a skill is given TO a
     minion. `/api/skills` stores the whole set for one skill each time, so the
     new id is added to whoever holds it rather than replacing them. */
  async function giveSkills(id) {
    const missed = []
    for (const wanted of chosen) {
      let skill = wanted
      // Not on this machine yet: brought first, from the source and commit the index pinned
      // (skills.bring checks it), and given under the name the store keeps it by.
      if (!skill.startsWith('store:') && !shelfSkills.some((s) => s.id === skill)) {
        try {
          const got = await api('/api/skills', { method: 'POST', body: JSON.stringify({ bring: skill }) })
          skill = got?.id || ''
        } catch { skill = '' }
        if (!skill) { missed.push(wanted.slice(wanted.indexOf(':') + 1)); continue }
      }
      const now = assigned[skill] || []
      if (now.includes(id)) continue
      try {
        await api('/api/skills', { method: 'POST', body: JSON.stringify({ skill, minions: [...now, id] }) })
      } catch { missed.push(skill.slice(skill.indexOf(':') + 1)) /* not a reason to lose the minion */ }
    }
    return missed
  }

  async function send(act) {
    if (busy) return
    busy = true
    make.disabled = later.disabled = true
    say.classList.remove('bad', 'good')
    say.textContent = act === 'draft' ? t('newborn.status.saving') : t('newborn.status.making')
    try {
      const made = await api('/api/newborn', { method: 'POST', body: JSON.stringify({ act, entry: collect() }) })
      let missed = []
      if (act !== 'draft' && chosen.size) {
        say.textContent = toFetch().length ? t('newborn.status.fetching') : t('newborn.status.skills')
        missed = await giveSkills(made.id)
      }
      done = true
      busy = false
      say.classList.add('good')
      /* What it can do, said once and plainly.

         The screen that used to ask them this opened by itself for a few hours
         that morning -- rule 3 made visible: the thing exists and can do
         nothing, so show the screen that changes it. By the evening the user had
         changed the rule instead, because two minions had been born from this
         page holding nothing and the user had not known what to tick for either of
         them. So there is nothing left to ask, and a window that opens over
         the thing you just made would be asking.

         Not silent, though: it is their machine and something was just granted
         on it. One line, in the same words its settings screen uses, and the
         panel moves to the new minion underneath it. */
      const granted = grantedWords(entry.powers)
      say.textContent = act === 'draft'
        ? t('newborn.status.drafted', { name: made.name || t('newborn.status.fallbackName') })
        : t('newborn.status.ready', {
          name: made.name || t('newborn.status.fallbackName'),
          powers: granted.length ? granted.join(' · ') : t('newborn.status.noPowers'),
        }) + (missed.length ? ` ${t('newborn.status.skills-missed', { skills: missed.join(' · ') })}` : '')
      make.disabled = later.disabled = true
      onMade?.(made)
    } catch (why) {
      busy = false
      say.classList.add('bad')
      say.textContent = why?.serverMessage || (why?.status ? t('newborn.error.refused') : t('newborn.error.unreachable'))
      paint()
    }
  }

  async function conceive() {
    if (busy) return
    const words = want.value.trim()
    if (words.length < 4) { askSay.textContent = t('newborn.ask.empty'); return }
    busy = true
    design.disabled = byHand.disabled = true
    askSay.classList.remove('bad')
    // A counter rather than one frozen sentence: a call that takes most of a
    // minute with nothing moving on screen reads as a page that died.
    let seconds = 0
    askSay.textContent = t('newborn.ask.designing')
    ticking = setInterval(() => {
      seconds += 1
      askSay.textContent = t('newborn.ask.designing.seconds', { seconds })
    }, 1000)
    const stop = () => { clearInterval(ticking); ticking = null }
    try {
      const out = await api('/api/conceive', { method: 'POST', body: JSON.stringify({ want: words }) })
      stop()
      busy = false
      design.disabled = byHand.disabled = false
      askSay.textContent = ''
      dress(out)
      show('shape')
    } catch (why) {
      stop()
      busy = false
      design.disabled = byHand.disabled = false
      askSay.classList.add('bad')
      askSay.textContent = t('newborn.ask.failed', { reason: why?.serverMessage || t('newborn.ask.failed.reason') })
    }
  }

  /* A ready agent: the second step, filled from the agent itself, with no design call.
     Its brief goes with it as `want`, and the server writes that into its card. What it may do is
     the ready set (starters.js READY_POWERS), shown on the next screen before the button. */
  let readyPicked = false
  function makeReady(s) {
    if (busy) return
    takeStarter(s)
    readyPicked = true
    dress({ id: s.id, name: s.title, field: s.title, emoji: s.emoji, powers: { ...READY_POWERS }, skills: [], ready: true })
    if (s.color) setColour(s.color)
    paintTracks()
    show('shape')
  }

  design.addEventListener('click', conceive)
  byHand.addEventListener('click', () => { dress(null); paintTracks(); show('shape') })
  back.addEventListener('click', () => {
    done = false
    // Back from a ready agent is back to an empty page: its brief, tracks and board do not ride
    // along into a minion the user then describes themselves.
    if (readyPicked) {
      readyPicked = false
      taken = ''
      tracks = []; board = ''; rail = []; readySkills = []
      want.value = ''
      paintStarters()
    }
    paintTracks()
    show('ask')
  })
  make.addEventListener('click', () => send('create'))
  later.addEventListener('click', () => send('draft'))
  for (const input of [nameIn, fieldIn]) input.addEventListener('input', () => { done = false; paint() })
  skillsFind.addEventListener('input', paintSkills)
  pick.addEventListener('input', () => setColour(pick.value, pick))
  hex.addEventListener('input', () => setColour(hex.value, hex))
  want.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); conceive() }
  })

  setColour(entry.color)
  palette()
  paintFaces()
  paint()
  show('ask')
  if (from?.id) {
    const kept = from.resume || {}
    want.value = kept.want || ''
    tracks = Array.isArray(kept.tracks) ? kept.tracks : []
    // The draft keeps its panel in the registry (newborn.create); finishing it keeps it too.
    rail = Array.isArray(from.rail) ? [...from.rail] : []
    paintTracks()
    dress({ ...from, powers: kept.powers || undefined, folders: kept.folders || undefined,
      skills: kept.skills || [], emoji: from.emoji === UNHATCHED ? '' : from.emoji, why: '' })
    if (from.color) { entry.color = from.color; setColour(from.color) }
    show('shape')
  }

  /* A colour and a voice nobody is using, and the ids that are taken. If it
     cannot be had the page still works on the fallback palette: a colour is
     not a reason to refuse to make a minion. */
  api('/api/newborn-blank').then((data) => {
    // The switches, in the words its settings screen uses. Kept here rather than
    // written into this file so there is one list of them, in powers.py.
    if (Array.isArray(data?.groups)) groupSaid = data.groups
    if (Array.isArray(data?.always)) alwaysSaid = data.always
    if (data?.quiet && typeof data.quiet === 'object') quiet = data.quiet
    const fresh = data?.entry
    if (!fresh) return
    entry = { ...fresh, ...entry, _palette: fresh._palette, _taken: fresh._taken || [] }
    // A draft keeps its own colour; only a new minion takes the free one.
    if (!from?.color) setColour(fresh.color)
    palette()
  }).catch(() => {})

  api('/api/skills').then((data) => {
    shelfSkills = (data?.skills || []).filter((s) => s?.id)
    assigned = data?.assignments || {}
    paintSkills()
  }).catch(() => { skillsNote.textContent = t('newborn.skills.loadFailed') })

  return wrap
}
