import { digits, t } from './i18n.js'

/* What a minion is doing, in one line that does not scroll past you.

   WHY: the line under the ball showed every tool call the moment it happened --
   "reading glass.js", "reading glass.js", "reading glass.js", "editing glass.js" -- which is a lot
   of movement saying one thing: it is working on glass.js. The detail is worth keeping; showing all
   of it in the place you glance at is what makes it useless.

   So this file holds the steps and says the short version. The steps themselves are not thrown
   away: the notebook still lists them, one row per group, and they open when you want them.

   THE RULES, in the order they apply:
     1. The same tool on the same thing, twice in a row, is one step with a count -- never two lines.
     2. Several steps of the same KIND in a row (reading, searching, writing) become the kind:
        "reading project files… (4)".
     3. One step on its own stays itself: "editing glass.js".
     4. When the turn ends, what it did to the files is the line: "edited 4 files".

   Pure: no DOM, no fetch, no timers. It is a list of what happened and a sentence about it, which
   is why it can be tested without a browser (tests/test_activity.mjs). */

export const TOOL_WORDS = {
  Read: t('activity.tool.read'), Write: t('activity.tool.write'), Edit: t('activity.tool.edit'),
  Glob: t('activity.tool.glob'), Grep: t('activity.tool.grep'), Bash: t('activity.tool.run'),
  PowerShell: t('activity.tool.run'), WebFetch: t('activity.tool.fetch'), WebSearch: t('activity.tool.search'),
  Task: t('activity.tool.task'), TodoWrite: t('activity.tool.todo'), NotebookEdit: t('activity.tool.edit'),
  MultiEdit: t('activity.tool.edit'), Skill: t('activity.tool.skill'),
}

/* What a tool is FOR. Reading and searching are one kind of waiting to sit through, and writing is
   another -- so a run that reads four files and greps twice is "reading and searching", not six lines. */
// The web is its own kind: a long run of searching should not read as "reading files"
// over an empty folder.
export const KIND = {
  Read: 'read', Glob: 'read', Grep: 'read', NotebookRead: 'read', WebFetch: 'web',
  WebSearch: 'web', Write: 'write', Edit: 'write', MultiEdit: 'write', NotebookEdit: 'write',
  Bash: 'run', PowerShell: 'run', Task: 'run', TodoWrite: 'plan', Skill: 'read',
}

const KIND_WORDS = {
  read: t('activity.kind.read'), write: t('activity.kind.write'), run: t('activity.kind.run'),
  plan: t('activity.tool.todo'), web: t('activity.kind.web'),
}

// Arabic-Indic on the Arabic page, plain elsewhere -- one rule for the whole panel, in i18n.js.
export function arabicNumber(value) {
  return digits(value)
}

export function kindOf(tool) { return KIND[tool] || 'run' }

/* One step, the way it would be written on its own. */
export function step(tool, detail) {
  const word = TOOL_WORDS[tool] || tool || ''
  return `${word} ${detail || ''}`.trim()
}

/* The trailing run of steps that share a kind. */
function tail(steps) {
  if (!steps.length) return []
  const kind = kindOf(steps[steps.length - 1].tool)
  let at = steps.length - 1
  while (at > 0 && kindOf(steps[at - 1].tool) === kind) at -= 1
  return steps.slice(at)
}

/* The line for a list of steps. Empty list, empty line -- the caller shows nothing. */
export function summarize(steps) {
  if (!steps || !steps.length) return ''
  const group = tail(steps)
  const last = group[group.length - 1]
  const targets = new Set(group.map((s) => s.detail).filter(Boolean))
  const times = group.reduce((sum, s) => sum + (s.times || 1), 0)
  // Rule 1 and 3: one thing, however many times it was touched.
  if (targets.size <= 1) return step(last.tool, last.detail)
  // Rule 2: several different things of the same kind.
  return `${KIND_WORDS[kindOf(last.tool)] || step(last.tool, '')}… (${arabicNumber(times)})`
}

/* What the turn did, once it is over. "" when it touched nothing worth saying. */
export function outcome(steps) {
  const written = new Set()
  for (const s of steps || []) if (kindOf(s.tool) === 'write' && s.detail) written.add(s.detail)
  if (!written.size) return ''
  if (written.size === 1) return t('activity.outcome.one', { file: [...written][0] })
  return t('activity.outcome.many', { count: arabicNumber(written.size) })
}

const KEEP = 200        // steps held per minion; the notebook keeps the rest of the story

/* One tracker for the whole panel: the steps are per minion, because two minions work at once and
   one of them being busy is not the other one's line. */
export function makeActivity() {
  const byMinion = new Map()

  function forMinion(id) {
    if (!byMinion.has(id)) byMinion.set(id, { steps: [], run: null })
    return byMinion.get(id)
  }

  return {
    /* A tool event arrived. Returns the line to show for that minion. */
    push(minionId, tool, detail, runId) {
      const held = forMinion(minionId)
      if (runId && held.run !== runId) { held.run = runId; held.steps = [] }
      const last = held.steps[held.steps.length - 1]
      // Rule 1: the same thing again is a count, not another step. This is where the four
      // identical "reading glass.js" lines stop being four of anything.
      if (last && last.tool === tool && last.detail === (detail || '')) last.times += 1
      else held.steps.push({ tool, detail: detail || '', times: 1, at: Date.now() })
      if (held.steps.length > KEEP) held.steps.splice(0, held.steps.length - KEEP)
      return summarize(held.steps)
    },
    /* A line the panel wrote itself (a note, a compaction): shown as it is, not grouped. */
    say(minionId, text) {
      const held = forMinion(minionId)
      held.steps.push({ tool: '', detail: text || '', times: 1, at: Date.now() })
      return text || ''
    },
    line(minionId) { return summarize(forMinion(minionId).steps) },
    outcome(minionId) { return outcome(forMinion(minionId).steps) },
    steps(minionId) { return forMinion(minionId).steps.slice() },
    count(minionId) { return forMinion(minionId).steps.reduce((n, s) => n + s.times, 0) },
    clear(minionId) { byMinion.delete(minionId) },
  }
}
