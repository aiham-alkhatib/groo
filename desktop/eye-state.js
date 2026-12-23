// The eye's one state, and its one way to stop.
//
// With the turn spread over flags (a `thinking` wrapper for the ball's mood, a `pending` message, a
// poll that ran to its time limit whatever happened), a new conversation started while an answer was
// on its way left that poll running, and its answer could land in it. So a turn is ONE thing with a
// state and ONE AbortSignal that every step takes; a new turn, a new conversation, another minion --
// each cancels the one before, and nothing of it comes back.
//
// The states are the whole eye's, voice included: it talks and listens like the panel's ball. The
// ends -- cancelled, failed, source_lost -- are passed through on the way back to idle, so whoever
// listens hears how the turn ended.

const ACTIVE = ['listening', 'thinking', 'capturing', 'speaking', 'pointing'];
const ENDS = ['cancelled', 'failed', 'source_lost'];
const STATES = ['idle', ...ACTIVE, ...ENDS];

// Where each state may go next. Every active state may also end (ENDS); source_lost only while a
// picture is being taken -- it is the chosen window gone at that moment.
const NEXT = {
  idle: ['listening', 'thinking'],
  listening: ['thinking', 'idle'],
  thinking: ['capturing', 'speaking', 'pointing', 'idle'],
  capturing: ['thinking'],
  speaking: ['pointing', 'idle'],
  pointing: ['speaking', 'idle'],
};

function allowed(from, to) {
  if (ENDS.includes(from)) return to === 'idle';
  if (ENDS.includes(to)) return ACTIVE.includes(from) && (to !== 'source_lost' || from === 'capturing');
  return (NEXT[from] || []).includes(to);
}

function makeEyeState({ onChange } = {}) {
  let now = 'idle';
  let turn = null;          // the AbortController of the turn in flight, or null

  function set(next) {
    now = next;
    if (onChange) onChange(next);
  }

  // A move the table allows; anything else is refused and changes nothing (false).
  function go(next) {
    if (!STATES.includes(next) || !allowed(now, next)) return false;
    set(next);
    if (ENDS.includes(next)) {                 // an end ends the turn: anything still waiting on it stops
      const was = turn;
      turn = null;
      if (was) was.abort();
      set('idle');
    } else if (next === 'idle') turn = null;
    return true;
  }

  // A new turn: the one before (if any) is cancelled first. Returns the signal every step of this
  // turn takes -- a poll, a picture, a wait -- so one cancel reaches all of them.
  function begin() {
    cancel();
    turn = new AbortController();
    return turn.signal;
  }

  // Stop the turn in flight, wherever it is. Idle stays idle; nothing else happens twice.
  function cancel(why = 'cancelled') {
    const was = turn;
    turn = null;
    if (was) was.abort();
    if (ACTIVE.includes(now)) { set(ENDS.includes(why) && allowed(now, why) ? why : 'cancelled'); set('idle'); }
  }

  return {
    get state() { return now; },
    get signal() { return turn ? turn.signal : null; },
    go, begin, cancel,
  };
}

module.exports = { makeEyeState, STATES, ACTIVE, ENDS, allowed };
