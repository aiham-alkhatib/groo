/* What a minion's own words are allowed to become in the page.

   This is the test the review earned. `render()` escaped `& < >` in text
   and then dropped an href straight into an attribute -- so a link whose URL
   contained a double quote closed the attribute and everything after it was
   markup. The input is a minion's reply, and a minion's reply contains
   whatever a document it just read told it to contain; that is the whole
   shape of a prompt-injection chain, and the page was the last door on it.

   Run with: node --test tests/

   ui/markdown.js imports nothing, which is why it can be loaded here at all --
   and is most of the reason it was pulled out of notebook.js. */

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { render } from '../ui/markdown.js'

const CTX = { vault: 'C:/vault', cwd: 'C:/vault/03 Projects/x' }

/* The tags that actually came out, with their attribute names.

   Asserting on the whole string is how a test like this goes wrong: the first
   version here checked that `onmouseover="` did not appear anywhere, and
   failed on output that was perfectly safe -- the words were sitting in the
   paragraph as visible text, outside any tag, exactly where an escaped attack
   is supposed to end up. What matters is not whether the characters are on the
   page; it is whether the browser reads them as markup.

   `escape()` turns every `<` in the text into `&lt;`, so any `<` left in the
   output opens a tag this renderer meant to open. Walking them is therefore
   the same question the browser will ask. */
const SAFE_TAGS = new Set(['p', 'a', 'b', 'i', 'ul', 'ol', 'li', 'code', 'pre',
                           'h1', 'h2', 'h3', 'h4', 'br', 'span', 'hr', 'blockquote'])
// `data-open` carries the file a reader link points at. It is inert by itself -- nothing reads it
// but the notebook's own click handler, and the server checks the path again before opening it.
const SAFE_ATTRS = new Set(['href', 'title', 'target', 'rel', 'class', 'data-open'])

