/* Where a sentence ends, when the sentence is Arabic.

   The reply line shows one piece at a time now, and the piece boundaries are
   the whole of whether that reads as speech or as a stutter. Everything here
   is about the two ways it goes wrong:

     * splitting on the wrong characters. The Arabic question mark (؟) and
       semicolon (؛) are their own code points -- a splitter written against
       `?` and `;` walks straight past them and hands the line one enormous
       piece, which is the bug this was built to fix.
     * splitting too well. Cut strictly at every ender and "نعم." gets a second
       and a half of screen to itself.

   Run with: node --test tests/

   ui/caption.js imports nothing, which is why it can be loaded here. */

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { pieces } from '../ui/caption.js'

test('nothing in, nothing out', () => {
  assert.deepEqual(pieces(''), [])
  assert.deepEqual(pieces('   \n  '), [])
  assert.deepEqual(pieces(undefined), [])
})

test('one sentence stays one piece', () => {
  const one = 'هاد جواب طويل كفاية ليكون جملة وحدة بحالها بلا ما ينقسم.'
  assert.deepEqual(pieces(one), [one])
})

test('the Arabic question mark ends a sentence', () => {
  const out = pieces('شو بدك تعمل اليوم بالضبط يا صاحبي؟ في عندك موعد مهم كمان.')
  assert.equal(out.length, 2)
  assert.ok(out[0].endsWith('؟'), `the ender belongs to its sentence: ${out[0]}`)
  assert.ok(out[1].startsWith('في'), `and never opens the next one: ${out[1]}`)
})

test('the Arabic semicolon ends a sentence', () => {
  const out = pieces('الأول لازم نخلص التقرير كامل؛ وبعدين منشوف باقي الشغل.')
  assert.equal(out.length, 2)
  assert.ok(out[0].endsWith('؛'))
})

test('a short fragment joins the sentence before it', () => {
  const out = pieces('نعم. هاد صحيح تماماً وبتقدر تعتمد عليه بكل الحالات.')
  assert.equal(out.length, 1, 'four characters do not deserve their own moment')
  assert.ok(out[0].startsWith('نعم.'))
})

test('a short last fragment joins backwards', () => {
  const out = pieces('هاد جواب طويل كفاية ليكون جملة وحدة بحالها بلا ما ينقسم. تمام.')
  assert.equal(out.length, 1)
  assert.ok(out[0].endsWith('تمام.'))
})

test('a newline ends a sentence even with no punctuation', () => {
  const out = pieces('السطر الأول من الجواب وفيه كلام كفاية\nوالسطر التاني كمان فيه كلام')
  assert.equal(out.length, 2)
})

test('every character survives the split', () => {
  const text = 'أول جملة كاملة وفيها كلام كفاية لتقف لحالها. '
             + 'وتانية كمان طويلة متل أختها بالضبط؟ '
             + 'وتالتة تختم فيها الفكرة كلها!'
  const out = pieces(text)
  assert.equal(out.length, 3)
  // Whitespace at the joins is trimmed; nothing else may be lost.
  assert.equal(out.join(' ').replace(/\s+/g, ' '),
               text.trim().replace(/\s+/g, ' '))
})

test('a wall of text becomes something you can keep up with', () => {
  const wall = Array.from({ length: 12 }, (_, i) =>
    `هاي الجملة رقم ${i + 1} وفيها كلام كفاية لتكون جملة كاملة بحالها.`).join(' ')
  const out = pieces(wall)
  assert.equal(out.length, 12, 'twelve sentences, twelve moments on the line')
  assert.ok(out.every((p) => p.length < 90))
})
