/* A minion's reply, turned into something readable -- and its links into
   places you can actually go.

   Lifted out of notebook.js for one reason: it is the piece with the
   escaping in it. A function that decides what a minion's own words are
   allowed to become in the page deserves a file with a name, and a test --
   which it now has, in tests/test_render.mjs, because a module that imports
   nothing can be run outside a browser.

   Nothing here touches the document. It takes text and returns text. */

/* Where a link in a reply actually points.

   Three shapes arrive from a minion and none of them is a web address:
   wikilinks ([[note]]), Markdown links relative to the minion's own working
   directory (the form Claude Code is told to write), and every so often a
   file:// path a model wrote out in full.

   They are not handed to obsidian:// (half of them did not open there, and the panel should
   not depend on another program). A file a minion names is opened by the panel itself, in its own
   reader: `data-open` carries the path, the page never shows it, and the
   server is what turns it into text. Keeping the path in an attribute rather
   than in an href is also what keeps the red line -- nothing from this
   machine is ever drawn on screen or sits in a status bar on hover.

   What can be opened is what sits inside the minion's own folder, the same
   boundary its tabs respect. A link pointing anywhere else stays what it
   always was: a name, readable, going nowhere. */
const slash = (p) => String(p || '').replace(/\\/g, '/').replace(/\/+$/, '')

function resolve(base, rel) {
  if (/^([a-zA-Z]:\/|\/)/.test(slash(rel))) return slash(rel)
  const parts = slash(base).split('/')
  for (const bit of slash(rel).split('/')) {
    if (!bit || bit === '.') continue
    if (bit === '..') parts.pop()
    else parts.push(bit)
  }
  return parts.join('/')
}

/* Null rather than false: "not inside" and "is the folder itself" are
   different answers, and the second one is an empty string. */
function insideVault(abs, vault) {
  const a = slash(abs), v = slash(vault)
  if (!v) return null
  if (a.toLowerCase() === v.toLowerCase()) return ''
  if (!a.toLowerCase().startsWith(v.toLowerCase() + '/')) return null
  return a.slice(v.length + 1)
}

/* The text has been through HTML escaping by the time a link is built, so the
   entities come back off before the path goes into an attribute. */
const plain = (s) => String(s).replace(/&lt;/g, '<').replace(/&gt;/g, '>')
  .replace(/&amp;/g, '&')

/* The deepest folder every minion works inside. One minion, or none, means
   there is nothing shared to derive, and links stay plain text. */
export function commonRoot(minions) {
  const paths = Object.values(minions || {}).map((m) => slash(m && m.cwd)).filter(Boolean)
  if (paths.length < 2) return paths[0] || ''
  const first = paths[0].split('/')
  let keep = first.length
  for (const other of paths.slice(1)) {
    const bits = other.split('/')
    let at = 0
    while (at < keep && at < bits.length
           && bits[at].toLowerCase() === first[at].toLowerCase()) at += 1
    keep = at
  }
  return first.slice(0, keep).join('/')
}

/* Just enough Markdown to read a reply.

   Claude writes Markdown and the voice strips it (tts/text.py). On screen it
   should be read the way it was written, so the marks that carry meaning are
   rendered and the rest is left as text. Written here rather than pulled in:
   the panel has no build step, ships no third-party script, and this is the
   subset that actually appears in a minion's answer. */
