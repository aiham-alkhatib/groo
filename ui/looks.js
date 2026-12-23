import { t } from './i18n.js'

/* How the whole panel looks.

   Not the scene's paint (ui/themes.js): a look is every element on the page,
   the notices, the windows, the settings, the full-screen notebook.

   A look is up to two files under ui/looks/:
     <id>.css the tokens of stage 0 overridden (--round, --glint, --frost...)
                and whatever elements it draws its own way, under
:root[data-look="<id>"]
     <id>.js its own mechanics, if it has any -- how the rails open, how a
                notice arrives.
                It exports mount({ root }) and returns the function that
                undoes everything mount did.

   'hanging' is the panel as it is: no sheet, no mechanics of its own. A look
   not built yet is listed locked, so the user can see it is coming and cannot pick
   an empty one. */

// Ink & Edge first and the default ():
// new work is drawn in it; Hanging panels stays a choice.
export const LOOKS = [
  { id: 'ink', label: t('looks.ink'), css: true },
  { id: 'hanging', label: t('looks.hanging') },
  { id: 'rail', label: t('looks.rail'), css: true, js: true, soon: true },
  { id: 'orbit', label: t('looks.orbit'), css: true, js: true, soon: true },
]
export const DEFAULT_LOOK = 'ink'

export function lookById(id) {
  const look = LOOKS.find((l) => l.id === id)
  return look && !look.soon ? look : LOOKS.find((l) => l.id === DEFAULT_LOOK)
}

/* One look on screen at a time. Switching takes the old one off completely
   first -- its sheet, its attribute, its mechanics -- so nothing of it is left
   under the new one. A switch that lands while an earlier one is still loading
   wins; the earlier one is dropped where it stands. */
export function makeLooks({ doc = document, base = '/looks/', load = (url) => import(url), onError } = {}) {
  const root = doc.documentElement
  let now = null          // { id, sheet, undo }
  let turn = 0

  function takeOff() {
    if (!now) return
    try { now.undo?.() } catch (why) { onError?.(why) }
    now.sheet?.remove()
    now = null
  }

  function sheetFor(id) {
    const link = doc.createElement('link')
    link.rel = 'stylesheet'
    link.href = `${base}${id}.css`
    link.dataset.lookSheet = id
    const ready = new Promise((resolve, reject) => {
      link.onload = resolve
      link.onerror = () => reject(new Error(`look sheet ${id} did not load`))
    })
    doc.head.append(link)
    return { link, ready }
  }

  /* The new look is fetched while the old one is still on screen -- its sheet
     only speaks under its own data-look, so it waits in the head doing nothing
     -- and the swap is one step: old off, attribute, new mechanics on. No
     frame shows the panel half one look and half the other, or bare. */
  async function apply(wanted) {
    const look = lookById(wanted)
    const mine = ++turn
    if (current() === look.id && now) return look.id
    const next = { id: look.id, sheet: null, undo: null }
    let mechanics = null
    try {
      if (look.css) {
        const { link, ready } = sheetFor(look.id)
        next.sheet = link
        await ready
      }
      if (look.js) mechanics = await load(`${base}${look.id}.js`)
    } catch (why) {
      next.sheet?.remove()
      onError?.(why)
      return current()          // the look the user had stays
    }
    if (mine !== turn) { next.sheet?.remove(); return current() }
    takeOff()
    now = next
    root.dataset.look = look.id
    try {
      if (mechanics?.mount) next.undo = mechanics.mount({ root }) || null
    } catch (why) {
      onError?.(why)
      takeOff()
      now = { id: DEFAULT_LOOK, sheet: null, undo: null }
      root.dataset.look = DEFAULT_LOOK
      return DEFAULT_LOOK
    }
    return look.id
  }

  function current() { return now?.id || DEFAULT_LOOK }

  return { apply, get current() { return current() } }
}
