/* One sentence at a time, on the line under the ball.

   The panel used to put the whole answer on screen the moment it arrived. A
   long answer then filled the window with a wall of text that nobody was
   reading -- because the voice was still on its first sentence, and by the
   time it reached the last one you had finished reading it two minutes ago.
   So: show the sentence the voice is saying now, then
   let it go and bring the next one. Or type it. In every case.

   So this file owns the reply line while an answer is being delivered, and it
   has two ways of pacing that, because there are two situations:

     THE VOICE IS ON -- and the pacing is not ours to invent. hub.py already
     cuts the reply into pieces for the synthesizer and plays them in order, so
     it publishes each piece as it starts playing and `piece()` puts exactly
     that on screen. The words on the line are the words in the air, to the
     syllable, because they are the same string.

     THE VOICE IS OFF -- nothing is speaking, so the panel sets the pace
     itself: the sentence is typed out and held for as long as it takes to
     read, then the next one replaces it. Typing is not decoration here; with
     no audio it is the only thing that says a sentence is arriving rather than
     sitting there finished.

   The whole answer is never lost: the notebook gets it in full, from the same
   event, and it was already doing that before this file existed.

   Nothing here knows about the panel's other states. Errors, your own words
   echoed back, and the live transcript while you speak all still go straight
   to the line through `show()` -- they are one line each and pacing them would
   be pacing a thing that has already arrived. */

/* Where a sentence ends, in the two scripts this panel speaks.

   The Arabic question mark and semicolon are their own characters and are not
   what a naive split on `?;` finds. A newline ends a sentence whatever
   precedes it. The ender stays attached to the sentence it closes -- a piece
   that starts with "؟" (the Arabic question mark) is a piece that will be read as gibberish. */
const ENDER = /([.!?؟…]+["'”»]?|[؛;:]|\n+)/

/* Long enough to be worth its own moment on screen.

   Cutting strictly at enders leaves fragments: "نعم." ("yes.") on a line of its own for
   a second and a half reads as a stutter, not as a sentence. Anything under
   this joins the piece before it.

   Eighteen, and the number is about the language rather than about taste. It
   was 28 first, which is the size of a short English sentence -- and the tests
   caught what that does to Arabic, where 28 characters is five words and a
   complete thought: «في عندك موعد مهم كمان.» ("you also have an important appointment") is twenty-two, and it was being
   glued onto the sentence before it. Arabic says the same thing in fewer
   characters, so the floor for "too small to stand alone" is lower. At 18 it
   still catches «نعم.» ("yes.") and «تمام.» ("okay."), which is all it was ever for. */
const SHORTEST = 18

export function pieces(text) {
  const parts = String(text || '').split(ENDER).filter((p) => p !== undefined)
  const out = []
  for (let i = 0; i < parts.length; i += 2) {
    const body = (parts[i] || '') + (parts[i + 1] || '')
    if (!body.trim()) continue
    const last = out.length - 1
    // Join a fragment onto the one before it -- or, if it is the first, wait
    // for the next to join onto it.
    if (last >= 0 && out[last].trim().length < SHORTEST) out[last] += body
    else out.push(body)
  }
  // And never leave the last piece as an orphan fragment.
  if (out.length > 1 && out[out.length - 1].trim().length < SHORTEST) {
    out[out.length - 2] += out.pop()
  }
  return out.map((p) => p.trim()).filter(Boolean)
}

/* How long a piece stays up when nothing is speaking it.

   Fourteen characters a second is an unhurried reading pace in both scripts,
   with a floor so a short sentence is not a flash and a ceiling so a long one
   does not strand you. Typing runs at four times reading speed: fast enough
   that the sentence is complete well before its time is up, slow enough to be
   a sentence arriving rather than appearing. */
const readMs = (text) => Math.min(7000, Math.max(1400, text.length * 71))
const typeMs = (text) => Math.min(1500, text.length * 18)

export function makeCaption(el) {
  let timer = null
  let typer = null
  let queue = []
  let at = 0
  // Once a piece has arrived from the player, the panel stops guessing: the
  // voice is the clock for the rest of this answer.
  let spoken = false

  const clear = () => {
    clearTimeout(timer)
    clearInterval(typer)
    timer = typer = null
  }

  const put = (text) => {
    el.textContent = text
    el.classList.add('in')
  }

  /* Typed into the line, against the CLOCK rather than against the ticks.

     How far through the sentence we are is read from the time that has passed,
     not from how many times the interval has fired. Counting ticks looked
     identical and was wrong: a browser throttles timers in a window that is
     not on screen -- to about one a second -- so a panel left in the
     background typed three characters in the time it should have typed forty,
     and then went on crawling long after the voice had finished the sentence.
     Measured, on a hidden window: 3 characters at 900ms.

     Off the clock, a throttled tick simply arrives late and catches up, which
     is what every animation that matters does. The one place this is visible
     is the one place it has to be right: the panel is often not the window you
     are looking at while it answers.

     Written against a snapshot of the string, so a piece replaced mid-type
     just stops -- the next call clears the interval before starting its own. */
  const type = (text) => {
    const started = performance.now()
    const span = Math.max(1, typeMs(text))
    put('')
    typer = setInterval(() => {
      const through = Math.min(1, (performance.now() - started) / span)
      el.textContent = text.slice(0, Math.round(text.length * through))
      if (through >= 1) { clearInterval(typer); typer = null }
    }, 24)
  }

  const next = () => {
    if (spoken || at >= queue.length) return
    const text = queue[at++]
    type(text)
    if (at < queue.length) timer = setTimeout(next, readMs(text))
  }

  return {
    /* The whole answer arrived. Start pacing it, in case nothing speaks it. */
    say(text) {
      clear()
      spoken = false
      queue = pieces(text)
      at = 0
      if (!queue.length) { put(''); return }
      next()
    },

    /* The player is saying this piece, now. */
    piece(text) {
      clear()
      spoken = true
      put(text)
    },

    /* A new turn, an interruption, or the line being cleared by something
       else. Whatever is half-typed stops where it is. */
    stop() {
      clear()
      queue = []
      at = 0
      spoken = false
    },
  }
}
