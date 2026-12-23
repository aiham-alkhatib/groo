/* "My profile": what this agent keeps about them, by kind -- the
   constraints it always respects, their preferences, and context about them.

   Every entry is their own words: the agent can only keep words the user wrote or said in a conversation
   (profile_memory.py checks it), and on this page the user writes them themselves. So each row shows the words
   as they are, who put them there, and a press that takes them off. A row taken off waits under
   "Removed lately" with a press that brings it back, because a mail could talk an agent into dropping
   one (said plainly in profile_memory.py).

   Everything goes in as text (textContent). */
import { t } from './i18n.js'

const KINDS = ['constraint', 'preference', 'context']
const el = (tag, cls, text) => {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}
const bidi = (node) => { node.dir = 'auto'; return node }
const ICON = {
  drop: '<path d="M5 5l10 10M15 5L5 15"/>',
  back: '<path d="M7.5 6.5L4.5 9.5l3 3M4.5 9.5H12a3.5 3.5 0 0 1 0 7h-2"/>',
}
const iconButton = (name, label) => {
  const b = el('button', 'pf-icon')
  b.type = 'button'
  b.title = label
  b.setAttribute('aria-label', label)
  b.innerHTML = `<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[name]}</svg>`
  return b
}

export function profilePage(api, who, name = '') {
  const wrap = el('div', 'pf')
  wrap.dataset.minion = who
  const lead = el('p', 'pf-lead', t('profile.lead', { name: name || who }))
  const say = el('p', 'pf-say')
  say.setAttribute('role', 'status')
  const lists = el('div', 'pf-kinds')
  const gone = el('section', 'pf-gone')
  const form = el('form', 'pf-add')
  wrap.append(lead, say, lists, form, gone)

  let data = { entries: [], dropped: [] }
  let request = 0

  async function load(note = '') {
    const mine = ++request
    try {
      const got = await api(`/api/profile?minion=${encodeURIComponent(who)}`)
      if (mine !== request) return
      data = { entries: got.entries || [], dropped: got.dropped || [] }
      say.textContent = note
      say.classList.remove('err')
      draw()
    } catch {
      if (mine === request) { say.textContent = t('profile.load-failed'); say.classList.add('err') }
    }
  }

  async function change(body, done) {
    try {
      const got = await api('/api/profile', { method: 'POST', body: JSON.stringify({ minion: who, ...body }) })
      data = { entries: got.entries || [], dropped: got.dropped || [] }
      say.textContent = done
      say.classList.remove('err')
      draw()
      return true
    } catch (error) {
      say.textContent = error.serverMessage || t('profile.save-failed')
      say.classList.add('err')
      return false
    }
  }

  function row(entry) {
    const li = el('li', 'pf-row')
    const words = bidi(el('q', 'pf-words', entry.words))
    const head = el('div', 'pf-row-head')
    head.append(bidi(el('b', null, entry.key)),
                el('small', null, entry.by === 'agent' ? t('profile.by-agent') : t('profile.by-you')))
    const drop = iconButton('drop', t('profile.remove'))
    drop.addEventListener('click', () => change({ act: 'drop', key: entry.key }, t('profile.removed', { label: entry.key })))
    li.append(head, words, drop)
    return li
  }

  function draw() {
    lists.replaceChildren(...KINDS.map((kind) => {
      const part = el('section', `pf-kind pf-${kind}`)
      part.append(el('h3', null, t(`profile.kind.${kind}`)), el('p', 'pf-hint', t(`profile.hint.${kind}`)))
      const rows = data.entries.filter((e) => e.kind === kind)
      const list = el('ul', 'pf-list')
      list.replaceChildren(...(rows.length ? rows.map(row) : [el('li', 'pf-empty', t('profile.none'))]))
      part.append(list)
      return part
    }))
    gone.hidden = !data.dropped.length
    gone.replaceChildren(el('h4', null, t('profile.removed-lately')), ...data.dropped.map((entry) => {
      const line = el('div', 'pf-gone-row')
      const back = iconButton('back', t('profile.bring-back'))
      back.addEventListener('click', () => change({ act: 'back', key: entry.key }, t('profile.brought-back', { label: entry.key })))
      line.append(bidi(el('span', null, `${entry.key}: «${entry.words}»`)), back)
      return line
    }))
  }

  /* Adding one by hand: the kind, a short label, their words. Saved under the label -- the same label
     again writes over it, which is how the user changes one. */
  const kind = el('div', 'pf-kind-pick')
  kind.setAttribute('role', 'radiogroup')
  kind.setAttribute('aria-label', t('profile.kind-label'))
  kind.value = 'constraint'
  for (const k of KINDS) {
    const chip = el('button', 'pf-chip', t(`profile.kind.${k}`))
    chip.type = 'button'
    chip.setAttribute('role', 'radio')
    chip.dataset.kind = k
    chip.addEventListener('click', () => pick(k))
    kind.append(chip)
  }
  function pick(k) {
    kind.value = k
    for (const c of kind.children) {
      c.classList.toggle('on', c.dataset.kind === k)
      c.setAttribute('aria-checked', String(c.dataset.kind === k))
    }
  }
  pick('constraint')
  const label = el('input', 'pf-label')
  label.maxLength = 64
  label.placeholder = t('profile.label-placeholder')
  label.setAttribute('aria-label', t('profile.label-placeholder'))
  label.dir = 'auto'
  const words = el('input', 'pf-words-in')
  words.maxLength = 200
  words.placeholder = t('profile.words-placeholder')
  words.setAttribute('aria-label', t('profile.words-placeholder'))
  words.dir = 'auto'
  const save = el('button', 'pf-save', t('profile.save'))
  save.type = 'submit'
  form.append(el('h4', null, t('profile.add')), kind, label, words, save)
  form.addEventListener('submit', async (e) => {
    e.preventDefault()
    if (!label.value.trim() || !words.value.trim()) return
    const ok = await change({ act: 'put', kind: kind.value, key: label.value, words: words.value },
                           t('profile.saved', { label: label.value.trim() }))
    if (ok) { label.value = ''; words.value = '' }
  })

  wrap.reload = () => load()
  load()
  return wrap
}
