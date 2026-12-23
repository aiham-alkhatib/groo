/* Editing a minion: who it is, how it talks, and what it may do.

   A new minion is born with no permissions, and its tools and folders were only
   read by the drivers, so granting any meant editing a file by hand. There was
   also no way to change anything decided at birth, such as the colour. This
   screen does both.

   It is "edit minion", not "permissions". The name, the face and the colour come
   first and uncollapsed, because they are what a person opens this for; the
   permissions are folded away behind a line you press, because they are what a
   person opens this for once.

     * The permissions are hidden until that line is pressed.
     * The colour tool is the creation page's whole one -- ten swatches, a picker
       and a hex box.
     * The faces are one row and an arrow. The shelf is two hundred and forty
       glyphs, and drawing all of them made the window slow to open. One row is
       drawn; the rest are not built until the user asks for them.

   WHAT IS NOT HERE

     Folder ticks. A minion's folders follow from its design, so this screen does
     not send folders at all and the server reads their absence as "leave them".

     A "run commands" switch. Running programs on the machine is not a checkbox a
     customer is asked to understand; it comes with the paid plan (powers.PAID).
     A minion that already holds it keeps it: the screen simply does not manage
     it, the way it has never managed `Task`.

   Everything this screen does not name survives a save untouched. That is
   powers.py's job and the reason the coding minion does not silently lose anything. */

import { showWindow, hideWindow, isShown } from './windows.js'
import { makeMenu } from './menu.js'
import { shelf as faces } from './shapes.js'
import { t } from './i18n.js'

const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}

/* One row of the shelf as shapes.js writes it. The window opens on this many
   and builds the rest only if the user presses for them. */
const ROW = 16

/* Opened over whatever is on screen, for one minion. `into` is where the veil
   is appended, so the window belongs to the page that opened it and goes when
   that page goes. */
