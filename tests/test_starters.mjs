/* The starter shelf (ui/starters.js).

   What is checked here is not the wording of any one starter; it is the shape every new one has to
   arrive in, and the two promises the page makes about the shelf:

     a starter can be found -- by the everyday word, not the title
     a starter makes a whole agent -- so it is a brief, not a topic

   Groo ships one ready agent, the programmer, and the building shelf it draws on.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'

import { STARTERS, CATEGORIES, search, shelf, READY, READY_POWERS } from '../ui/starters.js'
import { EN } from '../ui/starters-en.js'

/* The page runs this exact function, so the test does too. A second copy of a
   matching rule here would be a second rule, and the one it checks would not be
   the one typed into the page. */
const found = (query) => search(query).map((s) => s.id)

test('every starter has the shape the page draws', () => {
  const seen = new Set()
  for (const s of STARTERS) {
    assert.ok(s.id && !seen.has(s.id), `id missing or repeated: ${s.id}`)
    seen.add(s.id)
    assert.ok(CATEGORIES[s.cat], `${s.id}: unknown shelf ${s.cat}`)
    assert.ok(s.title && s.hint && s.keys && s.text, `${s.id}: a field is empty`)
    // One glyph, because the card draws it beside the title and a sentence
    // there is not a face.
    assert.ok([...s.emoji].length <= 2, `${s.id}: the face is not one glyph`)
  }
})

test('every starter is a whole brief, not a topic', () => {
  // The length is the cheap proxy for the real rule (job, output, style, and
  // the one thing it must not do). A one-liner comes back as a vague agent.
  for (const s of STARTERS) {
    assert.ok(s.text.length >= 180, `${s.id}: too short to make a working agent`)
  }
})

test('the everyday word finds the starters it should', () => {
  assert.ok(found('كود').includes('code-review'))
  assert.ok(found('أمان').includes('security'))
  assert.ok(found('واجهات').includes('ui-designer'))
})

test('a loosely spelled word still finds it', () => {
  // أ written as ا: the one everybody types.
  assert.deepEqual(found('امان'), found('أمان'))
})

test('a short word does not match the middle of a longer one', () => {
  // Measured once: طب ("medicine") returned twelve starters, among them the interface designer (from
  // تطبيقات, "apps"). A two-letter query that answers with a web designer says the search is broken.
  assert.ok(!found('طب').includes('ui-designer'), 'طب reached the interface designer')
})

test('only the building shelf, and no law, medicine or engineering card', () => {
  assert.deepEqual(Object.keys(CATEGORIES), ['build'])
  assert.deepEqual(Object.keys(EN.categories), ['build'])
  const cards = readdirSync(new URL('../catalog/cards/', import.meta.url)).map((f) => f.replace(/\.json$/, ''))
  for (const id of ['lawyer', 'doctor-visit-prep']) assert.ok(!cards.includes(id), `${id} card is back`)
})

test('a ready agent only names skills the index has checked and will let it fetch', () => {
  // The page brings them from their pinned source at the birth (skills.bring), which refuses
  // anything the check flagged -- a name here that the index does not pass is a skill that silently
  // never arrives.
  const index = JSON.parse(readFileSync(new URL('../catalog/skills-index.json', import.meta.url), 'utf8'))
  const byId = new Map((index.skills || index).map((s) => [s.id, s]))
  for (const s of STARTERS.filter((x) => x.skills)) {
    assert.ok(Array.isArray(s.skills) && s.skills.length, `${s.id}: skills is not a list`)
    for (const id of s.skills) {
      const entry = byId.get(id)
      assert.ok(entry, `${s.id}: ${id} is not in the skills index`)
      assert.equal(entry.check?.status, 'ok', `${s.id}: ${id} is not checked ok`)
      assert.deepEqual(entry.check?.flags || [], [], `${s.id}: ${id} has flags`)
    }
  }
})

/* The English shelf. The program opens in English; what is checked is that the two shelves are the
   same shelf: the same ids, every field filled, and the same promises kept in the other language. */

const ARABIC = /[؀-ۿ]/
const english = shelf('en')

