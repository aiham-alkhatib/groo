/* Numbers are written the page's way, from one place.

   The English panel showed the plan's share as ٤٣٪: ui/layout.js had its own percent helper with the
   Arabic-Indic digits written into it, and ui/app.js asked for toLocaleString('ar') by name. Neither
   is an Arabic word, so the ratchet on Arabic literals never saw them.

   So: outside ui/i18n.js and the books, no module writes an Arabic-Indic digit, a ٪ sign, or asks for
   the 'ar' locale by name. And the helpers themselves write plain digits on a page that is not Arabic.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { number, percent, digits } from '../ui/i18n.js'

const UI = join(dirname(fileURLToPath(import.meta.url)), '..', 'ui')
const OWN = new Set(['i18n.js'])
const WRONG = [
  [/[٠-٩]/, 'an Arabic-Indic digit'],
  [/٪/, 'the Arabic percent sign'],
  [/toLocale\w*\(\s*['"]ar/, "the 'ar' locale by name"],
]

/* Comments may quote what went wrong ("found ٤٣٪"); only the code counts. */
function code(text) {
  return text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1')
}

test('no module writes Arabic digits or asks for the ar locale on its own', () => {
  const found = []
  for (const name of readdirSync(UI)) {
    if (!name.endsWith('.js') || OWN.has(name)) continue
    const body = code(readFileSync(join(UI, name), 'utf8'))
    for (const [pattern, what] of WRONG) if (pattern.test(body)) found.push(`${name}: ${what}`)
  }
  assert.deepEqual(found, [], 'numbers go through number() / percent() / digits() in ui/i18n.js')
})

test('a page that is not Arabic gets plain digits', () => {
  assert.equal(percent(42.6), '43%')
  assert.equal(digits('12 of 30'), '12 of 30')
  assert.equal(number(12345), '12,345')
})
