/* A conversation as a file, and a word found in it (ui/transcript.js).

   What must hold: the export reads like the notebook -- who said what, the work between folded into
   quoted lines, a card with what the user chose, and a reply that only carried an answer left out; the file
   name takes no mark a path cannot hold; the search counts what a reader counts.

   Run with: node --test "tests/*.mjs"
*/

import './arabic-page.mjs'      // this file checks the Arabic page's words and digits
import { test } from 'node:test'
import assert from 'node:assert/strict'

import { toMarkdown, fileName, findAll, countLine, dayOf } from '../ui/transcript.js'

const AT = Date.UTC(2026, 8, 23, 12) / 1000
const NOTES = [
  { who: 'you', text: 'صلّح الدفتر', at: AT },
  { who: 'tool', tool: 'Read', text: 'hub.py', at: AT },
  { who: 'tool', tool: 'Edit', text: 'ui/notebook.js', at: AT },
  { who: 'alpha', text: 'تمام، **صلّحته**.', at: AT },
  { who: 'ask', questions: [{ q: 'أي لون؟', options: [] }], answers: [['الأزرق']], at: AT },
  { who: 'you', text: 'الأزرق', answer_to: 'x', at: AT },
]

test('the export reads like the notebook', () => {
  const md = toMarkdown(NOTES, { minionName: 'ألفا', toolWords: { Read: 'عم يقرأ', Edit: 'عم يعدّل' } })
  assert.ok(md.startsWith('# محادثة مع ألفا\n\n_23.09.2026_\n'))
  assert.ok(md.includes('**إنت:**\n\nصلّح الدفتر'))
  assert.ok(md.includes('> عم يقرأ · hub.py\n> عم يعدّل · ui/notebook.js\n\n**ألفا:**'))
  assert.ok(md.includes('تمام، **صلّحته**.'))                 // their Markdown, kept as written
  assert.ok(md.includes('**سؤال:** أي لون؟\n**جوابك:** الأزرق'))
  assert.equal(md.match(/الأزرق/g).length, 1)                  // the answer's own message is on the card
  assert.ok(md.endsWith('\n') && !md.includes('\n\n\n'))
})

test('a tool nobody named in Arabic keeps its own name', () => {
  assert.ok(toMarkdown([{ who: 'tool', tool: 'Skill', text: 'letters' }], { minionName: 'x' })
    .includes('> Skill · letters'))
})

test('the file name drops what a path cannot hold, and keeps Arabic', () => {
  assert.equal(fileName('ألفا', AT), 'ألفا — 2026-09-23.md')
  assert.equal(fileName('a/b:c*?', AT), 'abc — 2026-09-23.md')
  assert.equal(fileName('', AT), 'minion — 2026-09-23.md')
})

test('the day is the conversation\'s own', () => {
  assert.equal(dayOf(AT), '23.09.2026')
})

test('search finds every place, whatever the case, and nothing for nothing', () => {
  assert.deepEqual(findAll('Hub.py and hub.PY', 'hub'), [[0, 3], [11, 14]])
  assert.deepEqual(findAll('aaaa', 'aa'), [[0, 2], [2, 4]])
  assert.deepEqual(findAll('الدفتر والدفتر', 'الدفتر'), [[0, 6], [8, 14]])
  assert.deepEqual(findAll('text', '  '), [])
})

test('the count is said the way the panel says numbers', () => {
  assert.equal(countLine(1, 5), '٢ من ٥')
  assert.equal(countLine(0, 0), 'ما في')
})
