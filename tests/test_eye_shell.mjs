/* The eye's shell (desktop/eye*.js): the rules that do not need a screen.

   The live behaviour -- no picture while idle, one picture of exactly the chosen window after Send,
   a closed window takes nothing -- is measured by experiments/eye_probe/run_eye_probe.py against a
   stand-in panel. What is pinned here is what that probe cannot see:

     * nothing of the eye writes to disk or to browser storage: the picture lives in memory only,
       so a cancel or a crash leaves no file behind (cancel leaves no temp file);
     * the bubble page never holds the panel's token -- only the main process reads the address;
     * the shell starts the eye only when asked (settings or MINION_EYE), never by default;
     * every eye page parses (the bubble once shipped a `const eye` that collided with the preload's
       global and silently did nothing -- found by the probe).

   Run with: node --test "tests/*.mjs"
*/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const DESKTOP = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'desktop')
const read = (name) => readFileSync(path.join(DESKTOP, name), 'utf8').replace(/\r\n/g, '\n')
const EYE = ['eye.js', 'eye-bubble.js', 'eye-ball.js', 'preload-eye.js']

test('nothing of the eye writes to disk or to browser storage', () => {
  for (const name of EYE) {
    const code = read(name)
    for (const bad of [/\bwriteFile/, /createWriteStream/, /\bappendFile/, /localStorage/, /sessionStorage/,
      /indexedDB/, /\.toPNG\(\)/, /tmpdir/]) {
      assert.doesNotMatch(code, bad, `${name} ${bad}`)
    }
  }
})

test('the pages never see the panel token', () => {
  for (const name of ['eye-bubble.js', 'eye-ball.js', 'preload-eye.js']) {
    const code = read(name).replace(/\/\/.*$/gm, '')          // what the page runs, not what it says
    assert.doesNotMatch(code, /token|X-Minion-Token|panel-url|panelUrl/i, name)
  }
  assert.match(read('eye.js'), /X-Minion-Token/, 'the main process is where the token is used')
})

