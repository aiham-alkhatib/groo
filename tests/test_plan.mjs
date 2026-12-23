/* The meter's words for each subscription (ui/plan.js). Shapes as plan_usage.py keeps
   them, with numbers from the first live read of both engines.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { planMeter, planSpent, planLines, clockOf, usageCard, stageOf, resetWords, tokensWords } from '../ui/plan.js'

const NOW = 1_790_166_736
const PLAN = {
  claude: { engine: 'claude', known: true, extra_usage: false, windows: [
    { key: 'five_hour', percent: 5, resets_at: NOW + 2263 }, { key: 'seven_day', percent: 14, resets_at: NOW + 142064 }] },
  codex: { engine: 'codex', known: true, extra_usage: false, windows: [
    { key: 'five_hour', percent: 3, resets_at: NOW + 16258 }, { key: 'seven_day', percent: 92, resets_at: NOW + 249681 }] },
}

test('the meter shows the most used window of the engine on screen', () => {
  // node has no page, so the words are the English book's (plan.js moved to t())
  assert.equal(planMeter(PLAN, 'claude', NOW).text, '14% · week')
  const codex = planMeter(PLAN, 'codex', NOW)
  assert.equal(codex.text, '92% · week')
  assert.equal(codex.warn, true, '92% is close enough to warn')
})

test('nothing known is null, not zero', () => {
  assert.equal(planMeter({}, 'codex', NOW), null)
  assert.equal(planMeter({ codex: { known: false, windows: [] } }, 'codex', NOW), null)
})

// A used-up window is the share alone, and red --
// when it comes back is in the card, not beside the ring.
test('a spent window is only its share, and knows it is spent until the reset', () => {
  const spent = { codex: { ...PLAN.codex, windows: [{ key: 'seven_day', percent: 100, resets_at: NOW + 3600 }] } }
  const meter = planMeter(spent, 'codex', NOW)
  assert.equal(meter.text, '100%')
  assert.equal(meter.percent, 100)
  assert.ok(meter.spent)
  assert.equal(planMeter(spent, 'codex', NOW + 3600).spent, null, 'free again at the reset')
})

test('extra usage paying on is not spent', () => {
  const paying = { ...PLAN.claude, extra_usage: true, windows: [{ key: 'five_hour', percent: 100, resets_at: NOW + 60 }] }
  assert.equal(planSpent(paying, NOW), null)
})

test('the card lists every window of both engines', () => {
  const lines = planLines(PLAN, NOW)
  assert.equal(lines.length, 4)
  assert.ok(lines[0].startsWith('Claude · 5 hours 5% · renews'))
  assert.ok(lines[3].startsWith('ChatGPT · week 92% · renews'))
})

test('a reset days away says how many days', () => {
  assert.match(clockOf(NOW + 3 * 86400, NOW), /in 3 days$/)
})

/* The usage card: Claude Code's card, one engine at a time. */
const CONV = { tokens: 84_300, limit: 102_000, base: 62_000, cap: 40_000, caps: [20_000, 40_000], auto_compact: true }

test('the card speaks for the engine on screen only', () => {
  const card = usageCard(PLAN, 'codex', CONV, NOW)
  assert.equal(card.name, 'ChatGPT')
  assert.deepEqual(card.plan.windows.map((w) => w.percent), [3, 92])
  assert.equal(card.context, null, "Codex's context is not read yet, so none is drawn")
})

test('a customer with one subscription sees nothing of the other', () => {
  const card = usageCard({ claude: PLAN.claude }, 'codex', null, NOW)
  assert.equal(card.plan, null)
  assert.equal(card.context, null)
})

/* -- a8f7397 had put the other engine's plan under it. */
test('the card is the selected engine only, even when the user holds both plans', () => {
  const card = usageCard(PLAN, 'codex', null, NOW)
  assert.equal(card.name, 'ChatGPT')
  assert.equal(card.others, undefined)
  assert.equal(usageCard(PLAN, 'claude', CONV, NOW).others, undefined)
})

test('each bar is coloured by how far along it is, and the ring by the worst', () => {
  assert.deepEqual([0, 69, 70, 89, 90, 100].map((p) => stageOf(p)), ['ok', 'ok', 'mid', 'mid', 'high', 'out'])
  const card = usageCard(PLAN, 'codex', null, NOW)
  assert.deepEqual(card.plan.windows.map((w) => w.stage), ['ok', 'high'])
  assert.equal(card.stage, 'high')
})

test('a spent window is out, whatever its number says', () => {
  const spent = { claude: { known: true, extra_usage: false, windows: [{ key: 'five_hour', percent: 100, resets_at: NOW + 60 }] } }
  assert.equal(usageCard(spent, 'claude', null, NOW).stage, 'out')
})

test('the context bar splits the instructions from the talk', () => {
  const { context } = usageCard(PLAN, 'claude', CONV, NOW)
  assert.equal(Math.round(context.percent), 83)
  assert.deepEqual(context.parts.map((p) => [p.kind, Math.round(p.share)]), [['base', 61], ['talk', 22]])
  assert.equal(context.stage, 'ok', 'compacting on its own: a full conversation is not a warning')
  assert.equal(usageCard(PLAN, 'claude', { ...CONV, auto_compact: false }, NOW).context.stage, 'mid')
})

/* (): under each cap, what a message sends at it -- this conversation's start + the cap. */
test('the card carries the start each cap is priced from', () => {
  assert.equal(usageCard(PLAN, 'claude', CONV, NOW).context.base, 62_000)
  assert.equal(usageCard(PLAN, 'claude', { ...CONV, tokens: 30_000 }, NOW).context.base, 30_000, 'never past what it holds')
})

test('reset words: hours and minutes today, the weekday beyond', () => {
  assert.equal(resetWords(NOW + 3 * 3600 + 46 * 60, NOW), 'Renews in 3h 46m')
  assert.equal(resetWords(NOW + 9 * 60, NOW), 'Renews in 9m')
  assert.match(resetWords(NOW + 3 * 86400, NOW), /^Renews (Sunday|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday) \d{2}:\d{2}$/)
})

test('token counts as the card writes them', () => {
  assert.deepEqual([850, 84_300, 244_300, 1_000_000].map(tokensWords), ['850', '84.3K', '244K', '1M'])
})
