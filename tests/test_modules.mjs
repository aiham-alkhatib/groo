/* Every module the page loads actually parses.

   Written after the same mistake twice, three days apart, both times in
   ui/scene.js: a comment inside a GLSL template literal that mentioned a
   variable in `backticks`. A backtick inside a template literal ends it, so
   the shader after that point was parsed as JavaScript, and the panel loaded
   as a black screen with `SyntaxError: Unexpected identifier 'uColor'` -- once
   'uColor', once 'lit'.

   Nothing caught it. `node --check` will not: these are ES modules and it
   parses them as scripts unless told, and the second time the browser was
   still serving the fix from a document that had never reloaded, so the stale
   error read as the same bug surviving. Twenty minutes each time.

   So: read each module, take the imports and exports off the front so it can
   be compiled without resolving anything, and hand it to the parser. It never
   runs -- `new Function` compiles the body and stops -- which is the whole
   trick: no browser, no three.js, no DOM, and every syntax error in the file
   is found in about a millisecond.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const UI = join(dirname(fileURLToPath(import.meta.url)), '..', 'ui')

/* Everything the page can load, except the libraries it did not write. */
const MODULES = readdirSync(UI).filter((name) => name.endsWith('.js'))

test('there is something to check', () => {
  assert.ok(MODULES.length >= 8, `only found ${MODULES.length} modules in ui/`)
})

for (const name of MODULES) {
  test(`${name} parses`, () => {
    const source = readFileSync(join(UI, name), 'utf8')
      // `import` and `export` are only legal inside a module, and this is
      // compiled as a function body. Taking them off costs nothing: neither
      // form can hide a syntax error in the rest of the file.
      .replace(/^\s*import\s[^\n]*$/gm, '')
      .replace(/^export\s+/gm, '')
    // An async body: a module may wait at its top (i18n.js loads the page's book so),
    // and everything else that parses in a plain function parses here too.
    const AsyncFunction = (async () => {}).constructor
    assert.doesNotThrow(() => new AsyncFunction(source), `${name} does not parse`)
  })
}