test('the title-bar press starts one eye lazily', () => {
  const main = read('main.js')
  assert.match(main, /ipcMain\.handle\('bar:eye-toggle'/)
  assert.match(main, /if \(!eyeWindow \|\| eyeWindow\.ball\.isDestroyed\(\)\)/)
  assert.match(main, /e\.sender !== win\.webContents/)
  assert.equal((main.match(/require\('\.\/eye'\)/g) || []).length, 1)
})

test('the one capture is armed, and camera or microphone stay refused', () => {
  const eye = read('eye.js')
  assert.match(eye, /setDisplayMediaRequestHandler/)
  assert.match(eye, /if \(!source \|\| !isBubble\(request\.frame\)\) return callback\(\{\}\)/)
  assert.match(eye, /!kinds\.includes\('audio'\) && !kinds\.includes\('video'\)/)
  // armed by eye:arm only, and consumed by the first request
  assert.match(eye, /chosenSource = null;/)
})

test('the ball moves with its size stated, so it cannot grow', () => {
  // getPosition + setPosition on a scaled display (1.125)
  // grew the 56 px ball to 310 px in 200 moves; setBounds with the size each time held it (measured).
  const eye = read('eye.js')
  assert.doesNotMatch(eye, /ball\.setPosition\(/)
  assert.match(eye, /ball\.setBounds\(\{ x: Math\.round\(ballAt\.x\), y: Math\.round\(ballAt\.y\), width: BALL, height: BALL \}\)/)
})

test('the picker shows every window in a box of one size', () => {
  // With 1fr columns a long window name widened its column: 196 against 151 px (measured). The probe
  // measures it live (picker_tiles_one_size); this pins the columns that cannot be pushed.
  const css = read('eye-bubble.css')
  assert.match(css, /\.grid \{[^}]*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/)
  assert.match(css, /\.grid button \{ min-width: 0;/)
  assert.match(css, /\.grid img \{[^}]*aspect-ratio: 16 \/ 10; object-fit: contain;/)
})

test('one state and one cancel run the eye turn (C0)', () => {
  // eye-state.js is tested on its own (test_eye_state.mjs);
  // this pins that eye.js goes through it: every wait takes the turn's signal, and another
  // minion cancel, and a picture goes only while the turn is taking one.
  const eye = read('eye.js')
  assert.match(eye, /require\('\.\/eye-state'\)/)
  assert.doesNotMatch(eye, /async function thinking\(/, 'the old mood wrapper is back beside the state')
  assert.match(eye, /async function follow\(panel, task, sender, signal\)/)
  assert.match(eye, /await nap\(POLL_MS, signal\);\n\s+if \(signal\.aborted\) return CANCELLED;/)
  assert.match(eye, /ipcMain\.handle\('eye:new'[\s\S]{0,400}eyeState\.cancel\(\);[\s\S]{0,200}\/api\/eye-talk/)
  assert.match(eye, /if \(eyeState\.state !== 'capturing' \|\| !shot\) return CANCELLED;/)
  assert.match(eye, /observed = \{ source: [^}]*width: Number\(shot\.width\), height: Number\(shot\.height\) \}/)
  assert.match(read('eye-bubble.js'), /if \(got\.why === 'cancelled'\)/)
})

test('a turn cancelled on the screen is cancelled in the panel too (C0 gap)', () => {
  // Before: or a new question stopped the waiting here, and the panel's engine went
  // on writing an answer nobody read. Every end of the state (cancelled · failed · source_lost) now
  // tells the panel which task; an answered turn has nothing left there; and a cancel that came while
  // the question was on its way ends the task the panel had just started.
  const eye = read('eye.js')
  assert.match(eye, /require\('\.\/eye-state'\)/)
  assert.match(eye, /makeEyeState\(\{ onChange: \(s\) => \{ paintMood\(\); if \(ENDS\.includes\(s\)\) dropTurn\(\); \} \}\)/)
  assert.match(eye, /function dropTurn\(\)[\s\S]{0,300}'\/api\/eye-talk', \{ minion: was\.minion, act: 'cancel', task: was\.id \}/)
  assert.match(eye, /if \(out\.ok\) turnTask = null;/)
  assert.match(eye, /if \(signal\.aborted\) \{[\s\S]{0,200}act: 'cancel', task \}\);\n\s+return CANCELLED;/)
  assert.match(eye, /if \(task\) turnTask = \{ id: task, minion: body\.minion \};/)
})

test('the eye listens with the panel ear, and a hidden bubble does not', () => {
  // 122. The probe measures it live (voice_heard_goes_as_words, hiding_closes_the_mic);
  // this pins the roads: heard words come back as text and go through eye:send, and every way the
  // bubble goes away -- ✕/Escape, a press outside, new conversation, another minion -- closes the microphone.
  const eye = read('eye.js')
  assert.match(eye, /ipcMain\.handle\('eye:listen'/)
  // ✕/Escape go through hidden(), which closes the microphone and ends the live conversation in the
  // bubble (a voice ending later must not open it under a hidden bubble).
  assert.match(eye, /ipcMain\.on\('eye:hide'[\s\S]{0,200}hidden\(\)/)
  assert.match(eye, /function hidden\(\) \{[\s\S]{0,200}'eye:live-off'[\s\S]{0,60}closeMic\(\);/)
  // A press outside only hides it: the live conversation goes on listening.
  assert.match(eye, /bubble\.on\('blur', \(\) => \{ if \(bubble && bubble\.isVisible\(\)\) bubble\.hide\(\); \}\);/)
  assert.doesNotMatch(eye, /bubble\.on\('blur'[^\n]*hidden\(\)/)
  assert.match(eye, /ipcMain\.handle\('eye:new'[\s\S]{0,400}await closeMic\(\);/)
  assert.match(eye, /\{ await closeMic\(\); eyeState\.cancel\(\); \}/)
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /await converseLive\(got\.text\)/, 'heard words took a road of their own')
  assert.match(bubble, /async function converseLive\(text\) \{[\s\S]{0,120}await converse\(text\)/)
  assert.match(read('preload-eye.js'), /listen: \(act, live\) => ipcRenderer\.invoke\('eye:listen'/)
})

test('after an answer the microphone opens with a tick, and «عيد» says it again without a turn', () => {
  // The tick sounds before the ear opens (it must not
  // be heard), after an answer only -- not after a cough of theirs. "Say it again" is recognised by the panel
  // (hub.eye_again); the bubble only waits for that voice, then listens again.
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /if \(answered\) \{[^\n]*\n\s*tick\(\);[\s\S]{0,160}setTimeout[\s\S]{0,120}\}\s*await open\(\);/)
  assert.match(bubble, /await api\.listen\('send', talking\)/)
  assert.match(bubble, /if \(got\.again\) \{ if \(talking\) again\(\{ task: got\.again, voice: true \}\); return; \}/)
  const eye = read('eye.js')
  assert.match(eye, /'\/api\/eye-listen', \{ minion: state\.minion\.id, act: 'send',\s*live: live === true, talk:/)
})

test('talking over the answer, and the keyboard starts the live conversation', () => {
  // The panel decides (barge.py, its tests);
  // this pins the shell's roads: a live question says so, a sentence said over the voice goes as theirs
  // next message, and a key starts the live conversation with the bubble hidden.
  const eye = read('eye.js')
  assert.match(eye, /live: live === true/, 'the panel does not know the question was live')
  assert.match(eye, /ev\.type === 'eye-barged'[^\n]*'eye:barged'/)
  assert.match(eye, /globalShortcut\.register\(liveShortcut, liveKey\)/)
  // Two keys under one hand.
  assert.match(eye, /DEFAULT_LIVE_SHORTCUT = 'Alt\+`'/)
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /api\.send\(text, talking, shot\)/)
  assert.match(bubble, /api\.onBarged\(/)
  assert.match(bubble, /api\.onLive\(/)
  assert.match(bubble, /api\.onLiveOff\(/)
  // A question cut short by their sentence is not an error to show.
  assert.match(bubble, /got\.why === 'cancelled' \|\| \(!got\.ok && \(barge \|\| adding\)\)/)
  const preload = read('preload-eye.js')
  for (const channel of ['eye:barged', 'eye:live', 'eye:live-off', 'eye:more-start', 'eye:more']) {
    assert.ok(preload.includes(`'${channel}'`), channel)
  }
})

test('what the user adds while it thinks goes with what the user said, as one message', () => {
  // The panel
  // stops the turn and hears the rest (hub._eye_thinking_on, its tests); the shell joins the two.
  const eye = read('eye.js')
  assert.match(eye, /ev\.type === 'eye-more-start'\) \{[\s\S]{0,120}'eye:more-start'/)
  assert.match(eye, /ev\.type === 'eye-more'\) \{[\s\S]{0,140}'eye:more'/)
  // And the ball listens while the user is heard, with their loudness: listening from eye-more-start to eye-more, the panel's eye-more-mic as its level.
  assert.match(eye, /const doing = adding \? 'listening'/)
  assert.match(eye, /ev\.type === 'eye-more-start'\) \{\s*adding = true;\s*paintMood\(\);/)
  assert.match(eye, /ev\.type === 'eye-more-mic' && adding\) toBall\('eye:mic'/)
  assert.match(eye, /ev\.type === 'eye-more'\) \{\s*adding = false;\s*paintMood\(\);/)
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /text = extra \? `\$\{text\} \$\{extra\}` : text;/)
  // The takes of a barge go the same road, and hiding or the key end the wait for what the user added.
  assert.match(bubble, /async function takeBarge\(\) \{[\s\S]{0,200}await converseLive\(text\)/)
  assert.match(bubble, /api\.onLiveOff\(\(\) => \{[\s\S]{0,120}if \(adding\) adding\.done\(''\);/)
})

test('three buttons on top and the taskbar, the rest in the settings', () => {
  // Three buttons in the header; one of them sends the eye to the taskbar.
  const html = read('eye-bubble.html')
  const header = html.slice(html.indexOf('<header>'), html.indexOf('</header>'))
  assert.deepEqual([...header.matchAll(/<button id="([\w-]+)"/g)].map((m) => m[1]), ['fresh', 'settings-open', 'minimize', 'close'])
  const settings = html.slice(html.indexOf('<section id="settings"'), html.indexOf('</section>', html.indexOf('<section id="settings"')))
  for (const id of ['minions', 'views', 'levels', 's-change', 's-talks']) assert.match(settings, new RegExp(`id="${id}"`))
  // The same icon closes them, and every section hides the others when shown.
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /if \(mode === 'settings'\) \{ back\(\); return; \}/)
  assert.match(bubble, /\['pick', 'talks', 'ask', 'chat', 'settings', 'keys'\]/)
})

test('the level and the pointing are drop-downs, and the keys have a list', () => {
  // Drop-downs of the panel's own, and a list of the keys.
  const html = read('eye-bubble.html')
  assert.match(html, /<div id="levels" class="dd"><\/div>/)
  assert.match(html, /<div id="pointers" class="dd"><\/div>/)
  assert.match(html, /<button id="s-keys"/)
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /dropdown\(\$\('levels'\), 'levels', \['direct', 'medium', 'deep'\]/)
  assert.match(bubble, /dropdown\(\$\('pointers'\), 'pointers', \['steps', 'ball', 'light'\]/)
  assert.match(bubble, /setAttribute\('role', 'listbox'\)/)
  // Not a <select>: Windows draws its list white, outside the panel's ink.
  assert.doesNotMatch(html, /<select/)
  // Escape closes an open drop-down before it hides the bubble.
  assert.match(bubble, /if \(openDrop\) \{[^\n]*return; \}\r?\n\s*if \(mode === 'keys'\) \{ settings\(\); return; \}\r?\n\s*api\.hide\(\);/)
  // The list says each key, and says when another program holds it.
  const eye = read('eye.js')
  assert.match(eye, /\{ what: 'open', keys: shortcut, taken: shortcutTaken \}/)
  assert.match(eye, /\{ what: 'live', keys: liveShortcut, taken: liveTaken \}/)
  assert.match(eye, /\{ what: 'snip', keys: snipShortcut, taken: snipTaken \}/)
  assert.match(eye, /hearing: eyeState\.state === 'listening', keys: keysView\(\)/)
})

test('the snip key cuts a part once and sends it with the next message', () => {
  const eye = read('eye.js')
  assert.match(eye, /DEFAULT_SNIP_SHORTCUT = 'Alt\+Shift\+`'/)
  assert.match(eye, /globalShortcut\.register\(snipShortcut, snipKey\)/)
  // What the eye looks at when the minion asks is not touched: the cut part has a place of its own.
  const snip = eye.slice(eye.indexOf('async function snipKey'), eye.indexOf('function toggle'))
  assert.doesNotMatch(snip, /state\.source =/)
  assert.match(snip, /snipped = \{ kind: 'region', display: r\.display, region: r \}/)
  // Sent with the message, as the region it is, and used up once sent.
  assert.match(eye, /body\.observed = \{ source: 'region', width: Number\(shot\.width\), height: Number\(shot\.height\) \}/)
  assert.match(eye, /if \(cut\) snipped = null;/)
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /const shot = clip;\r?\n\s*clip = null;/)
  assert.match(bubble, /api\.onSnip\(async \(crop\) => \{\r?\n\s*try \{\r?\n\s*clip = await grab\(crop\);/)
  assert.match(read('preload-eye.js'), /onSnip: \(fn\) => ipcRenderer\.on\('eye:snip'/)
})

test('a message typed while the microphone listens closes it on the panel too', () => {
  // Enter on what it heard must close the microphone on the panel too, or the next press would say
  // it was on. And after its answer the live conversation goes on.
  const eye = read('eye.js')
  assert.match(eye, /if \(eyeState\.state === 'listening'\) await closeMic\(\);\n\s*const signal = eyeState\.begin\(\);/)
  const bubble = read('eye-bubble.js')
  for (const fn of ['send', 'more']) {
    const from = bubble.indexOf(`async function ${fn}()`)
    const body = bubble.slice(from, from + bubble.slice(from).search(/\r?\n\}\r?\n/))
    assert.match(body, /typedOverTheMic\(\);/, fn)
    assert.match(body, /if \(talking\) again\(answered\);/, fn)
  }
})

test('words first: the picker opens only when a look needs a window', () => {
  // No window is needed to send; a look with none chosen asks, and waits.
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /\$\('send'\)\.disabled = !m;/)
  assert.doesNotMatch(bubble, /!chosen\.source\) pick\(\)/)
  assert.match(bubble, /armed\.why === 'choose'/)
  assert.match(bubble, /api\.unchosen\(\)/)
  const eye = read('eye.js')
  assert.match(eye, /return \{ ok: false, why: 'choose' \}/)
  assert.match(eye, /state\.minion \? mode : 'pick'/)
  // Left without a choice, the turn ends -- only from the capture it was waiting in.
  assert.match(eye, /ipcMain\.on\('eye:unchosen'[\s\S]{0,160}eyeState\.state === 'capturing'\) eyeState\.go\('source_lost'\)/)
  // And while it thinks, it says it thinks -- on every question read as always looking.
  assert.doesNotMatch(read('../ui/lang/ar.js'), /"eye\.thinking": "\{name\} عم يشوف…"/)
})

test('marks that could not be drawn are said under the answer', () => {
  // A line under the answer rather than a "look here" with nothing there.
  // Every reason eye-marks.js gives for not drawing has a line -- but no marks, or a cancelled turn, say
  // nothing. The live side (a moved window, the line shown) is the probe's marks_lost_said_under_answer.
  const marks = read('eye-marks.js')
  const whys = new Set([...marks.matchAll(/refuse\('([\w-]+)'\)|why: '([\w-]+)'/g)].map((m) => m[1] || m[2]))
  const eye = read('eye.js')
  const lost = Function(`return ${eye.match(/const LOST = (\{[\s\S]*?\});/)[1]}`)()
  for (const why of whys) {
    if (why === 'none' || why === 'cancelled') assert.equal(lost[why], undefined, why)
    else assert.ok(lost[why], `no line for «${why}»`)
  }
  // The words, in both books, through the eye's own keys.
  const keys = Function(`return ${eye.match(/const KEYS = (\{[\s\S]*?\});/)[1]}`)()
  for (const name of new Set(Object.values(lost))) {
    for (const code of ['ar', 'en']) assert.match(read(`../ui/lang/${code}.js`), new RegExp(`"${keys[name].replace(/\./g, '\\.')}": "[^"]+"`), `${code} ${name}`)
  }
  // By its task, so it lands under its own answer whichever arrives first.
  assert.match(read('preload-eye.js'), /eye:marks-lost/)
  assert.match(read('eye-bubble.js'), /lostMarks\.get\(entry\.task\)/)
  // The window's owner reaches the check (winrect `life`): left out, no window was ever the same.
  assert.match(eye, /client: box\(r\.client\), life \}/)
})

test('the bubble follows what is in it, within bounds', () => {
  // At one fixed size (400x470) the ask box filled the window.
  const eye = read('eye.js')
  assert.match(eye, /ipcMain\.on\('eye:fit'/)
  assert.match(read('preload-eye.js'), /eye:fit/)
  assert.match(read('eye-bubble.js'), /api\.fit\(natural \+ 12\)/)
  assert.doesNotMatch(read('eye-bubble.css'), /#ask textarea \{ flex: 1/)
})

test('the eye is the panel ball, and only the ball takes the mouse', () => {
  const eye = read('eye.js')
  assert.match(eye, /ball\.loadURL\(scheme\.ballUrl\(\)\)/)
  assert.doesNotMatch(eye, /loadFile\(path\.join\(__dirname, 'eye-ball\.html'\)\)/)
  assert.match(eye, /ball\.setIgnoreMouseEvents\(true, \{ forward: true \}\)/)
  assert.match(read('eye-ball.js'), /import\('\/glass\.js'\)/)
})

test('every eye page parses', () => {
  for (const name of EYE) {
    const body = read(name).replace(/^\s*(const|let) \{[^}]*\} = require\([^)]*\);?/gm, '')
    assert.doesNotThrow(() => new Function(body), name)
  }
  // the bubble must not declare a top-level `eye`: the preload's global owns that name
  assert.doesNotMatch(read('eye-bubble.js'), /^(const|let|var) eye\b/m)
})

test('the ball tucks at an edge and goes to the taskbar', () => {
  // Measured live on the real ball (left and right, the arrow
  // sliding along the edge only, a taskbar button of its own, gone again on restore). Pinned here: the roads.
  const ball = read('eye-ball.js')
  assert.match(ball, /else if \(down && !docked\) window\.eye\.ball\('drop'\)/)
  assert.match(read('eye-ball.html'), /<div id="tab">/)
  const shell = read('eye.js')
  assert.match(shell, /if \(what === 'drop'\) maybeDock\(\);/)
  assert.match(shell, /if \(what === 'click' && docked\) \{ undock\(\); return; \}/)
  // Tucked, it slides along its edge only.
  assert.match(shell, /x: ballAt\.x \+ \(docked \? 0 : Number\(dx\) \|\| 0\)/)
  // The taskbar: the bubble's door only, a button of its own, and every key brings the ball back.
  assert.match(shell, /if \(bubble && e\.sender === bubble\.webContents\) toTaskbar\(\);/)
  assert.match(shell, /appId: 'minions\.eye'/)
  assert.equal((shell.match(/^\s+fromTaskbar\(\);/gm) || []).length, 4)    // open · the live key · the snip key · a failure
  // A stand-in closed, or the program quitting, can show a destroyed ball (a main-process error);
  // and removeAllListeners takes Electron's own handlers. So:
  assert.doesNotMatch(shell, /standIn\.removeAllListeners|s\.removeAllListeners/)
  assert.match(shell, /const showBall = \(\) => \{\s+if \(ball\.isDestroyed\(\)\) return;/)
  assert.doesNotMatch(shell, /standIn\.on\('focus'/)                    // restore only (a hidden bubble may hand it focus)
  assert.match(read('preload-eye.js'), /minimize: \(\) => ipcRenderer\.send\('eye:minimize'\)/)
  // In and out smoothly (measured frame by frame): the slide starts from
  // where the window really is, the ball may leave its window, the arrow waits for the ball to be out,
  // and the window hides only after the ball has shrunk away.
  assert.match(shell, /const was = ball\.getBounds\(\)\.x;/)
  assert.match(ball, /glass\.setFree\(true\)/)
  assert.match(ball, /whenOut\(side, tuck\)/)
  assert.match(shell, /awayTimer = setTimeout\(\(\) => \{ if \(standIn && !ball\.isDestroyed\(\)\) ball\.hide\(\); \}, AWAY_MS\)/)
  assert.match(read('../ui/jelly.js'), /b\.view = b\.free \? b\.shift :/)
})

test('the bar has Stop while the answer is on its way', () => {
  // The send arrow becomes Stop while
  // writing; a press ends the turn through the one state (eye:stop -> eyeState.cancel -> dropTurn), and
  // the live conversation does not open the microphone again by itself.
  const bubble = read('eye-bubble.js')
  assert.match(bubble, /b\.disabled = !writing && !\$\('more'\)\.value\.trim\(\);/)
  assert.match(bubble, /b\.innerHTML = writing \? ICON\.stop : ICON\.send;/)
  assert.match(bubble, /\$\('push'\)\.onclick = \(\) => \(writing \? stopTurn\(\) : more\(\)\);/)
  assert.match(bubble, /async function stopTurn\(\) \{\s+if \(!writing\) return;\s+talking = false;/)
  const eye = read('eye.js')
  assert.match(eye, /ipcMain\.handle\('eye:stop'[\s\S]{0,300}\['thinking', 'capturing'\]\.includes\(eyeState\.state\)[\s\S]{0,80}eyeState\.cancel\(\);/)
  assert.match(read('preload-eye.js'), /stop: \(\) => ipcRenderer\.invoke\('eye:stop'\)/)
  assert.match(eye, /stop: 'eye\.stop'/)
})

test('the settings scroll once the bubble is at its cap', () => {
  // The card is held
  // to the window; the settings scroll inside it, and an open list is brought into sight.
  const css = read('eye-bubble.css')
  assert.match(css, /#settings \{[^}]*overflow-y: auto;/)
  assert.match(css, /#keys \{[^}]*overflow-y: auto;/)
  assert.match(read('eye-bubble.js'), /list\.scrollIntoView\(\{ block: 'nearest' \}\)/)
})

test('a deaf recognition is told to the bubble', () => {
  // The ear opened a new recognition by itself (ear.py) and words of their were lost: the user is told to say
  // them again -- only while the microphone is open.
  assert.match(read('eye.js'), /ev\.type === 'eye-unheard' && eyeState\.state === 'listening' && bubble\) bubble\.webContents\.send\('eye:unheard'\)/)
  assert.match(read('eye-bubble.js'), /api\.onUnheard\(\(\) => \{ if \(hearing\) fail\(W\.unheard\); \}\);/)
})
