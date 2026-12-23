/* What a minion is doing, as facts -- and the two words the page draws from them.

   WHY: the panel kept ONE state per minion, a single word out of
   idle/listening/thinking/speaking. A minion that answered out loud while it went on using tools
   had to be one or the other, so the thinking animation stopped the moment the voice started and
   came back when it stopped. That is not two states; it is two things that are both true.

       isWorking · isSpeaking · isListening · isWaiting

   The single word is still produced here, because the CSS and the notices were written against it
   and there is no reason to rewrite them -- but it is derived, not stored. */

export const NOTHING = { working: false, speaking: false, listening: false, waiting: false }

/* One state event off the wire, folded onto what was already known about that minion.
   The server sends the facts; the old single word is still read for anything older. */
export function factsFrom(event, previous = NOTHING) {
  const one = event?.state
  return {
    working: Boolean(event?.working ?? (one === 'thinking')),
    speaking: Boolean(event?.speaking ?? (one === 'speaking')),
    listening: Boolean(event?.listening ?? (one === 'listening')),
    waiting: Boolean(event?.waiting ?? (event?.run_state === 'waiting_user')),
    run_id: event?.run_id ?? previous?.run_id ?? null,
    run_state: event?.run_state ?? previous?.run_state ?? null,
  }
}

/* The one word, in the order of what you would interrupt: their turn to speak, then its voice,
   then its work. */
export function oneWord(facts = NOTHING) {
  if (facts.listening) return 'listening'
  if (facts.speaking) return 'speaking'
  if (facts.working) return 'thinking'
  if (facts.waiting) return 'waiting'
  return 'idle'
}

/* And the mood of the ball, which is NOT one of those words when two things are true at once.
   The shader always had a uniform for each (swirl for thinking, wave for speaking); it was the
   panel that insisted on choosing. */
export function moodFor(facts = NOTHING) {
  if ((facts.working || facts.waiting) && facts.listening) return 'thinking_listening'
  if (facts.listening) return 'listening'
  if (facts.waiting && !facts.speaking) return 'waiting'
  if (facts.working && facts.speaking) return 'thinking_speaking'
  if (facts.speaking) return 'speaking'
  if (facts.working) return 'thinking'
  return 'idle'
}

/* What the row shows on a face: working, waiting on an answer, or nothing at all. */
export function doingWord(facts = NOTHING) {
  if (facts.waiting) return 'waiting'
  if (facts.working || facts.speaking) return 'working'
  return ''
}

/* An ending belongs to a particular seat and run. A replay from an older run has no visual effect. */
export function taskMood(task, current, run) {
  if (!task || !current || !run || task.minion !== current || task.id !== run) return ''
  return { failed: 'failed', cancelled: 'cancelled', interrupted: 'cancelled' }[task.state] || ''
}
