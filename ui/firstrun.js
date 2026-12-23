/* The first run: a copy with no family yet.

   The page used to stop here with "no agents registered" and nothing to press: every way of making
   an agent lives in the layout, and the layout is built around an agent that exists. So a fresh
   copy was a dead end.

   Two steps, in the order they depend on each other. First the home -- one folder of the person's
   own, where each agent gets a folder (homefolder.py). Then the same creation page the menu opens
   later (newborn.js), so the first agent is made exactly the way every other one is. When it is
   made the page loads again, and this time there is a family to draw.

   A home already chosen (a second run that made no agent) skips straight to the second step. */

import { t } from './i18n.js'
import { newbornPage } from './newborn.js'

const el = (tag, cls, text) => {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text != null) node.textContent = text
  return node
}

/* A finished agent is a family; a draft is not: the user saved one as a draft here, went back
   to change the folder, pressed on, and the page took the draft for a family and dropped them into a
   panel built around an agent that was never made. */
export const finished = (minions) => (minions || []).some((m) => m && !m.draft)

/* But a draft in a chosen home is not a fresh copy either: Dana was saved as a draft, and every opening after that was this sheet again -- the creation page -- as if nothing
   had been kept. The panel opens with the draft in the row and a line over it saying so; this sheet
   is for a copy with no home, or a home with nobody in it at all, finished or not. Inside the sheet
   it stays as it was: a draft saved here keeps them here (finished, above). */
export const needsFirstRun = ({ home, minions }) =>
  !finished(minions) && (!home?.set || !(minions || []).some((m) => m && m.draft))

export async function firstRun({ api, post, drafts = [] }) {
  const wrap = el('section', 'firstrun')
  wrap.setAttribute('aria-label', t('firstrun.welcome'))
  const sheet = el('div', 'firstrun-sheet')
  wrap.append(sheet)
  // The creation page is styled under the layout's class; nothing else of the layout is on screen.
  document.body.classList.add('layout', 'firstrun-open')
  // What is under the sheet is a stage with nobody on it: out of reach of the keyboard and of readers.
  for (const under of document.body.children) under.inert = true
  document.body.append(wrap)

  const making = () => {
    const head = el('header', 'firstrun-head')
    // A way back to the folder: a home changed by mistake (settings) to one with nobody in it
    // lands here, and without this the only way out was to make an agent in the wrong place.
    const back = el('button', 'firstrun-back', t('firstrun.back'))
    back.type = 'button'
    back.addEventListener('click', async () => {
      try { state = await api('/api/home') } catch { /* the folder as last known */ }
      asking()
    })
    head.append(el('span', 'firstrun-step', '2 / 2'), el('h1', 'firstrun-title', t('firstrun.make.title')), back)
    const body = el('div', 'firstrun-body')
    // Loaded again rather than drawn in place: everything past this point is built from a family.
    const onMade = (made) => {
      if (!made?.draft) return setTimeout(() => location.reload(), 900)
      // Saved, not made: it is the draft the user comes back to from here.
      if (!drafts.some((d) => d.id === made.id)) drafts.push(made)
    }
    // The drafts saved here, each a way back to where it was left.
    const kept = el('div', 'firstrun-drafts')
    const drawDrafts = () => {
      kept.replaceChildren()
      for (const d of drafts) {
        const go = el('button', 'firstrun-draft', t('firstrun.draft.continue', { name: d.name || d.id }))
        go.type = 'button'
        go.addEventListener('click', () => {
          body.replaceChildren(kept, newbornPage(api, { onMade, from: d }))
        })
        kept.append(go)
      }
      kept.hidden = !drafts.length
    }
    drawDrafts()
    const page = newbornPage(api, { onMade: (made) => { onMade(made); drawDrafts() } })
    body.append(kept, page)
    sheet.classList.add('firstrun-making')
    sheet.replaceChildren(head, body)
  }

  let state = { set: false, folder: '', suggested: '' }
  try { state = await api('/api/home') } catch { /* asked again on the press */ }

  const asking = () => {
    const head = el('header', 'firstrun-head')
    head.append(el('span', 'firstrun-step', '1 / 2'), el('h1', 'firstrun-title', t('firstrun.home.title')))
    const body = el('p', 'firstrun-text', t('firstrun.home.body'))

    const row = el('div', 'firstrun-row')
    const folder = el('input', 'firstrun-path')
    folder.type = 'text'
    folder.dir = 'ltr'
    folder.spellcheck = false
    folder.autocomplete = 'off'
    folder.value = state.folder || state.suggested || ''
    folder.placeholder = t('firstrun.home.placeholder')
    folder.setAttribute('aria-label', t('firstrun.home.placeholder'))
    const browse = el('button', 'firstrun-browse', t('firstrun.browse'))
    browse.type = 'button'
    row.append(folder, browse)

    const foot = el('div', 'firstrun-foot')
    const say = el('p', 'firstrun-say')
    say.setAttribute('role', 'status')
    const use = el('button', 'firstrun-use', t('firstrun.use'))
    use.type = 'button'
    foot.append(say, use)
    sheet.classList.remove('firstrun-making')
    sheet.replaceChildren(head, body, row, foot)
    folder.focus()

    const refused = async (res) => {
      try { return (await res.json()).error || t('firstrun.failed') } catch { return t('firstrun.failed') }
    }
    let busy = false
    const hold = (on) => { busy = on; use.disabled = browse.disabled = on }

    browse.addEventListener('click', async () => {
      if (busy) return
      hold(true)
      say.textContent = ''
      try {
        // The system's own folder dialog, opened by the program; the page only hears what was chosen.
        const res = await post('/api/home', { pick: true })
        const data = res.ok ? await res.json() : {}
        if (data.picked) folder.value = data.picked
      } catch { /* the dialog could not be shown: the box still takes a typed path */ }
      hold(false)
      folder.focus()
    })

    const keep = async () => {
      if (busy || !folder.value.trim()) return
      hold(true)
      say.classList.remove('bad')
      say.textContent = ''
      try {
        const res = await post('/api/home', { folder: folder.value.trim() })
        if (!res.ok) throw new Error(await refused(res))
        const now = await res.json()
        // A home that already holds agents: there is a family now, and the page should draw it.
        const family = await api('/api/minions')
        if (now.set && finished(family.minions)) return location.reload()
        drafts = (family.minions || []).filter((m) => m?.draft)
        making()
      } catch (why) {
        say.classList.add('bad')
        say.textContent = why?.message || t('firstrun.failed')
        hold(false)
      }
    }
    use.addEventListener('click', keep)
    folder.addEventListener('keydown', (event) => { if (event.key === 'Enter') keep() })
  }

  if (state.set) return making()
  asking()
}