export function openPowers(api, minionId, { into = document.body, onSaved, title, family } = {}) {
  const veil = el('div', 'skill-veil powers-veil win-veil')
  const box = el('section', 'skill-sheet powers win-box')
  box.setAttribute('role', 'dialog')
  box.setAttribute('aria-modal', 'true')

  const head = el('div', 'skill-sheet-head')
  const name = el('b', 'skill-sheet-name', title || t('powers.title.default'))
  const shut = el('button', 'center-page-close')
  shut.type = 'button'
  shut.setAttribute('aria-label', t('powers.close'))
  shut.textContent = '×'

  /* Which minion this is: the user was editing one and thought it was another. The
     window used to be named after whoever was on screen when it opened, and that name was the
     only thing saying whose settings these were -- easy to read past, and impossible to change
     without closing the window and picking another face outside it. So the name at the top is
     the panel's own dropdown, and moving it moves the whole window to that minion. */
  const kin = (typeof family === 'function' ? family() : family) || []
  const label = (m) => `${m.emoji || '🐣'} ${m.name || m.id}`
  let who = minionId
  let menu = null
  if (kin.length > 1) {
    name.textContent = t('powers.title.short')
    menu = makeMenu({
      label: t('powers.who.label'),
      items: kin.map((m) => ({ value: m.id, label: label(m) })),
      value: who,
      onPick: (id) => moveTo(id),
    })
    menu.el.classList.add('powers-who')
  }
  const whoBox = el('div', 'powers-head')
  whoBox.append(name)
  if (menu) whoBox.append(menu.el)
  head.append(whoBox, shut)

  const body = el('div', 'skill-sheet-body')
  body.append(el('p', 'skill-p', t('powers.loading')))

  const foot = el('div', 'skill-sheet-foot powers-foot')
  const say = el('p', 'newborn-say')
  say.setAttribute('role', 'status')
  const save = el('button', 'skill-get', t('powers.save'))
  save.type = 'button'
  save.disabled = true
  foot.append(say, save)

  box.append(head, body, foot)
  veil.append(box)

  const close = () => { hideWindow(veil, () => veil.remove()); document.removeEventListener('keydown', onKey, true) }
  const onKey = (event) => { if (event.key === 'Escape' && isShown(veil)) { event.stopPropagation(); close() } }
  shut.addEventListener('click', close)
  veil.addEventListener('mousedown', (event) => { if (event.target === veil) close() })
  document.addEventListener('keydown', onKey, true)

  const switches = new Map()
  let styleIn = null
  let nameIn = null
  let worn = ''          // the glyph on the shelf, or the one it already wore
  let tint = ''          // the colour, as #rrggbb
  let faceShelf = null
  let swatches = null
  let pick = null
  let hex = null
  let shown = null
  let whole = false      // is the whole shelf of faces drawn?

  function section(said, note) {
    const wrap = el('div', 'powers-section')
    wrap.append(el('b', 'skill-h', said))
    if (note) wrap.append(el('p', 'skill-note', note))
    return wrap
  }

  function paintWorn() {
    if (!shown) return
    shown.textContent = worn || '🐣'
    shown.style.background = tint || 'transparent'
  }

  /* ---- the face shelf, one row at a time ----

     Two hundred and forty buttons is two hundred and forty elements with a
     listener each, which made the list slow. So the closed shelf holds a row, and
     the row always carries the
     face it is already wearing even when that face lives near the bottom --
     a shelf that does not show the current answer reads as having lost it. */
  function faceCell(glyph) {
    const chip = el('button', 'newborn-face-cell', glyph)
    chip.type = 'button'
    chip.dataset.face = glyph
    chip.setAttribute('aria-label', glyph)
    chip.setAttribute('aria-pressed', String(glyph === worn))
    chip.addEventListener('click', () => {
      worn = glyph
      for (const other of faceShelf.children) {
        other.setAttribute('aria-pressed', String(other.dataset.face === glyph))
      }
      paintWorn()
      touched()
    })
    return chip
  }

  function paintFaces() {
    const all = faces()
    let list
    if (whole) {
      list = worn && !all.includes(worn) ? [worn, ...all] : all
    } else {
      const row = all.slice(0, ROW)
      list = worn && !row.includes(worn) ? [worn, ...row.slice(0, ROW - 1)] : row
    }
    faceShelf.replaceChildren(...list.map(faceCell))
    faceShelf.classList.toggle('powers-faces-all', whole)
  }

  function setColour(value, from) {
    const hue = String(value || '').trim().toLowerCase()
    if (!/^#[0-9a-f]{6}$/.test(hue)) return false
    tint = hue
    for (const dot of swatches.children) {
      dot.setAttribute('aria-pressed', String(dot.dataset.color === hue))
    }
    if (from !== pick) pick.value = hue
    if (from !== hex) hex.value = hue
    paintWorn()
    return true
  }

  function draw(data) {
    body.replaceChildren()
    if (!menu) name.textContent = title || (data.name ? t('powers.title.named', { name: data.name }) : t('powers.title.default'))

    /* ---- who it is: the name, the face, the colour ---- */
    worn = data.emoji || ''
    tint = data.color || ''
    const self = section(t('powers.self.title'), t('powers.self.note'))

    const line = el('div', 'powers-face')
    nameIn = el('input', 'newborn-input')
    nameIn.type = 'text'
    nameIn.dir = 'auto'
    nameIn.value = data.name || ''
    nameIn.setAttribute('aria-label', t('powers.name.label'))
    nameIn.addEventListener('input', touched)
    shown = el('span', 'powers-worn', worn || '🐣')
    line.append(shown, nameIn)
    self.append(line)

    /* The shelf and the line that opens it are one box. A pill floating under
       the frame read as a stray control; a footer
       strip along the bottom of the frame reads as part of the shelf it opens, and
       it stays put while the opened shelf scrolls behind it. */
    const shelf = el('div', 'powers-shelf')
    faceShelf = el('div', 'newborn-faces')
    const more = el('button', 'powers-more')
    more.type = 'button'
    const moreSaid = el('span', 'powers-more-said')
    more.append(moreSaid, el('span', 'powers-caret', '⌄'))
    const sayMore = () => {
      moreSaid.textContent = whole ? t('powers.faces.fewer') : t('powers.faces.all')
      more.setAttribute('aria-expanded', String(whole))
    }
    more.addEventListener('click', () => { whole = !whole; paintFaces(); sayMore() })
    sayMore()
    paintFaces()
    shelf.append(faceShelf, more)
    self.append(shelf)

    /* The creation page's colour tool, whole: the ten it is dressed from, a
       picker and a hex box -- ten dots would be the small version of a choice the
       user has already been given a big one for. */
    self.append(el('span', 'newborn-key', t('powers.colour.title')))
    swatches = el('div', 'newborn-swatches')
    for (const colour of data.colors || []) {
      const dot = el('button', 'newborn-swatch')
      dot.type = 'button'
      dot.dataset.color = String(colour).toLowerCase()
      dot.style.setProperty('--kin', colour)
      dot.setAttribute('aria-label', t('powers.colour.swatch', { colour }))
      dot.addEventListener('click', () => { setColour(colour); touched() })
      swatches.append(dot)
    }
    pick = el('input', 'newborn-pick')
    pick.type = 'color'
    pick.setAttribute('aria-label', t('powers.colour.pick'))
    pick.addEventListener('input', () => { if (setColour(pick.value, pick)) touched() })
    hex = el('input', 'newborn-hex')
    hex.type = 'text'
    hex.dir = 'ltr'
    hex.spellcheck = false
    hex.maxLength = 7
    hex.setAttribute('aria-label', t('powers.colour.hex'))
    hex.addEventListener('input', () => { if (setColour(hex.value, hex)) touched() })
    const colourRow = el('div', 'newborn-colour-row')
    colourRow.append(pick, hex)
    self.append(swatches, colourRow)
    // A minion with no colour yet keeps its egg rather than being handed one here.
    if (!setColour(tint)) paintWorn()
    body.append(self)

    /* ---- character ---- */
    const who = section(t('powers.style.title'), t('powers.style.note'))
    styleIn = el('textarea', 'newborn-input')
    styleIn.rows = 3
    styleIn.dir = 'auto'
    styleIn.value = data.style || ''
    styleIn.addEventListener('input', touched)
    who.append(styleIn)
    body.append(who)

    /* ---- what it may do: folded ----

       Hidden until pressed. It is the part of this
       window a person reads once and then never again, and it was sitting
       between them and the two things the user comes back for. */
    switches.clear()
    const can = el('div', 'powers-fold')
    const pull = el('button', 'powers-pull')
    pull.type = 'button'
    pull.setAttribute('aria-expanded', 'false')
    pull.append(el('b', null, t('powers.can.title')), el('span', 'powers-caret', '⌄'))
    const inside = el('div', 'powers-fold-body')
    inside.hidden = true
    inside.append(el('p', 'skill-note', t('powers.can.note')))
    for (const group of data.groups || []) {
      const row = el('label', 'powers-row')
      const tick = el('input', 'powers-switch')
      tick.type = 'checkbox'
      tick.checked = Boolean(data.tools?.[group.key])
      const words = el('span', 'powers-words')
      words.append(el('b', null, group.said), el('small', null, group.note))
      row.append(tick, words)
      switches.set(group.key, tick)
      tick.addEventListener('change', touched)
      inside.append(row)
    }
    /* What every agent can do because the engine hands it over (commands ran
       while this screen said they could not). Ticked and locked, like its own folder:
       true, and not something a switch here could take away. */
    for (const group of data.always || []) {
      const row = el('label', 'powers-row')
      const tick = el('input', 'powers-switch')
      tick.type = 'checkbox'
      tick.checked = true
      tick.disabled = true
      const words = el('span', 'powers-words')
      words.append(el('b', null, group.said), el('small', null, group.note))
      row.append(tick, words)
      inside.append(row)
    }
    pull.addEventListener('click', () => {
      inside.hidden = !inside.hidden
      pull.setAttribute('aria-expanded', String(!inside.hidden))
    })
    can.append(pull, inside)
    body.append(can)

    save.disabled = true
    say.textContent = ''
  }

  function touched() {
    save.disabled = false
    say.classList.remove('good', 'bad')
    say.textContent = ''
  }

  async function commit() {
    save.disabled = true
    say.classList.remove('good', 'bad')
    say.textContent = t('powers.saving')
    const tools = {}
    for (const [key, input] of switches) tools[key] = input.checked
    try {
      const out = await api(`/api/powers?minion=${encodeURIComponent(who)}`, {
        method: 'POST',
        // No `folders`: the system works them out, and a body without them is
        // read by the server as "leave them alone" rather than as "none".
        body: JSON.stringify({
          tools,
          style: styleIn?.value ?? '',
          // Sent whole; powers.wanted_face keeps what is usable and leaves the rest
          // as it was, so an empty name here means "leave the name" rather than
          // "the minion has no name".
          face: { name: nameIn?.value ?? '', emoji: worn, color: tint },
        }),
      })
      // The name and the face are on screen the moment they are saved -- the row
      // redraws from the server's `family` event -- while a tool only reaches a
      // session that has not started yet. Two different waits, so two different
      // sentences rather than one that is half wrong either way.
      // The caller's title named the minion when the window opened; after a rename it
      // names the old one, so the saved name wins over it here.
      if (menu) menu.relabel(who, label(out))
      else name.textContent = out.name ? t('powers.title.named', { name: out.name }) : t('powers.title.default')
      say.classList.add('good')
      say.textContent = t('powers.saved')
      onSaved?.(out)
    } catch (why) {
      say.classList.add('bad')
      say.textContent = why?.serverMessage || t('powers.save.failed')
      save.disabled = false
    }
  }

  save.addEventListener('click', commit)

  /* Reading one minion into the window. `lost` is the name of the one whose unsaved edits were
     dropped getting here: switching away from a half-written change without a word is how a
     person ends up sure they saved something they did not. */
  function load(lost) {
    const asked = who
    body.replaceChildren(el('p', 'skill-p', t('powers.loading')))
    save.disabled = true
    whole = false
    say.classList.remove('good', 'bad')
    say.textContent = ''
    api(`/api/powers?minion=${encodeURIComponent(asked)}`)
      .then((data) => {
        if (asked !== who) return      // the user moved again while this was in the air
        draw(data)
        if (lost) {
          say.classList.add('bad')
          say.textContent = t('powers.lost', { name: lost })
        }
      })
      .catch((why) => {
        if (asked !== who) return
        body.replaceChildren(el('p', 'skills-empty', why?.serverMessage || t('powers.load.failed')))
      })
  }

  function moveTo(id) {
    if (!id || id === who) return
    const lost = save.disabled ? '' : (nameIn?.value || '').trim() || t('powers.lost.previous')
    who = id
    load(lost)
  }

  load('')

  into.append(veil)
  showWindow(veil)
  return { el: veil, close }
}