export function render(markdown, ctx = {}) {
  const escape = (s) => s.replace(/[&<>]/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]))

  /* A file the panel can open, as a path relative to the minion's own folder -- or null.

     `to` is a wikilink (vault-relative), a path relative to the minion's folder, an absolute
     path, or a file:// URL a model wrote out. All four end up as one absolute path, and the
     question asked of it is the same one every time: is it inside this minion's folder?

     The server asks it again, on the resolved path, and is the answer that counts. This is the
     page deciding what to draw as a link, not the page deciding what may be read. */
  const openable = (to, fromCwd) => {
    const cwd = ctx.cwd || ''
    if (!cwd) return null
    let bare = plain(slash(to)).replace(/^file:\/\/\/?/i, '').split('#')[0].replace(/:\d+$/, '')
    // A Markdown link writes a space as %20 (every link in a study reply did, and none
    // opened). A % that is not an escape leaves the path as it was.
    if (/%[0-9a-f]{2}/i.test(bare)) { try { bare = decodeURIComponent(bare) } catch { /* as written */ } }
    if (!bare) return null
    const base = fromCwd === null ? (ctx.vault || cwd) : cwd
    const inside = insideVault(resolve(base, bare), cwd)
    return inside === null || inside === '' ? null : inside
  }
  // Everything below runs on text `escape` has already been through, so a
  // label goes back out as it came in. Only the two places that leave HTML
  // text -- an attribute, and a URL -- need anything more.
  const attr = (s) => String(s).replace(/"/g, '&quot;')
  // `openable` hands back a path with the entities taken off, so it can be resolved; going back
  // into the page it is escaped again, all four characters, not just the quote.
  const attrPath = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;')
  // No `title`: the tooltip was the one place a path from this machine still reached the screen.
  const opener = (path, label) =>
    `<a href="#" class="note-open" data-open="${attrPath(path)}">${label}</a>`
  const leaf = (to) => slash(to).split('/').pop().replace(/\.md$/i, '')

  const inline = (s) => escape(s)
    // Code first: whatever is inside it must not be treated as a mark.
    .replace(/`([^`]+)`/g, (_, code) => `<code>${code}</code>`)
    // Wikilinks, before the Markdown form so [[a]] is never read as a label.
    // Their target is vault-relative, which is what a wikilink means.
    .replace(/\[\[([^\[\]|]+?)(?:\|([^\[\]]+))?\]\]/g, (whole, to, alias) => {
      const path = openable(to, null)
      const label = alias || leaf(to)
      return path ? opener(path, label) : `<span class="note-ref">${label}</span>`
    })
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g,
      (_, label, href) => `<a href="${attr(href)}" target="_blank" rel="noopener">${label}</a>`)
    // A link that is not a web address points at a file. Any file inside the minion's own folder
    // opens in the reader -- a note, a source file, a log, it makes no difference now that the
    // panel is the thing opening it. Anything else becomes a readable name that goes nowhere,
    // and with nothing on hover: a path outside this minion's folder is exactly what must not
    // appear.
    // The target may be <in angle brackets> or hold one level of (brackets): a file named
    // "Topic 1 (work).md" was cut at its own ")" and the rest leaked into the text.
    .replace(/\[([^\]]+)\]\((?:&lt;(.+?)&gt;|((?:[^()\n]|\([^()\n]*\))+))\)/g, (whole, label, angled, bare) => {
      const to = angled || bare
      if (/^(https?|mailto):/i.test(to)) return whole
      const path = openable(to, ctx.cwd)
      return path ? opener(path, label) : `<span class="note-ref">${label}</span>`
    })
    // attr() on the href in both forms: the text has been through escape(),
    // which handles & < > and leaves `"` alone -- correct for text, and an
    // open door in an attribute. A minion's own reply is the input here, and
    // a minion's reply can contain whatever a document it read told it to.
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g,
      (_, before, href) => `${before}<a href="${attr(href)}" target="_blank" rel="noopener">${href}</a>`)
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/(^|\W)\*([^*\n]+)\*/g, '$1<i>$2</i>')

  const out = []
  const lines = String(markdown || '').split('\n')
  let list = null
  let fence = null
  let fenceLang = ''

  const closeList = () => { if (list) { out.push(`</${list}>`); list = null } }
  const block = (body, lang) => (isProse(lang, body) ? sendable(body) : `<pre><code>${escape(body)}</code></pre>`)
  const sendable = (body) =>
    `<pre class="sendable${ARABIC.test(body) ? ' rtl' : ''}">${escape(body)}</pre>`

  for (let at = 0; at < lines.length; at += 1) {
    const line = lines[at]

    if (line.trim().startsWith('```')) {
      if (fence === null) { closeList(); fence = []; fenceLang = line.trim().slice(3).trim().toLowerCase(); continue }
      out.push(block(fence.join('\n'), fenceLang))
      fence = null
      continue
    }
    if (fence !== null) { fence.push(line); continue }

    // A quote. Two lines or more is almost always a text to send -- the email, the letter, the post --
    // so it gets the copy box; one line is a quote and reads as one.
    if (/^\s*>/.test(line)) {
      closeList()
      const quoted = []
      while (at < lines.length && /^\s*>/.test(lines[at])) {
        quoted.push(lines[at].replace(/^\s*>\s?/, ''))
        at += 1
      }
      at -= 1
      const text = quoted.join('\n').replace(/\*\*([^*\n]+)\*\*/g, '$1').trim()
      if (quoted.filter((l) => l.trim()).length >= 2) out.push(sendable(text))
      else out.push(`<blockquote><p>${inline(text)}</p></blockquote>`)
      continue
    }

    // A table needs its separator row to be a table at all, so the next line
    // is what decides -- not the pipes on this one.
    if (line.includes('|') && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[at + 1] || '')) {
      closeList()
      const cells = (row) => row.replace(/^\s*\|/, '').replace(/\|\s*$/, '').split('|')
      const head = cells(line).map((c) => `<th>${inline(c.trim())}</th>`).join('')
      const body = []
      at += 2
      while (at < lines.length && lines[at].includes('|')) {
        body.push(`<tr>${cells(lines[at]).map((c) => `<td>${inline(c.trim())}</td>`).join('')}</tr>`)
        at += 1
      }
      at -= 1
      out.push(`<table><thead><tr>${head}</tr></thead><tbody>${body.join('')}</tbody></table>`)
      continue
    }

    const heading = line.match(/^(#{1,4})\s+(.*)$/)
    if (heading) {
      closeList()
      const level = Math.min(4, heading[1].length + 2)
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`)
      continue
    }

    const bullet = line.match(/^\s*[-*+]\s+(.*)$/)
    const number = line.match(/^\s*\d+[.)]\s+(.*)$/)
    if (bullet || number) {
      const want = bullet ? 'ul' : 'ol'
      if (list !== want) { closeList(); out.push(`<${want}>`); list = want }
      out.push(`<li>${inline((bullet || number)[1])}</li>`)
      continue
    }

    if (!line.trim()) { closeList(); continue }
    closeList()
    out.push(`<p>${inline(line)}</p>`)
  }
  closeList()
  if (fence !== null) out.push(block(fence.join('\n'), fenceLang))
  return out.join('')
}

/* A text to send, or code? Each gets its own box with a copy button.

   Code already had its box and its copy button. An email a minion writes arrives in the same fence
   more often than not -- and drawn as code it runs left to right in a typewriter face with no
   wrapping, which is exactly wrong for a letter in Arabic. So a fence is read for what is in it:
   named a text kind -> text; named a language -> code; unnamed -> text only when it reads as
   sentences and nothing in it reads as code. When unsure it stays code: code drawn as prose
   loses its spacing, prose drawn as code is only less pleasant. */
const ARABIC = /[؀-ۿ]/
const TEXT_KINDS = new Set(['email', 'mail', 'letter', 'message', 'text', 'txt', 'plain', 'plaintext'])
const UNNAMED = new Set(['', 'markdown', 'md'])
const CODE_LINE = /^\s*(\$ |PS [A-Z]:|>>>|#!|import |from \S+ import|def |class |function |const |let |var |return |if \(|for \(|<\/?[a-z][\w-]*[\s>/])|[{};]\s*$|=>|:=|===?|\w\([^)]*\)\s*;?\s*$/m
const SENTENCE = /(^|\n)[^\n]*(\S+\s+){5,}\S*[.!?؟،:]\s*($|\n)/

export function isProse(lang, body) {
  if (TEXT_KINDS.has(lang)) return true
  if (!UNNAMED.has(lang)) return false
  if (CODE_LINE.test(body)) return false
  return ARABIC.test(body) || SENTENCE.test(body)
}