function tags(html) {
  return [...html.matchAll(/<(\/?)([a-zA-Z][\w-]*)((?:[^>"]|"[^"]*")*)>/g)].map((m) => ({
    name: m[2].toLowerCase(),
    closing: Boolean(m[1]),
    attrs: [...m[3].matchAll(/([\w-]+)\s*=\s*"([^"]*)"/g)].map((a) => [a[1].toLowerCase(), a[2]]),
  }))
}

/* The one assertion every escaping test here makes: whatever the input was,
   the markup that came out is markup this renderer chose to write. */
function assertInert(html) {
  // Nothing left the tags half-open: strip every tag and no `<` remains.
  assert.ok(!html.replace(/<(\/?)([a-zA-Z][\w-]*)((?:[^>"]|"[^"]*")*)>/g, '').includes('<'),
            `a stray < survived: ${html}`)
  for (const tag of tags(html)) {
    assert.ok(SAFE_TAGS.has(tag.name), `unexpected <${tag.name}> in ${html}`)
    for (const [name] of tag.attrs) {
      assert.ok(!name.startsWith('on'), `event handler ${name} in ${html}`)
      assert.ok(SAFE_ATTRS.has(name), `unexpected attribute ${name} in ${html}`)
    }
  }
}

test('plain text is escaped', () => {
  const html = render('<script>alert(1)</script>')
  assert.ok(!html.includes('<script'), html)
  assert.ok(html.includes('&lt;script&gt;'), html)
})

test('a quote in a link URL cannot close the attribute', () => {
  // The exact shape that once broke.
  const html = render('[x](https://a" onmouseover="alert(1))')
  assertInert(html)
  assert.ok(html.includes('&quot;'), `the quote was not escaped: ${html}`)
})

test('a quote in a bare URL cannot close the attribute either', () => {
  assertInert(render('see https://a"onmouseover="alert(1) now'))
})

test('a quote in a link target cannot close the attribute', () => {
  assertInert(render('[label](notes/a" onmouseover="alert(1).md)', CTX))
})

test('a javascript: link is not turned into a link', () => {
  const html = render('[click](javascript:alert(1))')
  assert.ok(!/href="javascript:/i.test(html), html)
})

test('an html attribute smuggled through a wikilink is escaped', () => {
  assertInert(render('[[a" onerror="alert(1)]]', CTX))
  assertInert(render('[[a|b" onerror="alert(1)]]', CTX))
})

test('a tag smuggled through a link label is escaped', () => {
  assertInert(render('[<img src=x onerror=alert(1)>](https://ok.test)'))
})

test('code spans do not become markup', () => {
  const html = render('`<b>not bold</b>`')
  assert.ok(html.includes('<code>'), html)
  assert.ok(html.includes('&lt;b&gt;'), html)
  assert.ok(!html.includes('<b>'), html)
})

test('a fenced block is escaped whole', () => {
  const html = render('```\n<img src=x onerror=alert(1)>\n```')
  assert.ok(html.includes('<pre><code>'), html)
  assert.ok(!html.includes('<img'), html)
})

/* And the part that is not about safety: it still has to render. A test that
   only proves nothing happens would pass on a function that returns "". */

test('it still renders the marks it is meant to', () => {
  assert.ok(render('**bold**').includes('<b>bold</b>'))
  assert.ok(render('a *word* here').includes('<i>word</i>'))
  assert.ok(render('- one\n- two').includes('<li>'))
  assert.ok(render('# heading').length > 0)
})

test('a real link still works and is marked safe to open', () => {
  const html = render('[docs](https://example.com/a)')
  assert.ok(html.includes('href="https://example.com/a"'), html)
  assert.ok(html.includes('rel="noopener"'), html)
})

/* Links: what the panel will open itself, and what it refuses to point at.

   obsidian:// is gone. A file inside the minion's own folder becomes a link the
   reader opens, carrying its path relative to that folder; anything else becomes a name -- with
   nothing on hover, because a path on this machine must not reach the screen at all. */

test('a wikilink to a note under the minion folder opens in the reader', () => {
  const html = render('[[note]]', { vault: 'C:/vault', cwd: 'C:/vault' })
  assert.ok(html.includes('class="note-open"'), html)
  assert.ok(html.includes('data-open="note"'), html)
  assert.ok(!html.includes('obsidian://'), html)
})

test('a file link relative to the minion folder opens in the reader', () => {
  const html = render('[app.js](ui/app.js)', CTX)
  assert.ok(html.includes('data-open="ui/app.js"'), html)
})

test('a full file:// path the model wrote out resolves the same way', () => {
  const html = render('[app.js](file:///C:/vault/x/ui/app.js)',
                      { vault: 'C:/vault', cwd: 'C:/vault/x' })
  assert.ok(html.includes('data-open="ui/app.js"'), html)
})

test('a line number on the end of a link is not part of the file', () => {
  const html = render('[app.js](ui/app.js:533)', CTX)
  assert.ok(html.includes('data-open="ui/app.js"'), html)
})

test('a file outside the minion folder is a name and nothing more', () => {
  const html = render('[secret](../../other/thing.md)', CTX)
  assert.ok(html.includes('note-ref'), html)
  assert.ok(!html.includes('note-open'), html)
  // The whole point: no path anywhere, including a tooltip.
  assert.ok(!html.includes('title='), html)
  assert.ok(!html.includes('other/thing'), html)
})

test('with no minion folder known, nothing is offered as openable', () => {
  const html = render('[[note]]\n[a](ui/a.js)', { vault: 'C:/vault' })
  assert.ok(!html.includes('note-open'), html)
})

test('empty input is empty output, not a crash', () => {
  assert.equal(render(''), '')
  assert.equal(render(undefined), '')
  assert.equal(render(null), '')
})

/* Item 12: an email or a letter in its own box to copy whole. Code keeps its box. */
test('a fence named email, or unnamed and written in sentences, is a text to send', () => {
  const named = render('```email\nHi Anna,\nsee you Monday.\n```')
  assert.ok(named.includes('<pre class="sendable">'), named)
  const arabic = render('```\nمرحبا أستاذ،\nبدي أسأل عن موعد الامتحان.\n```')
  assert.ok(arabic.includes('<pre class="sendable rtl">'), arabic)
  const german = render('```\nSehr geehrte Damen und Herren,\nhiermit bewerbe ich mich um die Stelle als Fachinformatiker.\n```')
  assert.ok(german.includes('sendable'), german)
})

test('code stays code: a named language, a command, or a line that reads as code', () => {
  for (const md of ['```python\nprint("Hello there, this is a whole sentence.")\n```',
                    '```\nnpm install\n```',
                    '```\nconst total = items.reduce((a, b) => a + b, 0);\n```',
                    '```\n$ git status\n```']) {
    const html = render(md)
    assert.ok(html.includes('<pre><code>') && !html.includes('sendable'), html)
  }
})

test('a quote of two lines or more is a text to send; one line is a quote', () => {
  const letter = render('> Dear Mr. Weber,\n> thank you for the **quick** reply.')
  assert.ok(letter.includes('<pre class="sendable">Dear Mr. Weber,\nthank you for the quick reply.</pre>'), letter)
  const one = render('> just this')
  assert.ok(one.includes('<blockquote><p>just this</p></blockquote>'), one)
})

test('a text to send is escaped like everything else', () => {
  const html = render('```email\n<img src=x onerror=alert(1)> Hello, this is a sentence.\n```')
  assert.ok(!html.includes('<img'), html)
})

test('a file link with %20 for spaces and a bracket in its name opens that file', () => {
  const html = render('[one](04%20Exam/Talk%20%E2%80%94%20Topic%201%20(the%20boss).md) and [two](<04 Exam/a (b).md>)', CTX)
  assert.ok(html.includes('data-open="04 Exam/Talk — Topic 1 (the boss).md"'), html)
  assert.ok(html.includes('data-open="04 Exam/a (b).md"'), html)
  assert.ok(!html.includes('.md)'), html)
})
