/* tn(): a count takes the book's own form for it. Arabic names 2 rows, 3 to 10 rows and 11 rows with
   three different words, and a page that wrote or read as broken. */
import './arabic-page.mjs'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const { tn } = await import('../ui/i18n.js')
const en = (await import('../ui/lang/en.js')).default
const ar = (await import('../ui/lang/ar.js')).default

test('an Arabic count takes the dual, the plural of 3 to 10, then the singular', () => {
  assert.equal(tn('board.skipped', 1), 'تُرك صف واحد.')
  assert.equal(tn('board.skipped', 2), 'تُرك صفان.')
  assert.equal(tn('board.skipped', 3), 'تُركت 3 صفوف.')
  assert.equal(tn('board.skipped', 12), 'تُرك 12 صفًا.')
})

test('a key with no form for its count is the plain key, its {n} filled', () => {
  assert.equal(tn('board.cut', 4), '4 أخرى غير معروضة.')
})

test('every key counted with tn() has its plain key in both books, so a missing form never shows a key', () => {
  for (const key of ['board.skipped', 'board.cut']) assert.ok(key in en && key in ar, `${key} has no plain key`)
})
