/* How a window opens and shuts: the notebook's way, for every window.

   the notices list snapped shut while the notebook eased out, and the user asked for
   "the same animation, opening and closing, as the standard for windows". So the notebook's motion
   (ui/notebook.js reveal/conceal, and its numbers in style.css) is written once here and every
   window uses it: the notices list, the settings, the day sheet, the new-minion window, the skill
   sheet and its questions, and the centre page. The dropdowns (ui/menu.js) are not windows.

   Two shapes of window:
.win the element itself fades and moves (the notices list, the centre page);
.win-veil a backdrop that fades, with a.win-box inside it that moves (the dialogs).

   `hidden` cannot be transitioned -- the element is not laid out -- so it goes off before the class
   goes on, and on the way out it waits for the class to finish. A forced reflow rather than a frame,
   for the reason in notebook.js: requestAnimationFrame does not run in a tab that is not painting.
   Whether a window is open is read off the class, so one on its way out already counts as shut and
   opening it again brings it straight back. */

export const LEAVING_MS = 260      // the notebook's; the fade is 220ms and nothing is waited on past it

const leaving = new WeakMap()

export function showWindow(el) {
  clearTimeout(leaving.get(el))
  el.hidden = false
  void el.offsetWidth
  el.classList.toggle('win-in', true)
}

export function hideWindow(el, after) {
  clearTimeout(leaving.get(el))
  el.classList.toggle('win-in', false)
  leaving.set(el, setTimeout(() => { el.hidden = true; after?.() }, LEAVING_MS))
}

export const isShown = (el) => el.classList.contains('win-in')
