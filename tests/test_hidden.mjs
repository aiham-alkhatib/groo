/* An element the page starts hidden stays hidden.

   Written after the same mistake twice. The first time,.book-page set
   `display: flex` and every notebook panel stayed on screen at once. The
   second time it was.wrote and.wrote-list set to `display: grid`:
   two empty outlines sat under the reply after every turn that wrote nothing.

   The browser hides [hidden] with a display:none of its own, and that is a
   user-agent default -- any class rule that sets `display` outranks it. The
   attribute is right, the DOM says hidden, and the thing is on screen anyway,
   which is why neither case was found by asking the DOM.

   So: every element index.html marks `hidden`, whose class is given a
   `display` by style.css, must also have a `[hidden]` rule putting it back to
   none. Read-only, no browser.

   AND THE THIRD TIME, which this file did not catch: the fold of
   permissions in ui/powers.js. Nothing in index.html, nothing in style.css --
   an element built in a module and hidden from JS, with `display: grid` on its
   class in layout.css. Pressing the line folded nothing. Same bug, two blind spots. So the scan now covers both
   stylesheets, and every element a module hides with `.hidden =`.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const UI = join(dirname(fileURLToPath(import.meta.url)), '..', 'ui')
const html = readFileSync(join(UI, 'index.html'), 'utf8')
const strip = (text) => text.replace(/\/\*[\s\S]*?\*\//g, '')
const css = ['style.css', 'layout.css']
  .map((sheet) => strip(readFileSync(join(UI, sheet), 'utf8'))).join('\n')
const modules = readdirSync(UI).filter((file) => file.endsWith('.js'))

function rules() {
  const out = []
  for (const [, selectors, body] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    for (const selector of selectors.split(',')) out.push({ selector: selector.trim(), body })
  }
  return out
}

function hiddenClasses() {
  const found = []
  for (const [tag] of html.matchAll(/<[a-z][^>]*>/g)) {
    if (!/\shidden(?=[\s>=])/.test(tag.replace(/aria-hidden="[^"]*"/g, ''))) continue
    const classes = (tag.match(/class="([^"]*)"/) || [, ''])[1].split(/\s+/).filter(Boolean)
    for (const name of classes) found.push(name)
  }
  return found
}

/* An element a module hides: `const inside = el('div', 'powers-fold-body')` and, somewhere
   after it, `inside.hidden =...`. The name carries the classes it was built with. */
function hiddenFromJs() {
  const found = []
  for (const file of modules) {
    const code = strip(readFileSync(join(UI, file), 'utf8'))
    const born = new Map()
    for (const [, name, classes] of code.matchAll(/(?:const|let|var)\s+(\w+)\s*=\s*el\(\s*'[^']*'\s*,\s*'([^']*)'/g)) {
      // A name reused for a second element (settings.js builds two `line`s) keeps both sets,
      // so the scan errs towards asking about a class rather than missing one.
      born.set(name, [...(born.get(name) || []), ...classes.split(/\s+/).filter(Boolean)])
    }
    for (const [, name] of code.matchAll(/(\w+)\.hidden\s*=/g)) {
      for (const cls of born.get(name) || []) found.push(cls)
    }
  }
  return found
}

test('index.html has elements it starts hidden', () => {
  assert.ok(hiddenClasses().includes('tongue'), 'the parser found none -- the test would pass for nothing')
})

test('a class that sets display does not unhide its element', () => {
  const all = rules()
  const shows = (name) => all.some(({ selector, body }) =>
    selector === `.${name}` && /display\s*:\s*(?!none)/.test(body))
  const hides = (name) => all.some(({ selector, body }) =>
    selector === `.${name}[hidden]` && /display\s*:\s*none/.test(body))

  const broken = hiddenClasses().filter((name) => shows(name) && !hides(name))
  assert.deepEqual(broken, [], `add \`.${broken[0]}[hidden] { display: none; }\` to style.css`)
})

test('the modules hide elements from JS too', () => {
  assert.ok(hiddenFromJs().includes('powers-fold-body'),
    'the parser found the fold in ui/powers.js -- without it this test passes for nothing')
})

test('a class that sets display does not unhide an element a module hides', () => {
  const all = rules()
  const shows = (name) => all.some(({ selector, body }) =>
    selector.endsWith(`.${name}`) && /display\s*:\s*(?!none)/.test(body))
  /* Either the class says it for itself, or it is under the one blanket in this program:
     `.notices [hidden] { display: none !important; }` in style.css covers everything the notices
     root builds. Reading a blanket in general is beyond a text scan -- it cannot know which subtree
     a rule covers -- so the one that exists is named here rather than guessed at, and a new blanket
     somewhere else has to be added here too. */
  const blanketed = (name) => /^notices?-/.test(name)
    && all.some(({ selector, body }) => selector === '.notices [hidden]' && /display\s*:\s*none/.test(body))
  const hides = (name) => blanketed(name) || all.some(({ selector, body }) =>
    selector.endsWith(`.${name}[hidden]`) && /display\s*:\s*none/.test(body))

  const broken = [...new Set(hiddenFromJs())].filter((name) => shows(name) && !hides(name))
  assert.deepEqual(broken, [], `add \`.${broken[0]}[hidden] { display: none; }\` to the stylesheet`)
})
