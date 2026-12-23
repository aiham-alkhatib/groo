import { t, digits } from './i18n.js'

/* A conversation as a file, and a word found in it (parity item ③).

   Claude Code copies a reply, searches its transcript and exports a conversation (`/export`); the
   notebook did none of the three. This file is the part of that which is not the DOM: the Markdown a
   conversation becomes, the name of the file, and where a word sits in a text. The notebook and the
   page draw and download; what they draw is decided here.

   Pure -- its one import is the words (i18n.js) -- so it is tested without a browser (tests/test_transcript.mjs). The words a
   tool is read as (activity.js TOOL_WORDS) are handed in by the caller for the same reason. */

const two = (n) => String(n).padStart(2, '0')

/* from the conversation's own clock -- the last line written, not the machine's today. */
export function dayOf(epoch) {
  const at = new Date((epoch || 0) * 1000)
  return `${two(at.getDate())}.${two(at.getMonth() + 1)}.${at.getFullYear()}`
}

/* The file's name: the minion and the day, in letters every file system takes. A name in Arabic is
   kept -- Windows takes it -- but the marks a path cannot hold are dropped. */
export function fileName(minionName, epoch) {
  const who = String(minionName || 'minion').replace(/[\\/:*?"<>|\u0000-\u001f]/g, '').trim() || 'minion'
  const at = new Date((epoch || 0) * 1000)
  return `${who} — ${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}.md`
}

function toolLine(note, toolWords) {
  const words = toolWords[note.tool] || note.tool || ''
  return `> ${[words, note.text].filter(Boolean).join(' · ')}`
}

function askLines(note) {
  const qs = Array.isArray(note.questions) ? note.questions : []
  return qs.map((q, i) => {
    const said = Array.isArray(note.answers) ? (note.answers[i] || []).join(t('transcript.separator')) : ''
    return `**${t('transcript.question')}:** ${q.q}${said ? `\n**${t('transcript.your-answer')}:** ${said}` : ''}`
  }).join('\n\n')
}

/* The conversation, as he read it: who said what, the work between as quoted lines, a question card
   with what he chose. Consecutive work is one block, as the notebook folds it. A reply that only
   carried a card's answer is on the card already, so it is left out -- as the notebook does. */
export function toMarkdown(notes, { minionName = '', title = '', toolWords = {} } = {}) {
  const rows = (notes || []).filter((n) => n && !n.answer_to)
  const last = rows.reduce((t, n) => Math.max(t, Number(n.at) || 0), 0)
  const out = [`# ${title || t('transcript.title', { name: minionName })}`, '', `_${dayOf(last)}_`, '']
  let inWork = false
  for (const note of rows) {
    if (note.who === 'tool') {
      out.push(toolLine(note, toolWords))
      inWork = true
      continue
    }
    if (inWork) out.push('')
    inWork = false
    if (note.who === 'ask') out.push(askLines(note), '')
    else out.push(`**${note.who === 'you' ? t('transcript.you') : minionName}:**`, '', String(note.text || '').trim(), '')
  }
  return out.join('\n').replace(/\n{3,}/g, '\n\n').trim() + '\n'
}

/* Every place `needle` sits in `text`, as [start, end], case-insensitively. Overlaps are skipped --
   "aa" in "aaaa" is two, as a reader counts them. An empty needle finds nothing. */
export function findAll(text, needle) {
  const hay = String(text || '').toLowerCase()
  const want = String(needle || '').trim().toLowerCase()
  if (!want) return []
  const found = []
  for (let at = hay.indexOf(want); at !== -1; at = hay.indexOf(want, at + want.length)) {
    found.push([at, at + want.length])
  }
  return found
}

/* «٢ من ٥» -- or «ما في» when there is nothing. */
export function countLine(at, total) {
  return total ? t('transcript.count', { at: digits(at + 1), total: digits(total) }) : t('transcript.none')
}