test('every starter is on the English shelf too, whole and in English', () => {
  assert.deepEqual(Object.keys(EN.starters).sort(), STARTERS.map((s) => s.id).sort())
  for (const s of english.starters) {
    for (const field of ['title', 'hint', 'keys', 'text']) {
      assert.ok(s[field], `${s.id}: ${field} is empty in English`)
      assert.ok(!ARABIC.test(s[field]), `${s.id}: ${field} is still Arabic`)
    }
    assert.ok(s.text.length >= 180, `${s.id}: too short in English to make a working agent`)
    assert.ok(s.emoji && english.categories[s.cat], `${s.id}: lost its face or its shelf`)
  }
  for (const label of Object.values(english.categories)) assert.ok(!ARABIC.test(label))
})

test('the Arabic page keeps the Arabic shelf, every other page reads English', () => {
  assert.equal(shelf('ar').starters, STARTERS)
  assert.equal(shelf('ar').categories, CATEGORIES)
  assert.equal(shelf('de').starters[0].title, english.starters[0].title)
})

test('the everyday English word finds the starters it should', () => {
  const hit = (query) => english.search(query).map((s) => s.id)
  assert.ok(hit('code').includes('code-review'))
  assert.ok(hit('security').includes('security'))
  // A short word matches the start of a word, not its middle.
  assert.ok(hit('ui').includes('ui-designer'))
  // And an Arabic word finds nothing on a shelf with no Arabic on it.
  assert.deepEqual(hit('كود'), [])
})

/* The ready agent: one agent for one field, born with its conversations already gathered under
   tracks, whole in both languages, and a brief short enough for its card to keep (newborn.WANT_MAX). */

const WANT_MAX = 700

test('the ready agent is on the shelf, whole, in both languages', () => {
  assert.deepEqual(READY, ['coder'])
  const ar = Object.fromEntries(STARTERS.map((s) => [s.id, s]))
  const en = Object.fromEntries(english.starters.map((s) => [s.id, s]))
  for (const id of READY) {
    for (const s of [ar[id], en[id]]) {
      assert.ok(s, `${id}: not on the shelf`)
      assert.ok(Array.isArray(s.tracks) && s.tracks.length >= 3, `${id}: a ready agent has its tracks`)
      assert.ok(s.tracks.length <= 20, `${id}: more tracks than a birth keeps`)
      assert.ok(Array.isArray(s.rail) && s.rail.length, `${id}: no side panel`)
      assert.match(s.color || '', /^#[0-9a-f]{6}$/, `${id}: no colour of its own`)
      assert.ok(s.text.length <= WANT_MAX, `${id}: longer than its card keeps (${s.text.length})`)
      for (const tr of s.tracks) assert.ok(tr.name.length <= 40 && tr.note.length <= 400, `${id}: ${tr.name} too long`)
    }
    assert.equal(en[id].tracks.length, ar[id].tracks.length, `${id}: the languages disagree on its tracks`)
    for (const tr of en[id].tracks) assert.ok(!ARABIC.test(tr.name + tr.note), `${id}: ${tr.name} is not English`)
  }
})

test('what a ready agent takes in is on the shelf, and is never another ready agent', () => {
  const ids = new Set(STARTERS.map((s) => s.id))
  const taken = STARTERS.filter((s) => READY.includes(s.id)).flatMap((s) => s.absorbs || [])
  for (const id of taken) {
    assert.ok(ids.has(id), `${id}: absorbs a starter that is not there`)
    assert.ok(!READY.includes(id), `${id}: a ready agent inside another`)
  }
  assert.equal(new Set(taken).size, taken.length, 'one starter taken in by two agents')
})

test('a ready agent is born able to read, write and search, never to run commands', () => {
  assert.deepEqual(Object.keys(READY_POWERS).sort(), ['notes', 'read', 'web', 'write'])
  assert.ok(!('run' in READY_POWERS))
})

test('none of the agents Groo left behind is back on the shelf', () => {
  const ids = new Set([...STARTERS.map((s) => s.id), ...Object.keys(EN.starters)])
  for (const id of ['jobs', 'markets', 'social', 'study', 'fit', 'health', 'travel', 'business', 'letters']) {
    assert.ok(!ids.has(id), `${id} is back`)
  }
})
