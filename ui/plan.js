/* The meter's words for each subscription's usage, read from the engines (plan_usage.py).

   The server
   asks both engines how much of the plan is used; this file turns that into what the meter says
   for the minion on screen, and the card under it for both engines.

   Pure, and its only import (i18n.js) runs without a page, so it is tested without a browser
   (tests/test_plan.mjs, in English). */

import { t, digits, percent } from './i18n.js'

export const ENGINE_NAMES = { claude: t('plan.engine.claude'), codex: t('plan.engine.codex') }
const WINDOW_WORDS = { five_hour: t('plan.window.five_hour'), seven_day: t('plan.window.seven_day') }
const ar = (n) => digits(Math.round(n))

/* A reset time as the user would say it: the hour today, or the day and the hour. */
export function clockOf(epoch, now = Date.now() / 1000) {
  if (!epoch) return ''
  const at = new Date(epoch * 1000)
  const hour = `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`
  const today = new Date(now * 1000)
  if (at.toDateString() === today.toDateString()) return hour
  const days = Math.max(1, Math.round((epoch - now) / 86400))
  return days === 1 ? t('plan.clock.in_day', { hour, n: ar(days) }) : t('plan.clock.in_days', { hour, n: ar(days) })
}

/* The window that stops this engine: 100% used, nothing paying on, reset not passed. Mirrors
   plan_usage.spent on the server, which is what actually refuses the turn. */
export function planSpent(view, now = Date.now() / 1000) {
  if (!view || view.extra_usage) return null
  let worst = null
  for (const w of view.windows || []) {
    if ((w.percent || 0) < 100) continue
    if (w.resets_at && w.resets_at <= now) continue
    if (!worst || (w.resets_at || Infinity) > (worst.resets_at || 0)) worst = w
  }
  return worst
}

/* The most used window: the one that will stop the conversation first. */
export function planWorst(view) {
  return (view?.windows || []).reduce((a, b) => (!a || b.percent > a.percent ? b : a), null)
}

/* What the meter says for `engine`, or null when nothing is known about it yet. */
export function planMeter(plan, engine, now = Date.now() / 1000) {
  const view = plan?.[engine]
  if (!view?.known) return null
  const out = planSpent(view, now)
  // Used up: the ring red and the share beside it, nothing more -- when it comes
  // back is in the card, and a message sent now is kept for then (carry_on.hold).
  if (out) return { text: percent(100), percent: 100, warn: true, spent: out }
  const worst = planWorst(view)
  if (!worst) return null
  return { text: t('plan.meter.used', { percent: ar(worst.percent), window: WINDOW_WORDS[worst.key] || worst.key }), percent: Math.min(100, worst.percent),
    warn: worst.percent >= 85, spent: null }
}

/* The card under the meter: every window of every engine, and when each renews. */
export function planLines(plan, now = Date.now() / 1000) {
  const lines = []
  for (const engine of Object.keys(ENGINE_NAMES)) {
    const view = plan?.[engine]
    if (!view?.known) continue
    for (const w of view.windows || []) {
      const when = clockOf(w.resets_at, now)
      const words = { engine: ENGINE_NAMES[engine], window: WINDOW_WORDS[w.key] || w.key, percent: ar(w.percent), when }
      lines.push(when ? t('plan.line.renews', words) : t('plan.line.plain', words))
    }
  }
  return lines
}

/* ---- the usage card --------------------------------------------------------

   Like the card Claude Code shows over its own
   ring: the context as a bar split by what fills it, then each window of the plan with its reset and
   its share, each bar coloured by how far along it is. Only the engine of the minion on screen. */

const PLAN_NAMES = { pro: 'Pro', max: 'Max', plus: 'Plus', team: 'Team', enterprise: 'Enterprise', free: 'Free' }
const CARD_WINDOWS = { five_hour: t('plan.card.five_hour'), seven_day: t('plan.card.seven_day') }
const WEEKDAYS = [t('plan.day.sun'), t('plan.day.mon'), t('plan.day.tue'), t('plan.day.wed'), t('plan.day.thu'),
  t('plan.day.fri'), t('plan.day.sat')]

/* How far along a share is, for its colour: calm, getting there, nearly out, out. */
export function stageOf(percent, spent = false) {
  if (spent || percent >= 100) return 'out'
  if (percent >= 90) return 'high'
  if (percent >= 70) return 'mid'
  return 'ok'
}

/* A token count as the card writes it: ٢٤٤٫٣ ألف, ٥٠٠ ألف, ١٫٢ مليون (244.3 thousand, 500 thousand, 1.2 million). */
export function tokensWords(n) {
  const fmt = (v, places) => digits(v.toFixed(places).replace(/\.0+$/, '').replace('.', t('plan.tokens.decimal_mark')))
  if (n >= 1e6) return t('plan.tokens.millions', { n: fmt(n / 1e6, 1) })
  if (n >= 1000) return t('plan.tokens.thousands', { n: fmt(n / 1000, n >= 1e5 ? 0 : 1) })
  return fmt(n, 0)
}

/* When a window comes back: in so many hours and minutes today, or the weekday and the hour. */
export function resetWords(epoch, now = Date.now() / 1000) {
  if (!epoch) return ''
  const left = epoch - now
  if (left <= 0) return t('plan.reset.now')
  if (left < 86400) {
    const h = Math.floor(left / 3600)
    const m = Math.floor((left % 3600) / 60)
    return h ? t('plan.reset.in_hours', { h: ar(h), m: ar(m) }) : t('plan.reset.in_minutes', { m: ar(m) })
  }
  const at = new Date(epoch * 1000)
  const hour = `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`
  return t('plan.reset.on_day', { day: WEEKDAYS[at.getDay()], hour: digits(hour) })
}

/* Everything the card draws, for `engine` only. `conv` is /api/context's answer for the minion on
   screen; its context is Claude's alone for now (Codex's is not read yet). */
export function usageCard(plan, engine, conv, now = Date.now() / 1000) {
  const view = plan?.[engine]
  let context = null
  if (engine === 'claude' && conv?.tokens && conv?.limit) {
    const base = Math.min(conv.base || 0, conv.tokens)
    context = {
      used: conv.tokens, limit: conv.limit, auto: conv.auto_compact !== false, base,
      cap: conv.cap || 0, caps: conv.caps || [],
      percent: Math.min(100, (conv.tokens / conv.limit) * 100),
      parts: [
        { name: t('plan.context.base'), share: (base / conv.limit) * 100, kind: 'base' },
        { name: t('plan.context.talk'), share: (Math.max(0, conv.tokens - base) / conv.limit) * 100, kind: 'talk' },
      ],
    }
    context.stage = context.auto ? 'ok' : stageOf(context.percent)
  }
  const windowsOf = (one) => {
    const gone = planSpent(one, now)
    return one?.known ? (one.windows || []).map((w) => ({
      key: w.key, label: CARD_WINDOWS[w.key] || w.key, percent: Math.min(100, w.percent),
      reset: resetWords(w.resets_at, now), stage: stageOf(w.percent, gone && gone.key === w.key) })) : []
  }
  const windows = windowsOf(view)
  const order = ['ok', 'mid', 'high', 'out']
  const stage = [context?.stage, ...windows.map((w) => w.stage)].filter(Boolean)
    .reduce((a, b) => (order.indexOf(b) > order.indexOf(a) ? b : a), 'ok')
  return {
    engine, name: ENGINE_NAMES[engine] || engine, context,
    plan: view?.known ? { name: PLAN_NAMES[view.plan] || view.plan || '', windows } : null,
    stage,
  }
}
