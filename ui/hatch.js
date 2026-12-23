/* Making a minion, with a person in the middle of it.

   A person asks one of their minions for a new one. That minion thinks about what it would be --
   what it does, how it should sound, what it would need -- and writes that
   down. This is where that lands: a window showing what it came up with,
   and then a second one where the user changes anything the user likes and presses the
   button.

   The button is the whole point. Nothing in the program makes a minion except
   a person pressing that, which is why the first screen is a proposal and not
   a progress bar.

   Two steps rather than one form. The first says what was had in mind and
   why, which is the part worth reading. The second is where the user works: the
   face on one side with its colour, the words on the other, and the change the user
   makes shows on the face while the user makes it. */

import { showWindow, hideWindow, isShown } from './windows.js'
import { shelf } from '/shapes.js'
import { t } from './i18n.js'

const PALETTE_FALLBACK = ['#5cd6c0', '#f07a9c', '#8fd15c', '#d1a05c', '#7c9cff',
                          '#e05c5c', '#c05cf0', '#5cb8f0']

export function makeHatch({ onCreate, onDraft, onDismiss } = {}) {
  const veil = document.createElement('div')
  veil.className = 'sheet-veil hatch-veil win-veil'
  veil.hidden = true

  const box = document.createElement('div')
  box.className = 'sheet hatch win-box'
  box.setAttribute('role', 'dialog')
  box.setAttribute('aria-modal', 'true')
  veil.append(box)

  let entry = null
  let step = 1

  const close = () => { hideWindow(veil) }
  addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && isShown(veil)) { event.stopPropagation(); close() }
  })
  veil.addEventListener('mousedown', (event) => { if (event.target === veil) close() })

  function head(text, sub) {
    const wrap = document.createElement('div')
    wrap.className = 'sheet-head hatch-head'
    const left = document.createElement('div')
    const title = document.createElement('b')
    title.className = 'sheet-when'
    title.textContent = text
    left.append(title)
    if (sub) {
      const said = document.createElement('p')
      said.className = 'sheet-hint'
      said.textContent = sub
      left.append(said)
    }
    const shut = document.createElement('button')
    shut.type = 'button'
    shut.className = 'sheet-shut'
    shut.setAttribute('aria-label', t('hatch.close'))
    shut.textContent = '×'
    shut.addEventListener('click', close)
    wrap.append(left, shut)
    return wrap
  }

  /* The face, as it will look in the row: the emoji on the minion's colour.
     Shown next to what the user is typing so a colour is chosen by looking at it
     rather than by reading a hex code. */
  function face() {
    const disc = document.createElement('div')
    disc.className = 'hatch-face'
    disc.style.setProperty('--kin', entry.color)
    paint(disc)
    return disc
  }

  /* The face as the row will actually draw it: grains, not a sticker. A raw emoji
     would not match the others, and a preview's whole job is to show the user what
     they are about to get. */
  function paint(disc) {
    if (!disc) return
    // A glass bead in its colour, the way the family row draws it now: no logo to pick.
    disc.replaceChildren()
  }

  /* Every colour, at every level, plus the two ways of naming one.

     Eight suggestions are not enough, so this is the thing a drawing
     program gives you: a full sheet you point at, a picker for anything not
     on it, and a box to type `#418713` into when you already know the answer.
     All three write the same value, so whichever the user reaches for the face
     follows.

     Built from HSL rather than listed: a hand-written list of two hundred
     colours is two hundred chances to mistype one, and the grid it makes is
     never quite even. */
  function setColour(value, from) {
    const hex = String(value || '').trim().toLowerCase()
    if (!/^#[0-9a-f]{6}$/.test(hex)) return false
    entry.color = hex
    box.querySelector('.hatch-face')?.style.setProperty('--kin', hex)
    for (const swatch of box.querySelectorAll('.hatch-swatch')) {
      swatch.setAttribute('aria-pressed', String(swatch.dataset.color === hex))
    }
    const picker = box.querySelector('.hatch-pick')
    const typed = box.querySelector('.hatch-hex')
    if (picker && from !== picker) picker.value = hex
    if (typed && from !== typed) typed.value = hex
    return true
  }

  function palette() {
    const wrap = document.createElement('div')
    wrap.className = 'hatch-colour'
    const title = document.createElement('span')
    title.className = 'hatch-key'
    title.textContent = t('hatch.colour')
    wrap.append(title)

    // Ten, not ninety. The sheet of every hue at every level was more choice
    // than the question deserves -- the user is naming one minion, not grading a
    // photograph. These are ten nobody in the family is using, and the two
    // controls under them are the way to anything else.
    const grid = document.createElement('div')
    grid.className = 'hatch-sheet'
    const free = (entry._palette?.length ? entry._palette : PALETTE_FALLBACK)
    for (const colour of [entry.color, ...free.filter((c) => c !== entry.color)].slice(0, 10)) {
      const swatch = document.createElement('button')
      swatch.type = 'button'
      swatch.className = 'hatch-swatch'
      swatch.dataset.color = colour
      swatch.style.background = colour
      swatch.title = colour
      swatch.setAttribute('aria-label', colour)
      swatch.setAttribute('aria-pressed', String(colour === entry.color))
      swatch.addEventListener('click', () => setColour(colour))
      grid.append(swatch)
    }
    wrap.append(grid)

    const row = document.createElement('div')
    row.className = 'hatch-colour-row'
    const picker = document.createElement('input')
    picker.type = 'color'
    picker.className = 'hatch-pick'
    picker.value = /^#[0-9a-f]{6}$/i.test(entry.color || '') ? entry.color : '#888888'
    picker.title = t('hatch.colour.any')
    picker.addEventListener('input', () => setColour(picker.value, picker))
    const typed = document.createElement('input')
    typed.type = 'text'
    typed.className = 'sheet-field hatch-hex'
    typed.value = entry.color || ''
    typed.spellcheck = false
    typed.setAttribute('aria-label', t('hatch.colour.code'))
    typed.placeholder = '#418713'
    // On input rather than on change: the user is typing six characters and the
    // face should arrive with the sixth, not when the user leaves the box.
    typed.addEventListener('input', () => setColour(typed.value, typed))
    row.append(picker, typed)
    wrap.append(row)
    return wrap
  }

  function line(label, value) {
    if (!value) return null
    const row = document.createElement('div')
    row.className = 'hatch-line'
    const key = document.createElement('span')
    key.className = 'hatch-key'
    key.textContent = label
    const said = document.createElement('span')
    said.className = 'hatch-said'
    said.textContent = Array.isArray(value) ? value.join(' · ') : value
    row.append(key, said)
    return row
  }

  function field(label, key, { area = false, hint = '' } = {}) {
    const wrap = document.createElement('label')
    wrap.className = 'hatch-field'
    const name = document.createElement('span')
    name.className = 'hatch-key'
    name.textContent = label
    const input = document.createElement(area ? 'textarea' : 'input')
    if (area) input.rows = 2
    input.className = 'sheet-field'
    input.value = entry[key] || ''
    input.addEventListener('input', () => { entry[key] = input.value })
    wrap.append(name, input)
    if (hint) {
      const said = document.createElement('span')
      said.className = 'sheet-hint'
      said.textContent = hint
      wrap.append(said)
    }
    return wrap
  }

  function drawProposal() {
    box.replaceChildren()
    // Two different situations wearing one dialog. A minion proposing something
    // is a question; a minion already sitting in the vault and missing from
    // the row is a gap -- and calling the second one a proposal would be the
    // panel telling the user it thought of something they had already made.
    box.append(entry.found
      ? head(t('hatch.found.title'), t('hatch.found.sub'))
      : head(t('hatch.proposal.title'), t('hatch.proposal.sub')))

    const top = document.createElement('div')
    top.className = 'hatch-top'
    const said = document.createElement('div')
    said.className = 'hatch-lines'
    const name = document.createElement('b')
    name.className = 'hatch-name'
    name.textContent = entry.name
    said.append(name)
    // Nothing about the filesystem, here or anywhere else a person can see.
    // This goes to other people, so no screen shows a path, a file name or
    // anything else about how the machine is laid out. The minion still needs its
    // folder -- it is simply not something to read off a dialog, for the user or
    // an attacker.
    for (const [label, value] of [
      [t('hatch.line.field'), entry.field], [t('hatch.line.why'), entry.why],
      [t('hatch.line.style'), entry.style], [t('hatch.line.skills'), entry.skills],
      [t('hatch.line.build'), entry.build],
    ]) {
      const row = line(label, value)
      if (row) said.append(row)
    }
    top.append(face(), said)
    box.append(top)

    // Three answers, because there are three. One "edit and continue" button would be two of
    // them at once, leaving it unclear whether pressing it agreed to the settings. Approving and
    // editing are different decisions, so they are different buttons.
    box.append(buttons([
      [t('hatch.approve'), 'sheet-save', async (button) => { button.disabled = true; await onCreate?.(entry, box) }],
      [t('hatch.edit'), '', () => { step = 2; drawEdit() }],
      [t('hatch.later'), '', async (button) => { button.disabled = true; await onDraft?.(entry, box) }],
    ], t('hatch.later.hint')))
  }

  /* A row of buttons and the line that explains the one that needs it. */
  function buttons(specs, hint) {
    const wrap = document.createElement('div')
    if (hint) {
      const said = document.createElement('p')
      said.className = 'sheet-hint'
      said.textContent = hint
      wrap.append(said)
    }
    const act = document.createElement('div')
    act.className = 'sheet-act hatch-act'
    for (const [label, extra, onPress] of specs) {
      const button = document.createElement('button')
      button.type = 'button'
      button.className = `sheet-btn ${extra}`.trim()
      button.textContent = label
      button.addEventListener('click', () => onPress(button))
      act.append(button)
    }
    wrap.append(act)
    return wrap
  }

  function drawEdit() {
    box.replaceChildren()
    box.append(head(t('hatch.editing.title'), t('hatch.editing.sub')))

    const top = document.createElement('div')
    top.className = 'hatch-top'
    const left = document.createElement('div')
    left.className = 'hatch-left'
    left.append(face())
    const right = document.createElement('div')
    right.className = 'hatch-form'
    right.append(
      field(t('hatch.field.name'), 'name'),
      field(t('hatch.line.field'), 'field'),
      field(t('hatch.field.style'), 'style', { area: true }),
      field(t('hatch.field.note'), 'note', { area: true, hint: t('hatch.field.note.hint') }),
    )
    top.append(left, right)
    box.append(top, palette())

    const warn = document.createElement('p')
    warn.className = 'sheet-hint'
    warn.textContent = t('hatch.no-powers')
    box.append(warn)

    box.append(buttons([
      [t('hatch.save.create'), 'sheet-save',
       async (button) => { button.disabled = true; await onCreate?.(entry, box) }],
      [t('hatch.save.draft'), '',
       async (button) => { button.disabled = true; await onDraft?.(entry, box) }],
      [t('hatch.back'), '', () => { step = 1; drawProposal() }],
    ]))
  }

  return {
    el: veil,
    get open() { return isShown(veil) },

    show(proposal) {
      if (!proposal) return
      entry = { ...proposal }
      step = 1
      drawProposal()
      showWindow(veil)
      box.querySelector('.sheet-btn')?.focus()
    },

    failed(why) {
      const said = box.querySelector('.hatch-bad') || document.createElement('p')
      said.className = 'sheet-hint sheet-bad hatch-bad'
      said.textContent = why
      box.append(said)
      for (const button of box.querySelectorAll('.hatch-act button')) button.disabled = false
    },

    done(name, draft) {
      box.replaceChildren()
      box.append(draft
        ? head(t('hatch.done.draft', { name }), t('hatch.done.draft.sub'))
        : head(t('hatch.done.born', { name }), t('hatch.done.born.sub')))
      const act = document.createElement('div')
      act.className = 'sheet-act hatch-act'
      const on = document.createElement('button')
      on.type = 'button'
      on.className = 'sheet-btn sheet-save'
      on.textContent = t('hatch.ok')
      on.addEventListener('click', close)
      act.append(on)
      box.append(act)
      on.focus()
    },

    close,
  }
}
