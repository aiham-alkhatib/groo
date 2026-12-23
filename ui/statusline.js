import { t, digits } from './i18n.js'

/* The line above the composer: what the minion is doing, how many jobs run behind it, and a mark that
   moves while there is work.

   The mark is three grains circling a core, each on its own ring and pace -- the
   ball's grains, small. Slow while it thinks, quicker while it works, still and amber while it waits
   for them. Drawn for the panel, not Claude's star.

   WHAT COUNTS AS A JOB: this minion's work that goes on after, or beside, its turn -- extracting a
   file's text, sorting files, drawing a shape (the `job` events the notices already read). Other
   minions at work are marked on the family row, as before; they are not this line's business.

   `statusFor` is pure (tests/test_statusline.mjs); `makeStatusLine` only paints what it returns. */

import { makeMarks } from './status-marks.js'

const JOB_WORDS = { sort: t('statusline.job.sort'), extract: t('statusline.job.extract'), shape: t('statusline.job.shape') }

/* "مهمة بالخلفية" · "مهمّتين بالخلفية" · "٣ مهام بالخلفية" (1, 2 and 3 background jobs): Arabic counts its nouns. */
export function jobsLine(n) {
  if (!n) return ''
  if (n === 1) return t('statusline.jobs.one')
  if (n === 2) return t('statusline.jobs.two')
  // Arabic counts its nouns (3-10 take the plural, 11+ the singular); English has one plural.
  return t(n <= 10 ? 'statusline.jobs.few' : 'statusline.jobs.many', { n: digits(n) })
}

/* facts: working · speaking · waiting (facts.js) · doing: the activity line (activity.js) ·
   jobs: the kinds of this minion's running jobs, one entry per job.
   → { state: '' | 'thinking' | 'working' | 'waiting', word, tail } -- state '' hides the line. */
export function statusFor({ facts = {}, doing = '', jobs = [] } = {}) {
  const count = jobs.length
  // A question is waiting on the user's answer, a blocked tool on their permission -- two different
  // asks, so the line says which, and a question never reads as a permission.
  if (facts.waiting) {
    return { state: 'waiting', word: facts.permission ? t('statusline.waiting.permission') : t('statusline.waiting.answer'), tail: jobsLine(count) }
  }
  if (facts.working && doing) return { state: 'working', word: doing, tail: jobsLine(count) }
  if (facts.working) return { state: 'thinking', word: t('statusline.thinking'), tail: jobsLine(count) }
  if (facts.speaking) return { state: 'thinking', word: t('statusline.speaking'), tail: jobsLine(count) }
  if (count) {
    // Only jobs: the first one is the word, and the count says the rest.
    return { state: 'working', word: JOB_WORDS[jobs[0]] || t('statusline.working'), tail: count > 1 ? jobsLine(count) : '' }
  }
  return { state: '', word: '', tail: '' }
}

const NS = 'http://www.w3.org/2000/svg'
export function grains() {
  const svg = document.createElementNS(NS, 'svg')
  svg.setAttribute('viewBox', '0 0 18 18')
  svg.setAttribute('width', '16')
  svg.setAttribute('height', '16')
  svg.setAttribute('aria-hidden', 'true')
  svg.setAttribute('class', 'status-mark')
  const dot = (cx, cy, r, opacity, ring) => {
    const c = document.createElementNS(NS, 'circle')
    c.setAttribute('cx', cx); c.setAttribute('cy', cy); c.setAttribute('r', r)
    c.setAttribute('fill', 'currentColor')
    if (opacity) c.setAttribute('opacity', opacity)
    if (!ring) return c
    const g = document.createElementNS(NS, 'g')
    g.setAttribute('class', `status-grain ${ring}`)
    g.append(c)
    return g
  }
  svg.append(dot(9, 9, 1.7, '.55'), dot(9, 3.4, 1.5, '', 'g1'), dot(13.6, 11.8, 1.2, '.8', 'g2'), dot(3.2, 10.6, 1, '.6', 'g3'))
  return svg
}

export function makeStatusLine(el) {
  el.classList.add('status-line')
  el.setAttribute('role', 'status')
  el.setAttribute('aria-live', 'polite')
  const word = document.createElement('span')
  word.className = 'status-word'
  const tail = document.createElement('span')
  tail.className = 'status-tail'
  const marker = makeMarks()
  el.replaceChildren(marker.el, word, tail)
  el.hidden = true
  return {
    paint(status) {
      marker.set(status.kind || (status.state === 'waiting' ? 'wait' : status.state ? 'think' : ''))
      el.hidden = !status.state
      el.dataset.state = status.state || ''
      word.textContent = status.word
      tail.textContent = status.tail ? `· ${status.tail}` : ''
    },
  }
}
