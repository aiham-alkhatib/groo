/* One tooltip for the whole page, drawn by us (every hover explanation in a look
   that fits the program, and simple).

   Every control already says what it is in `title`. The browser's own bubble for that is the
   system's: its font, its yellow or grey, its delay -- nothing of the panel. So the words are
   taken off `title` the moment the pointer arrives (into `data-say`, which stops the system's
   bubble) and shown in one small chip of our own: the panel's surface and hairline, its type,
   above the control or under it when there is no room, never off the screen.

   Nothing has to be changed where a control is built: `el.title = …` keeps working, and a title
   set again later is taken again on the next hover. A control with no other name keeps one --
   the words go to `aria-label` when it has neither a label nor text of its own. */

const AFTER = 380           // ms the pointer rests before the chip shows; none once one is showing
const GAP = 8
const EDGE = 6

let chip = null
let owner = null
let timer = 0
let warm = 0                // when the last chip went away: moving along a row of buttons does not wait again

function words(el) {
  if (el.hasAttribute('title')) {
    const said = el.getAttribute('title') || ''
    el.removeAttribute('title')
    if (said) {
      el.dataset.say = said
      if (!el.hasAttribute('aria-label') && !el.textContent.trim()) el.setAttribute('aria-label', said)
    } else delete el.dataset.say
  }
  return el.dataset.say || ''
}

function place(el) {
  const at = el.getBoundingClientRect()
  const w = chip.offsetWidth
  const h = chip.offsetHeight
  const above = at.top - h - GAP
  const top = above >= EDGE ? above : Math.min(at.bottom + GAP, innerHeight - h - EDGE)
  const left = Math.min(Math.max(at.left + at.width / 2 - w / 2, EDGE), innerWidth - w - EDGE)
  chip.style.top = `${Math.round(top)}px`
  chip.style.left = `${Math.round(left)}px`
  chip.dataset.side = above >= EDGE ? 'above' : 'below'
}

function show(el) {
  const said = words(el)
  if (!said || !el.isConnected) return
  if (!chip) {
    chip = document.createElement('div')
    chip.className = 'say-chip'
    chip.setAttribute('role', 'tooltip')
    document.body.append(chip)
  }
  chip.textContent = said
  chip.classList.remove('on')
  place(el)
  void chip.offsetWidth
  chip.classList.add('on')
}

function hide() {
  clearTimeout(timer)
  if (chip?.classList.contains('on')) warm = performance.now()
  chip?.classList.remove('on')
  owner = null
}

function arrive(el, wait) {
  if (el === owner) return
  hide()
  owner = el
  if (!words(el)) return
  const soon = performance.now() - warm < 600
  timer = setTimeout(() => { if (owner === el) show(el) }, wait && !soon ? AFTER : 0)
}

const carrier = (node) => (node instanceof Element ? node.closest('[title], [data-say]') : null)

document.addEventListener('pointerover', (event) => {
  if (event.pointerType === 'touch') return
  const el = carrier(event.target)
  if (el) arrive(el, true)
  else if (owner) hide()
})
document.addEventListener('pointerout', (event) => {
  if (owner && !owner.contains(event.relatedTarget)) hide()
})
document.addEventListener('focusin', (event) => {
  const el = carrier(event.target)
  if (el && event.target.matches(':focus-visible')) arrive(el, false)
})
document.addEventListener('focusout', hide)
// A press, a key or a scroll is the person getting on with it: the chip is in the way from then.
document.addEventListener('pointerdown', hide, true)
document.addEventListener('keydown', hide, true)
// Only a scroll that moves the control itself: a reply being written scrolls the conversation all
// the time, and that must not take the chip off a button somewhere else.
document.addEventListener('scroll', (event) => {
  if (owner && event.target instanceof Node && event.target.contains(owner)) hide()
}, true)
window.addEventListener('blur', hide)
