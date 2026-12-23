// The eye.
//
// A ball floats over their programs. The user picks a window
// or a screen once; that stores a source id and takes no picture. When the user asks -- the ball, or the
// shortcut, then their words and Send -- ONE picture of that source is taken at that moment, in
// memory, and goes with their words to the minion the user picked. Nothing streams, nothing is taken while
// the user is idle, nothing is written to disk.
//
// Where each rule lives:
// * no picture before the user acts: the only capture is armed by `eye:arm`, which the bubble calls when
// the minion answered one of their messages by asking to look -- never on its own.
// * the picture IS the source: getDisplayMedia answered with exactly the stored source, native
// pixels, one frame, track stopped. The picker's thumbnails are the only other capture, and they
// are what the user opened the picker to see.
// * a source that is gone fails safe: the picker opens again; the eye never widens to the screen.
// * our own windows stay out of the picture: content protection (Windows: exclude from capture).
// * the picture goes to the panel with the panel's own token, from this process only -- the bubble
// page never holds the token (eye.py and /api/eye check it again).
//
// The eye's windows live in a session of their own ('eye'), so the display-media handler below
// answers the bubble and nothing else -- never a panel page.
const path = require('path');
const fs = require('fs');
const http = require('http');
const { BrowserWindow, desktopCapturer, globalShortcut, ipcMain, screen, session } = require('electron');
const scheme = require('./eye-scheme');
const { makeEyeState, ENDS } = require('./eye-state');
const { makeMarks, handleOf } = require('./eye-marks');
const { pickRegion } = require('./eye-region');

// The ball's window, and the ball in it (ui/glass.js, the panel's own): the window is larger so the
// ball's bounce is not cut at its edges, and only the ball takes the mouse (eye:solid).
const BALL = 96;
const BALL_D = 52;
const BUBBLE = { width: 380, height: 300 };
// The conversation grows the bubble up to MAX, then scrolls inside it (eye:fit): at one
// fixed size the ask box filled the window.
const BUBBLE_MIN = 180;
const BUBBLE_MAX = 560;
// Not final: the shortcuts are still to be tested against other programs' keys, and
// can be changed. Ctrl+Alt is AltGr on German keyboards (AltGr+E is the euro sign), so no
// Ctrl+Alt letter. settings.json `eye.shortcut` overrides it.
const DEFAULT_SHORTCUT = 'Ctrl+Shift+F12';
// The live conversation, bubble or not. Two keys under one hand: Alt and the key under Escape -- taken
// by nothing in Windows, Office or AutoCAD. `eye.live_shortcut` overrides it.
const DEFAULT_LIVE_SHORTCUT = 'Alt+`';
// One part of the screen, once: the same key with Shift.
// `eye.snip_shortcut` overrides it.
const DEFAULT_SNIP_SHORTCUT = 'Alt+Shift+`';
const POLL_MS = 300;       // the answer is shown as it is written, so it is read often
const VOICE_WAIT_MS = 120_000;  // the longest the live conversation waits for an answer to be said (123)
const POLL_LIMIT_MS = 5 * 60 * 1000;

// The eye's words come from the panel's own books (ui/lang/<code>.js, keys `eye.*`), in the
// language of settings.json `ui.language` -- read the way i18n.py reads them: one object literal.
// A key the language lacks is said in English, like everywhere else in the panel.
const KEYS = { ask: 'eye.ask', send: 'eye.send', stop: 'eye.stop', unheard: 'eye.unheard', pick: 'eye.pick', none: 'eye.none', close: 'eye.close', minimize: 'eye.minimize',
  thinking: 'eye.thinking', gone: 'eye.gone', choose: 'eye.choose', noLook: 'eye.no-look',
  remind: 'eye.remind-choose',
  settings: 'eye.settings', back: 'eye.back', sMinion: 'eye.settings.minion', sView: 'eye.settings.view',
  sViewLast: 'eye.settings.view-last', sViewAll: 'eye.settings.view-all', sLevel: 'eye.settings.level',
  sSee: 'eye.settings.see', sSeeNone: 'eye.settings.see-none', sSeeChange: 'eye.settings.see-change',
  sTalks: 'eye.settings.talks', sMarks: 'eye.settings.marks',
  steps: 'eye.marks.steps', stepsHint: 'eye.marks.steps-hint', ball: 'eye.marks.ball',
  ballHint: 'eye.marks.ball-hint', light: 'eye.marks.light', lightHint: 'eye.marks.light-hint',
  region: 'eye.region', regionHint: 'eye.region.hint',
  snipHint: 'eye.snip.hint', snip: 'eye.snip', snipDrop: 'eye.snip.drop',
  sKeys: 'eye.settings.keys', keyOpen: 'eye.keys.open', keyLive: 'eye.keys.live', keySnip: 'eye.keys.snip',
  keyTaken: 'eye.keys.taken',
  noPanel: 'eye.no-panel', failed: 'eye.failed', copy: 'eye.copy', follow: 'eye.follow',
  looking: 'eye.looking', fresh: 'eye.new', viewAll: 'eye.view-all', viewLast: 'eye.view-last',
  listen: 'eye.listen', listening: 'eye.listening', heardNothing: 'eye.heard-nothing',
  talks: 'eye.talks', noTalks: 'eye.no-talks', ended: 'eye.ended', untitled: 'eye.untitled',
  level: 'eye.level', direct: 'eye.level.direct', directHint: 'eye.level.direct-hint', medium: 'eye.level.medium',
  mediumHint: 'eye.level.medium-hint', deep: 'eye.level.deep', deepHint: 'eye.level.deep-hint',
  marksMoved: 'eye.marks.moved', marksGone: 'eye.marks.gone', marksOld: 'eye.marks.old' };
const LEVELS = ['direct', 'medium', 'deep'];   // how hard the eye thinks: their choice, direct first
// How the marks look: numbered steps in red first, the ball and the light as choices.
const POINTERS = ['steps', 'ball', 'light'];
// Why the marks were not drawn (eye-marks.js `show`) -> the line under the answer. No marks, or
// a turn cancelled, says nothing.
const LOST = { moved: 'marksMoved', another: 'marksMoved', size: 'marksMoved', shape: 'marksMoved',
  'off-screen': 'marksMoved', gone: 'marksGone', old: 'marksOld', picture: 'marksOld', unknown: 'marksOld' };

function book(root, code) {
  if (!/^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$/.test(code)) return {};
  try {
    const text = fs.readFileSync(path.join(root, 'ui', 'lang', `${code}.js`), 'utf8');
    return JSON.parse(text.slice(text.indexOf('{'), text.lastIndexOf('}') + 1).replace(/,\s*}$/, '}'));
  } catch { return {}; }
}

function wordsFor(root, code) {
  const english = book(root, 'en');
  const own = code === 'en' ? english : book(root, code);
  const words = { dir: own['language.dir'] === 'rtl' ? 'rtl' : 'ltr', lang: own['language.dir'] ? code : 'en' };
  for (const [name, key] of Object.entries(KEYS)) words[name] = own[key] || english[key] || '';
  return words;
}

function readSettings(root) {
  try { return JSON.parse(fs.readFileSync(path.join(root, 'settings.json'), 'utf8')); } catch { return {}; }
}

// The panel, from its address file: origin and token. The token never leaves this process.
function panelOf(url) {
  if (!url) return null;
  try {
    const u = new URL(url);
    const token = new URLSearchParams(u.hash.replace(/^#/, '')).get('t');
    return token ? { origin: u.origin, token } : null;
  } catch { return null; }
}

function call(panel, method, route, body) {
  return new Promise((done) => {
    const data = body ? Buffer.from(JSON.stringify(body)) : null;
    const u = new URL(route, panel.origin);
    const req = http.request(u, {
      method, timeout: 20000,
      headers: {
        'X-Minion-Token': panel.token, Origin: panel.origin, Accept: 'application/json',
        ...(data ? { 'Content-Type': 'application/json', 'Content-Length': data.length } : {}),
      },
    }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => {
        let json = null;
        try { json = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { /* not ours to show */ }
        done({ status: res.statusCode, json });
      });
    });
    req.on('timeout', () => { req.destroy(); done({ status: 0, json: null }); });
    req.on('error', () => done({ status: 0, json: null }));
    if (data) req.write(data);
    req.end();
  });
}

// The eye's conversation lives HERE, in the main process, not in the bubble's page: ✕, Escape and a press outside only
// hide the bubble, and the ball brings the same conversation back. It ends with "new conversation", or
// when the program starts again: the first question of a run starts a new one.
// The panel keeps the words (eye_talks.py); this is the copy the bubble draws from. Words only --
// never a picture.
function talkFrom(view, minion) {
  if (!view || !view.id) return null;
  return { id: String(view.id), minion, entries: (view.notes || []).map((n) => ({
    who: n.who === 'you' ? 'you' : 'them', text: String(n.text || ''), looked: !!n.looked })) };
}

function start({ root, settingsDir = root, panelUrl, wake, onProbe }) {
  const settings = readSettings(settingsDir);
  const words = wordsFor(root, String((settings.ui && settings.ui.language) || 'en'));
  const lang = words.lang;
  const eyeSession = session.fromPartition('eye');
  // view: the last answer only (as it was first) or the whole conversation -- their choice, for this run.
  // pending: their message while its answer is on the way (into talk with the answer, or dropped).
  const state = { source: null, minion: null, busy: false, talk: null, view: 'last', level: 'direct', pending: null,
    pointer: POINTERS.includes(settings.eye && settings.eye.pointer_style) ? settings.eye.pointer_style : 'steps' };
  // The minions this run has talked to. One that is not in here has no conversation yet: the one the
  // panel still has open is from before the program started, and the first question ends it.
  const begun = new Set();
  let height = BUBBLE.height;
  let chosenSource = null; // the source object for the one pending getDisplayMedia, set by eye:send

  // The one display-media answer this session gives: the source stored for the capture in flight,
  // to the bubble, once. Anything else is refused.
  const isBubble = (frame) => {
    const main = bubble && bubble.webContents.mainFrame;
    return !!frame && !!main && frame.processId === main.processId && frame.routingId === main.routingId;
  };
  eyeSession.setDisplayMediaRequestHandler((request, callback) => {
    const source = chosenSource;
    chosenSource = null;
    state.asked = (state.asked || 0) + 1;              // how many times a picture was asked for
    if (!source || !isBubble(request.frame)) return callback({});
    callback({ video: source });
  });
  // Screen capture, for the bubble only -- and even then it gets nothing unless a capture is armed
  // (the handler above). Everything else any eye page might ask for is refused.
  // Measured (Electron 44): getDisplayMedia asks for 'media' with no media types -- not
  // 'display-capture'. A camera or microphone asks for 'media' WITH 'video'/'audio'; those stay refused.
  const mayCapture = (wc, permission, details) => {
    if (!bubble || wc !== bubble.webContents) return false;
    if (permission === 'display-capture') return true;
    const kinds = [...((details && details.mediaTypes) || []), ...(details && details.mediaType ? [details.mediaType] : [])];
    return permission === 'media' && !kinds.includes('audio') && !kinds.includes('video');
  };
  const heard = (kind, wc, permission, details) => {
    if (!state.permissions) return;                  // the probe's log; off otherwise
    state.permissions.push({ kind, permission, bubble: !!bubble && wc === bubble.webContents,
      media: details && (details.mediaTypes || details.mediaType), answer: mayCapture(wc, permission, details) });
  };
  eyeSession.setPermissionRequestHandler((wc, permission, done, details) => {
    heard('request', wc, permission, details);
    done(mayCapture(wc, permission, details));
  });
  eyeSession.setPermissionCheckHandler((wc, permission, _origin, details) => {
    heard('check', wc, permission, details);
    return mayCapture(wc, permission, details);
  });

  const common = {
    frame: false, transparent: true, resizable: false, alwaysOnTop: true, skipTaskbar: true,
    show: false, hasShadow: false, backgroundColor: '#00000000',
    webPreferences: {
      preload: path.join(__dirname, 'preload-eye.js'), partition: 'eye',
      contextIsolation: true, nodeIntegration: false, sandbox: true,
      // the live conversation's tick may sound after the keyboard's key, with no press in the window
      autoplayPolicy: 'no-user-gesture-required',
    },
  };
  const work = screen.getPrimaryDisplay().workArea;
  const ball = new BrowserWindow({ ...common, width: BALL, height: BALL, focusable: false,
    x: work.x + work.width - BALL - 8, y: work.y + Math.round(work.height * 0.4) });
  ball.setAlwaysOnTop(true, 'pop-up-menu');
  ball.setContentProtection(true);
  // The corners are not the ball: the mouse goes through to the program underneath until the page
  // says it is over the ball (forward: the page still hears it move, to know when that is).
  ball.setIgnoreMouseEvents(true, { forward: true });
  scheme.serve(eyeSession, root);
  ball.loadURL(scheme.ballUrl());
  ball.webContents.once('did-finish-load', () => ball.webContents.send('eye:size', BALL_D));
  ball.once('ready-to-show', () => ball.showInactive());
  ipcMain.on('eye:solid', (e, on) => {
    if (e.sender === ball.webContents) ball.setIgnoreMouseEvents(!on, { forward: true });
  });
  // What the ball was last told (mood · mic · level), for the probe to read -- numbers and a word only.
  state.ball = {};
  const toBall = (channel, value) => {
    state.ball[channel.slice(4)] = value;
    if (!ball.isDestroyed()) ball.webContents.send(channel, value);
  };
  // The ball's mood, from the eye's one state (eye-state.js) and its voice: it listens while the
  // microphone is open, thinks while an answer is on its way, speaks while that answer is being said
  // -- the panel's ball's moods, both at once when it thinks and speaks. Idle otherwise, while a
  // picture is taken too, as it was. The voice outlives the turn: the answer is whole before it is said.
  let speaking = false;
  // The user went on talking while it thought (hub._eye_thinking_on): the turn stopped and the panel takes what
  // the user adds -- the ball listens then too, with their loudness. From eye-more-start to eye-more.
  let adding = false;
  function paintMood() {
    const s = eyeState.state;
    const doing = adding ? 'listening' : (s === 'thinking' || s === 'listening' || s === 'capturing' || ENDS.includes(s) ? s : 'idle');
    toBall('eye:mood', speaking ? (doing === 'thinking' ? 'thinking_speaking' : 'speaking') : doing);
    if (doing !== 'thinking') toBall('eye:kind', '');
    if (!speaking) toBall('eye:level', 0);
    if (doing !== 'listening') toBall('eye:mic', 0);
  }
  // The panel's task of the turn in flight, while it may still be running there. A turn that ends
  // here any other way than answered -- cancelled, failed, its window gone -- ends there too:
  // otherwise Stop or a new question ends only the waiting here and leaves the engine writing
  // an answer nobody would read. The panel stops that turn alone, and ignores one already over.
  let turnTask = null;
  function dropTurn() {
    const was = turnTask;
    turnTask = null;
    const panel = was && panelOf(panelUrl());
    if (panel) call(panel, 'POST', '/api/eye-talk', { minion: was.minion, act: 'cancel', task: was.id });
  }
  const eyeState = makeEyeState({ onChange: (s) => { paintMood(); if (ENDS.includes(s)) dropTurn(); } });

  // The marks on their screen (eye-marks.js). Where a window is, only the panel can say (winrect.py).
  async function whereIs(handle) {
    const panel = panelOf(panelUrl());
    if (!panel || !state.minion) return null;
    const got = await call(panel, 'POST', '/api/eye-talk', { minion: state.minion.id, act: 'where', window: handle });
    const r = got.status === 200 && got.json && got.json.rect;
    const box = (b) => (b && [b.x, b.y, b.w, b.h].every(Number.isFinite) ? { x: b.x, y: b.y, w: b.w, h: b.h } : null);
    const frame = box(r);
    // `life` too: the owner's fingerprint (winrect.py) is what eye-marks.js asks before it draws -- left
    // out here, no window was ever the same and nothing was drawn (the live probe).
    const life = typeof r?.life === 'string' && /^[0-9a-f]{16}$/.test(r.life) ? r.life : undefined;
    return frame ? { ...frame, client: box(r.client), life } : null;
  }
  let pressCalls = Promise.resolve();
  // A display added, taken away, moved or scaled: marks drawn for the old arrangement go.
  // (Only its place or its scale: a taskbar that hides changes the work area, and moves nothing marked.)
  screen.on('display-added', () => marks.clear('display'));
  screen.on('display-removed', () => marks.clear('display'));
  screen.on('display-metrics-changed', (_e, _d, changed) => {
    if ((changed || []).some((c) => c === 'bounds' || c === 'scaleFactor' || c === 'rotation')) marks.clear('display');
  });
  const marks = makeMarks({ root, lang, where: whereIs, style: () => state.pointer,
    // One after the other: an old light's must not arrive after a new light's.
    watchPress: (on) => {
      if (state.noPressWatch) return;               // the probe's pictures of the light, only
      pressCalls = pressCalls.then(() => {
        const panel = panelOf(panelUrl());
        if (panel && state.minion) return call(panel, 'POST', '/api/eye-talk', { minion: state.minion.id, act: on ? 'watch-press' : 'unwatch-press' });
        return null;
      }).catch(() => null);
    } });
  // What the one capture in flight is of (eye:arm), and the picture that came of it (eye:picture): the
  // marks of an answer are drawn over this picture's place, and no other.
  let armed = null;

  let bubble = new BrowserWindow({ ...common, width: BUBBLE.width, height: BUBBLE.height });
  bubble.setAlwaysOnTop(true, 'pop-up-menu');
  bubble.setContentProtection(true);
  bubble.loadFile(path.join(__dirname, 'eye-bubble.html'), { query: { lang } });
  bubble.on('closed', () => { bubble = null; });
  // A press anywhere outside hides it. The ball is not
  // focusable, so pressing it does not count as outside -- it toggles instead. The capture shows no
  // picker of its own (the display-media handler answers), so taking a picture does not hide it.
  // A press outside only hides it: the live conversation goes on under a hidden bubble, the way
  // one started from the keyboard does, and the ball shows it listening.
  bubble.on('blur', () => { if (bubble && bubble.isVisible()) bubble.hide(); });
  // Hidden by them with ✕ or Escape: the microphone closes and the live conversation ends --
  // told to the bubble now, so an answer's voice ending later does not open the microphone under a
  // hidden bubble. One started from the keyboard goes on until the key is pressed again.
  function hidden() {
    bubble.hide();
    bubble.webContents.send('eye:live-off');
    closeMic();
  }

  // Beside the ball -- the ball, not its window -- on whichever side has room, on the ball's own display.
  // The size is stated every time: on a scaled display a size read back and set again drifts.
  function placeBubble() {
    const b = ball.getBounds();
    const area = screen.getDisplayMatching(b).workArea;
    const cx = b.x + b.width / 2;
    const cy = b.y + b.height / 2;
    let x = Math.round(cx - BALL_D / 2 - 10 - BUBBLE.width);
    if (x < area.x) x = Math.round(cx + BALL_D / 2 + 10);
    const y = Math.round(Math.min(Math.max(area.y, cy - BALL_D / 2 - 20), area.y + area.height - height));
    bubble.setBounds({ x, y, width: BUBBLE.width, height });
  }

  const say = (kind, data = {}) => { if (bubble) bubble.webContents.send('eye:state', { kind, ...data }); };

  // The panel's live events, for what happens while it happens: their loudness and their words while the eye's
  // microphone is open, and the voice's loudness while the eye's own answer is said. One stream, from
  // this process with the panel's token, opened again when it drops. Nothing of it is kept.
  let events = null;
  function heardEvent(ev) {
    if (ev.minion && ev.minion !== state.minion?.id) return;
    if (ev.talk && ev.talk !== state.talk?.id) return;
    if (ev.type === 'eye-tool') {
      if (turnTask && ev.minion === turnTask.minion && String(ev.task) === turnTask.id) toBall('eye:kind', String(ev.tool || ''));
      return;
    }
    if (ev.type === 'eye-mic' && eyeState.state === 'listening') toBall('eye:mic', Number(ev.value) || 0);
    else if (ev.type === 'eye-saying' && eyeState.state === 'listening' && bubble) {
      bubble.webContents.send('eye:heard', String(ev.text || ''));
    } else if (ev.type === 'eye-voice') { speaking = !!ev.speaking; paintMood(); }
    else if (ev.type === 'level' && speaking) toBall('eye:level', Number(ev.value) || 0);
    // The live conversation: the user finished saying something -- the bubble sends
    // it; and an answer's voice is over -- the bubble may open the microphone again.
    else if (ev.type === 'eye-quiet' && eyeState.state === 'listening' && bubble) bubble.webContents.send('eye:quiet');
    // The user talked and no word came back; the ear opened a new recognition by itself (ear.py refresh).
    else if (ev.type === 'eye-unheard' && eyeState.state === 'listening' && bubble) bubble.webContents.send('eye:unheard');
    else if (ev.type === 'eye-idle' && eyeState.state === 'listening' && bubble) bubble.webContents.send('eye:idle', typeof ev.said === 'string' ? ev.said : '');
    else if (ev.type === 'eye-voice-over' && ev.task) voiceOver(String(ev.task));
    // The user talked over the answer with a sentence of their (barge.py): it goes to the minion, the way
    // their words go after a quiet. The panel sends this before the voice stops.
    else if (ev.type === 'eye-barged' && bubble) bubble.webContents.send('eye:barged', String(ev.text || ''));
    // The user went on talking while it thought (hub._eye_thinking_on): the turn stopped, and then what the user
    // added -- the bubble sends both as one message.
    else if (ev.type === 'eye-more-start') {
      adding = true;
      paintMood();
      if (bubble) bubble.webContents.send('eye:more-start');
    } else if (ev.type === 'eye-more-mic' && adding) toBall('eye:mic', Number(ev.value) || 0);
    else if (ev.type === 'eye-more') {
      adding = false;
      paintMood();
      if (bubble) bubble.webContents.send('eye:more', String(ev.text || ''));
    }
    // The user pressed somewhere while the light was on (presses.py): every effect goes.
    else if (ev.type === 'eye-pressed') marks.clear('pressed');
    else if (ev.type === 'eye-barge' && state.barges) state.barges.push(String(ev.verdict || ''));   // the probe's
  }

  // The answers whose voice has finished, and who waits for one (eye:said). A few are enough: the
  // bubble asks about the answer it has just been given.
  const voicesOver = [];
  const overWaiting = new Map();
  function voiceOver(task) {
    voicesOver.push(task);
    if (voicesOver.length > 20) voicesOver.shift();
    for (const done of overWaiting.get(task) || []) done(true);
    overWaiting.delete(task);
  }
  function followPanel() {
    if (events || ball.isDestroyed()) return;
    const panel = panelOf(panelUrl());
    if (!panel) { setTimeout(followPanel, 2000); return; }
    const req = http.get(new URL('/api/events', panel.origin), {
      headers: { 'X-Minion-Token': panel.token, Origin: panel.origin, Accept: 'text/event-stream' },
    }, (res) => {
      if (res.statusCode !== 200) { res.resume(); return; }
      res.setEncoding('utf8');
      let buf = '';
      res.on('data', (chunk) => {
        buf += chunk;
        let at;
        while ((at = buf.indexOf('\n\n')) >= 0) {
          const block = buf.slice(0, at);
          buf = buf.slice(at + 2);
          for (const line of block.split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try { heardEvent(JSON.parse(line.slice(6))); } catch { /* not an event of ours */ }
          }
        }
      });
    });
    events = req;
    const again = () => {
      if (events !== req) return;
      events = null;
      if (speaking) { speaking = false; paintMood(); }
      setTimeout(followPanel, 2000);
    };
    req.on('error', again);
    req.on('close', again);
  }
  followPanel();

  async function minions() {
    const panel = panelOf(panelUrl());
    if (!panel) return null;
    const got = await call(panel, 'GET', '/api/minions');
    const list = (got.json && (got.json.minions || got.json)) || [];
    // Name, id, colour and the engine's name: nothing else of the minion (no folder) reaches the eye.
    // An empty driver is the default engine, Claude (bridge.Minion).
    return Array.isArray(list) ? list.map((m) => ({ id: String(m.id), name: String(m.name || m.id),
      color: /^#[0-9a-f]{6}$/i.test(m.color || '') ? m.color : '#888888',
      engine: String(m.driver || 'claude') })) : [];
  }

  // A panel that is not up yet is woken once and given a few seconds.
  async function reachPanel() {
    let panel = panelOf(panelUrl());
    if (panel && (await call(panel, 'GET', '/api/minions')).status === 200) return panel;
    if (wake) wake();
    for (let i = 0; i < 16; i += 1) {
      await new Promise((r) => setTimeout(r, 500));
      panel = panelOf(panelUrl());
      if (panel && (await call(panel, 'GET', '/api/minions')).status === 200) return panel;
    }
    return null;
  }

  // The minion's open eye conversation, as the panel keeps it -- the one the bubble comes back to.
  // Asked every time the bubble opens: it may have changed on the panel meanwhile.
  async function loadTalk(panel) {
    if (!panel || !state.minion || !begun.has(state.minion.id)) { state.talk = null; return; }
    const got = await call(panel, 'GET', `/api/eye-talks?minion=${encodeURIComponent(state.minion.id)}&open=1`);
    if (got.status !== 200) return;                  // the panel did not answer: keep what we have
    const open = talkFrom(got.json && got.json.talk, state.minion.id);
    if (!(open && state.talk && open.id === state.talk.id && state.talk.minion === state.minion.id)) state.talk = open;
  }

  // The engine for the next question starts while the user says it. Not waited for: a panel that cannot warm answers the question cold.
  function warmEngine(panel) {
    if (panel && state.minion) call(panel, 'POST', '/api/eye-talk', { minion: state.minion.id, act: 'warm', level: state.level });
  }

  const talkView = () => state.talk && { id: state.talk.id, entries: state.talk.entries };

  // The bubble made ready -- minion, conversation, words -- shown or not.
  async function prepare(mode) {
    const panel = await reachPanel();
    const list = panel ? await minions() : null;
    if (list && list.length && !(state.minion && list.some((m) => m.id === state.minion.id))) state.minion = list[0];
    if (panel) await loadTalk(panel);
    warmEngine(panel);
    const talking = !!(state.talk && state.talk.entries.length);
    // Words first: the picker is not the way in any more -- only a minion to talk to is needed.
    say('open', { mode: talking && mode === 'ask' ? 'chat' : (state.minion ? mode : 'pick'), words,
      minions: list || [], minion: state.minion, talk: talkView(), view: state.view, level: state.level, pointer: state.pointer,
      hearing: eyeState.state === 'listening', keys: keysView(),
      source: state.source && { id: state.source.id, name: state.source.name }, panel: !!list });
    if (state.minion) ball.webContents.send('eye:minion', state.minion.color);
    return !!list;
  }

  async function open(mode) {
    if (!bubble) return;
    fromTaskbar();                                   // a key pressed while it sits on the taskbar
    placeBubble();
    await prepare(mode);
    bubble.show();
    bubble.focus();
  }

  // The live conversation from the keyboard: the key starts it with the bubble
  // left as it is -- hidden stays hidden, the ball shows it listening -- and the key again ends it.
  let preparedOnce = false;
  async function liveKey() {
    if (!bubble) return;
    fromTaskbar();                                   // the ball shows it listening, so it is back
    if (!bubble.isVisible() && !preparedOnce) {
      if (!(await prepare('ask'))) { open('ask'); return; }   // no panel: the bubble says so
      preparedOnce = true;
    }
    bubble.webContents.send('eye:live');
  }

  // One part of the screen, once (snip): the user drags it, that part is taken now and goes with their next
  // message -- typed or said, the live conversation too -- and nothing more is watched after it.
  // What the eye looks at when the minion asks (state.source) is not touched. Esc: nothing.
  let snipping = false;
  let snipped = null;                                // where the picture the bubble holds was taken

  // The keys, for the settings' list:
  // what each does, its keys, and whether Windows gave them to us (another program may hold them).
  const keysView = () => [
    { what: 'open', keys: shortcut, taken: shortcutTaken },
    { what: 'live', keys: liveShortcut, taken: liveTaken },
    { what: 'snip', keys: snipShortcut, taken: snipTaken }];
  async function snipKey() {
    if (!bubble || snipping || chosenSource || eyeState.state === 'capturing') return;
    snipping = true;
    let handed = false;
    try {
      const r = await pickRegion({ words: { hint: words.snipHint }, lang });
      if (!bubble || bubble.isDestroyed()) return;
      if (!bubble.isVisible()) {
        if (!preparedOnce && !(await prepare('ask'))) { open('ask'); return; }
        preparedOnce = true;
      }
      fromTaskbar();
      placeBubble();
      bubble.show();
      if (!r) return;
      const all = await desktopCapturer.getSources({ types: ['screen'], thumbnailSize: { width: 0, height: 0 } });
      const shown = screen.getAllDisplays().find((d) => String(d.id) === r.display);
      const source = shown && all.find((s) => String(s.display_id) === r.display);
      if (!source) return;
      if (chosenSource || eyeState.state === 'capturing') return;
      chosenSource = source;                         // the display-media handler answers with it
      snipped = { kind: 'region', display: r.display, region: r };
      const b = shown.bounds;
      handed = true;
      bubble.webContents.send('eye:snip', { x: r.x / b.width, y: r.y / b.height, w: r.w / b.width, h: r.h / b.height });
    } finally {
      if (!handed) snipping = false;
    }
  }

  // The snip owns the capture source until its grab finished or failed, not just until
  // its key handler returned. A look cannot replace it while getDisplayMedia is pending.
  ipcMain.on('eye:snip-done', (e) => {
    if (!bubble || e.sender !== bubble.webContents) return;
    snipping = false;
    chosenSource = null;
  });

  function toggle() {
    if (bubble && bubble.isVisible()) { bubble.hide(); return; }
    open('ask');
  }

  ipcMain.on('eye:ball', (e, what) => {
    if (e.sender !== ball.webContents) return;
    if (what === 'click' && docked) { undock(); return; }
    if (what === 'click') toggle();
    if (what === 'menu' && !docked) open('pick');
    if (what === 'drop') maybeDock();
  });
  // The ball keeps its own position and size. Measured on
  // their display (scale 1.125): getPosition + setPosition grew a 56 px window to 310 x 310 in 200
  // moves -- every round trip through the scaled size adds a pixel. setBounds with the size stated
  // each time held it at 57.
  let ballAt = { x: ball.getBounds().x, y: ball.getBounds().y };
  const putBall = () => ball.setBounds({ x: Math.round(ballAt.x), y: Math.round(ballAt.y), width: BALL, height: BALL });
  putBall();                                                    // made at 61 on that display, not 56
  ipcMain.on('eye:ball-move', (e, dx, dy) => {
    if (e.sender !== ball.webContents) return;
    // Tucked at an edge it slides along that edge only.
    ballAt = { x: ballAt.x + (docked ? 0 : Number(dx) || 0), y: ballAt.y + (Number(dy) || 0) };
    putBall();
    if (bubble && bubble.isVisible()) placeBubble();
  });

  // Tucked at an edge: dropped with the ball touching the left or right edge of its display, the ball
  // goes and a small arrow stays flush with that edge; a press on the arrow brings the ball back beside
  // the edge, at the arrow's height. A drag on the arrow slides it up and down. Hiding the bubble here
  // is a press outside, not ✕: a live conversation goes on, and the arrow shows it listening.
  const EDGE = 4;          // how near the edge the ball's own rim must be dropped
  let docked = null;       // 'left' | 'right'
  const areaOf = () => screen.getDisplayMatching(ball.getBounds()).workArea;
  const inArea = (area) => Math.min(Math.max(ballAt.y, area.y), area.y + area.height - BALL);
  function maybeDock() {
    if (docked) return;
    const display = screen.getDisplayMatching(ball.getBounds());
    const area = display.workArea;
    const cx = ballAt.x + BALL / 2;
    const cy = ballAt.y + BALL / 2;
    const side = cx - BALL_D / 2 <= area.x + EDGE ? 'left'
      : cx + BALL_D / 2 >= area.x + area.width - EDGE ? 'right' : null;
    if (!side) return;
    // Only the outer edge: with another screen beyond this one, the ball is on its way there.
    const b = display.bounds;
    const past = side === 'left' ? b.x - 1 : b.x + b.width;
    const beyond = screen.getAllDisplays().some((d) => d.id !== display.id && past >= d.bounds.x
      && past < d.bounds.x + d.bounds.width && cy >= d.bounds.y && cy < d.bounds.y + d.bounds.height);
    if (beyond) return;
    docked = side;
    if (bubble && bubble.isVisible()) bubble.hide();
    // Where the window really is: Windows holds it at the screen's edge while the drag's sum runs on.
    const was = ball.getBounds().x;
    ballAt = { x: side === 'left' ? area.x : area.x + area.width - BALL, y: inArea(area) };
    // Told first, with how far the window moves: the page holds the ball where it was, then slides
    // it out past the edge.
    toBall('eye:dock', { side, shift: was - ballAt.x });
    putBall();
  }
  function undock() {
    if (!docked) return;
    const area = areaOf();
    ballAt = { x: docked === 'left' ? area.x + 8 : area.x + area.width - BALL - 8, y: inArea(area) };
    docked = null;
    putBall();
    toBall('eye:dock', { side: '', gap: 8 });         // it comes out from the edge, 8 px beyond the window
  }

  // To the taskbar (same request). The ball is not focusable, and a
  // window that is not focusable is never on the taskbar (Electron, Windows), so the ball hides and a
  // stand-in takes its place there: shown minimized only, under an id of its own so it is a button of
  // its own and not grouped with the panel's. Restoring the stand-in -- a press on it -- brings the
  // ball back where it was, and the stand-in goes. Like ✕, it ends the live conversation.
  // Closing the stand-in -- or the program quitting with it on the taskbar -- can reach a ball
  // already destroyed, which is a main-process error. So nothing here touches a
  // destroyed window, only our own handlers are removed (removeAllListeners took Electron's too), and
  // anything that fails puts the ball back instead of taking the program down. Restore only, not focus:
  // a press on a taskbar button restores, and Windows may hand focus to it when the bubble hides.
  let standIn = null;
  // Away and back are animated by the page: it shrinks and fades, then the window hides (AWAY_MS);
  // shown again, it grows back on its springs.
  const AWAY_MS = 260;
  let awayTimer = null;
  const showBall = () => {
    if (ball.isDestroyed()) return;
    clearTimeout(awayTimer);
    putBall();
    ball.showInactive();
    toBall('eye:away', false);
  };
  const back = () => fromTaskbar();
  function toTaskbar() {
    if (standIn || ball.isDestroyed()) return;
    try {
      if (bubble && bubble.isVisible()) hidden();
      const icon = path.join(root, 'assets', 'groo.ico');
      standIn = new BrowserWindow({ width: 200, height: 40, show: false, frame: false, skipTaskbar: false,
        minimizable: true, resizable: false, title: (state.minion && state.minion.name) || 'Eye',
        ...(fs.existsSync(icon) ? { icon } : {}), backgroundColor: '#000000',
        webPreferences: { partition: 'eye', contextIsolation: true, nodeIntegration: false, sandbox: true } });
      if (process.platform === 'win32' && fs.existsSync(icon)) standIn.setAppDetails({ appId: 'minions.eye', appIconPath: icon });
      standIn.on('restore', back);
      standIn.on('closed', back);
      standIn.minimize();                            // its button is there while the ball shrinks
      toBall('eye:away', true);
      clearTimeout(awayTimer);
      awayTimer = setTimeout(() => { if (standIn && !ball.isDestroyed()) ball.hide(); }, AWAY_MS);
    } catch {
      fromTaskbar();
      showBall();
    }
  }
  function fromTaskbar() {
    if (!standIn) return;
    const s = standIn;
    standIn = null;
    if (!s.isDestroyed()) {
      s.off('restore', back);
      s.off('closed', back);
      s.hide();
      setImmediate(() => { if (!s.isDestroyed()) s.destroy(); });   // not inside its own restore event
    }
    showBall();
  }
  ipcMain.on('eye:minimize', (e) => {
    if (bubble && e.sender === bubble.webContents) toTaskbar();
  });

  // The picker: the sources, with thumbnails, because the user opened it to see them.
  ipcMain.handle('eye:sources', async (e) => {
    if (!bubble || e.sender !== bubble.webContents) return [];
    const got = await desktopCapturer.getSources({ types: ['window', 'screen'], thumbnailSize: { width: 240, height: 150 } });
    const ours = new Set([ball, bubble].map((w) => w.getMediaSourceId()).concat(marks.mediaId() || []));
    return got.filter((s) => !ours.has(s.id)).map((s) => ({
      id: s.id, name: s.name, screen: s.id.startsWith('screen:'), thumb: s.thumbnail.toDataURL(),
    }));
  });
  ipcMain.handle('eye:choose', async (e, pick) => {
    if (!bubble || e.sender !== bubble.webContents || !pick) return null;
    if (pick.source && !String(pick.source.id).startsWith('region:')) {
      state.source = { id: String(pick.source.id), name: String(pick.source.name || '') };
    }
    if (pick.minion) {
      // Another minion: an answer still coming from the one before is not this conversation's, and
      // words said to it are not for this one.
      if (!state.minion || state.minion.id !== String(pick.minion.id)) { await closeMic(); eyeState.cancel(); }
      if (!state.minion || state.minion.id !== String(pick.minion.id)) { marks.clear('minion'); state.lookedAt = null; }
      state.minion = { id: String(pick.minion.id), name: String(pick.minion.name || ''),
        color: String(pick.minion.color || '#888888'), engine: String(pick.minion.engine || '') };
      if (state.talk && state.talk.minion !== state.minion.id) state.talk = null;
      await loadTalk(panelOf(panelUrl()));
      warmEngine(panelOf(panelUrl()));
    }
    if (state.minion) ball.webContents.send('eye:minion', state.minion.color);
    return talkView();
  });
  // A part of the screen: the user drags it; it becomes what the eye looks at. The bubble comes back after.
  ipcMain.handle('eye:region', async (e) => {
    if (!bubble || e.sender !== bubble.webContents) return { ok: false };
    const r = await pickRegion({ words: { hint: words.regionHint }, lang });
    if (bubble && !bubble.isDestroyed()) { placeBubble(); bubble.show(); }
    if (!r) return { ok: false };
    state.source = { id: `region:${r.display}:${r.x},${r.y},${r.w},${r.h}`, name: words.region, region: r };
    return { ok: true, source: { id: state.source.id, name: state.source.name } };
  });
  // Hide, from ✕ or Escape: the conversation stays, the ball brings it back. A microphone left open
  // under a hidden bubble would be listening to a room the user walked away from: it closes, nothing kept.
  ipcMain.on('eye:hide', (e) => {
    if (bubble && e.sender === bubble.webContents) hidden();
  });
  ipcMain.on('eye:view', (e, v) => {
    if (bubble && e.sender === bubble.webContents) state.view = v === 'all' ? 'all' : 'last';
  });
  // How hard it thinks on the next question: direct · medium · deep -- kept while the program runs.
  // How the marks look -- kept while the program runs, like the level; settings.json's is the start.
  ipcMain.on('eye:pointer', (e, v) => {
    if (bubble && e.sender === bubble.webContents && POINTERS.includes(v)) state.pointer = v;
  });
  ipcMain.on('eye:level', (e, v) => {
    if (bubble && e.sender === bubble.webContents && LEVELS.includes(v) && v !== state.level) {
      state.level = v;
      warmEngine(panelOf(panelUrl()));             // the warm engine was started for the old level
    }
  });
  // A new conversation: the open one ends on the panel, and the first-question page comes back.
  ipcMain.handle('eye:new', async (e) => {
    if (!bubble || e.sender !== bubble.webContents || !state.minion) return { ok: false };
    const panel = panelOf(panelUrl());
    if (!panel) return { ok: false, why: 'noPanel' };
    await closeMic();
    eyeState.cancel();                               // nothing of the old conversation comes back into the new
    marks.clear('new');
    state.lookedAt = null;
    const got = await call(panel, 'POST', '/api/eye-talk', { minion: state.minion.id, act: 'new' });
    if (got.status !== 200 || !got.json || !got.json.talk) return { ok: false, why: 'failed' };
    state.talk = talkFrom(got.json.talk, state.minion.id);
    begun.add(state.minion.id);                      // this run's conversation now
    return { ok: true };
  });
  // The minion's past conversations, to go back and read. The panel kept them all along (eye_talks.py); the bubble had no
  // way to them. Titles and dates only here; the words when the user opens one.
  ipcMain.handle('eye:talks', async (e) => {
    if (!bubble || e.sender !== bubble.webContents || !state.minion) return { ok: false };
    const panel = panelOf(panelUrl());
    if (!panel) return { ok: false, why: 'noPanel' };
    const got = await call(panel, 'GET', `/api/eye-talks?minion=${encodeURIComponent(state.minion.id)}`);
    if (got.status !== 200 || !got.json) return { ok: false, why: 'failed' };
    const talks = (got.json.talks || []).map((t) => ({ id: String(t.id), title: String(t.title || ''),
      updated: Number(t.updated) || 0, closed: !!t.closed, count: Number(t.count) || 0 }))
      .sort((a, b) => b.updated - a.updated);
    return { ok: true, talks };
  });
  // One of them. The open one becomes the conversation again (the next question goes on in it); one that
  // was closed is for reading -- closing it ended what the engine kept of it, so going on in it
  // would be a new conversation wearing an old one's words.
  ipcMain.handle('eye:talk', async (e, id) => {
    if (!bubble || e.sender !== bubble.webContents || !state.minion) return { ok: false };
    const panel = panelOf(panelUrl());
    if (!panel) return { ok: false, why: 'noPanel' };
    if (!/^[0-9a-f]{12}$/.test(String(id))) return { ok: false, why: 'failed' };
    const got = await call(panel, 'GET', `/api/eye-talks?minion=${encodeURIComponent(state.minion.id)}&id=${id}`);
    const view = got.json && got.json.talk;
    if (got.status !== 200 || !view) return { ok: false, why: 'failed' };
    const talk = talkFrom(view, state.minion.id);
    if (!view.closed) {
      if (eyeState.state === 'idle') { state.talk = talk; begun.add(state.minion.id); }
      return { ok: true, talk: talkView(), closed: false };
    }
    return { ok: true, talk: { id: talk.id, entries: talk.entries }, closed: true };
  });

  // The conversation grows the bubble, within bounds; it scrolls inside after that.
  ipcMain.on('eye:fit', (e, want) => {
    if (!bubble || e.sender !== bubble.webContents) return;
    const next = Math.round(Math.min(BUBBLE_MAX, Math.max(BUBBLE_MIN, Number(want) || BUBBLE.height)));
    if (next === height) return;
    height = next;
    if (bubble.isVisible()) placeBubble();
  });

  // Send: the ONE capture. The bubble asks for the stored source; if it is not there any more, the
  // picker opens and nothing is taken.
  ipcMain.handle('eye:arm', async (e) => {
    if (!bubble || e.sender !== bubble.webContents) return { ok: false, why: 'gone' };
    // No window chosen yet -- the bubble opens on words, not on the picker.
    // So the first look is when the user chooses: the turn waits (the panel holds it for EYE_PICTURE_WAIT),
    // the bubble shows the picker, and arms again once the user picked. Nothing is taken meanwhile.
    if (snipping || chosenSource) return { ok: false, why: 'busy' };
    if (!state.source) {
      // A live conversation from the keyboard, with the bubble hidden: the picker it opens must be seen.
      if (!bubble.isVisible()) { placeBubble(); bubble.show(); }
      return { ok: false, why: 'choose' };
    }
    const all = await desktopCapturer.getSources({ types: ['window', 'screen'], thumbnailSize: { width: 0, height: 0 } });
    const region = state.source.region;
    const shown = region && screen.getAllDisplays().find((d) => String(d.id) === region.display);
    const source = region ? (shown && all.find((s) => s.id.startsWith('screen:') && String(s.display_id) === region.display))
      : all.find((s) => s.id === state.source.id);
    if (!source) { state.source = null; eyeState.go('source_lost'); return { ok: false, why: 'gone' }; }
    if (snipping || chosenSource) return { ok: false, why: 'busy' };
    chosenSource = source;
    // What this picture is of, and -- for a window -- where it is as it is taken.
    const handle = source.id.startsWith('window:') ? handleOf(source.id) : null;
    if (region) {
      armed = { kind: 'region', display: region.display, region };
      const b = shown.bounds;
      return { ok: true, crop: { x: region.x / b.width, y: region.y / b.height, w: region.w / b.width, h: region.h / b.height } };
    }
    armed = source.id.startsWith('screen:') ? { kind: 'screen', display: String(source.display_id || '') }
      : { kind: 'window', handle, rect: handle ? await whereIs(handle) : null };
    return { ok: true };
  });

  // The user left the picker the look opened without choosing: the turn ends the way a lost window ends it.
  ipcMain.on('eye:unchosen', (e) => {
    if (bubble && e.sender === bubble.webContents && eyeState.state === 'capturing') eyeState.go('source_lost');
  });

  // Stop, from the bubble's bar while the answer is on its way: the turn in flight ends the way any end ends it -- its wait here
  // returns cancelled and the panel stops that turn alone (dropTurn).
  ipcMain.handle('eye:stop', (e) => {
    if (!bubble || e.sender !== bubble.webContents) return false;
    if (!['thinking', 'capturing'].includes(eyeState.state)) return false;
    eyeState.cancel();
    return true;
  });

  // A pause that a cancelled turn cuts short.
  const nap = (ms, signal) => new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => { clearTimeout(timer); resolve(); }, { once: true });
  });
  const CANCELLED = { ok: false, why: 'cancelled' };

  // How a followed task left the eye's state: asking for a picture, answered, or failed. A turn that
  // was cancelled meanwhile is already idle, and says so -- its answer goes nowhere.
  function settle(out, signal) {
    if (signal.aborted) return CANCELLED;
    if (out.ok) turnTask = null;                     // answered: nothing left there to stop
    if (out.ok && out.envelope) drawMarks(out);
    eyeState.go(out.look ? 'capturing' : out.ok ? 'idle' : 'failed');
    return out;
  }

  // An answer's marks over its picture. The ones that cannot be drawn are said under the answer, in one
  // quiet line -- otherwise the minion points at something and nothing shows. Sent
  // apart, by its task: the answer does not wait for where the window is.
  function drawMarks(out) {
    const task = out.task;
    return marks.show(out.envelope, state.seen).then((r) => {
      const lost = r && !r.ok && LOST[r.why];
      if (lost && bubble) bubble.webContents.send('eye:marks-lost', { task, why: lost });
      return r;
    }).catch(() => null);
  }

  // The eye's microphone: the
  // panel's own ear, opened for this conversation. `send` hands back what was heard, as text, and the
  // bubble sends it the way it sends typed words -- one road for both.
  async function closeMic() {
    if (eyeState.state !== 'listening') return;
    eyeState.cancel();
    const panel = panelOf(panelUrl());
    if (panel && state.minion) await call(panel, 'POST', '/api/eye-listen', { minion: state.minion.id, act: 'drop' });
  }
  // `live`: heard in the live conversation -- then says the last answer again rather than go to
  // the minion (hub.eye_again), and `again` comes back: the voice to wait for before listening again.
  // Slow to choose what to show: the
  // minion says one fixed line by its voice; nothing goes to it.
  ipcMain.handle('eye:remind', async (e) => {
    if (!bubble || e.sender !== bubble.webContents || !state.minion || !state.talk) return { ok: false };
    const panel = panelOf(panelUrl());
    if (!panel) return { ok: false };
    const got = await call(panel, 'POST', '/api/eye-remind', { minion: state.minion.id, talk: state.talk.id });
    return { ok: got.status === 200 };
  });

  ipcMain.handle('eye:listen', async (e, act, live) => {
    if (!bubble || e.sender !== bubble.webContents || !state.minion) return { ok: false };
    const panel = panelOf(panelUrl());
    if (!panel) return { ok: false, why: 'noPanel' };
    if (act === 'on') {
      if (eyeState.state !== 'idle') return { ok: false, why: 'failed' };
      eyeState.begin();
      eyeState.go('listening');
      const minion = state.minion.id;
      const got = await call(panel, 'POST', '/api/eye-listen', { minion, act: 'on' });
      if (eyeState.state !== 'listening') {
        // Hidden while it was opening: the drop went first, so close what opened after it.
        if (got.status === 200) await call(panel, 'POST', '/api/eye-listen', { minion, act: 'drop' });
        return CANCELLED;
      }
      if (got.status !== 200) { eyeState.go('failed'); return { ok: false, why: 'failed', said: got.json && got.json.error }; }
      return { ok: true };
    }
    if (act === 'send' && eyeState.state === 'listening') {
      const got = await call(panel, 'POST', '/api/eye-listen', { minion: state.minion.id, act: 'send',
        live: live === true, talk: state.talk ? state.talk.id : null });
      if (eyeState.state !== 'listening') return CANCELLED;   // hidden or cancelled while it was heard
      eyeState.go('idle');
      if (got.status !== 200) return { ok: false, why: 'failed', said: got.json && got.json.error };
      const again = got.json && got.json.again ? String(got.json.again) : null;
      return { ok: true, text: String((got.json && got.json.text) || ''), ...(again ? { again } : {}) };
    }
    await closeMic();
    return CANCELLED;
  });

  // The live conversation: the microphone opens again only once the answer has been said -- not
  // when its words are whole, which is seconds sooner, and would have the ear hear the eye's own voice.
  // At most VOICE_WAIT_MS: a stream that dropped must not keep them waiting for ever.
  ipcMain.handle('eye:said', (e, task) => {
    if (!bubble || e.sender !== bubble.webContents) return false;
    const id = String(task || '');
    if (!id || voicesOver.includes(id)) return true;
    return new Promise((done) => {
      overWaiting.set(id, [...(overWaiting.get(id) || []), done]);
      setTimeout(() => done(false), VOICE_WAIT_MS);
    });
  });

  // One task, followed to its end, or until its turn is cancelled. `look` comes back when the minion
  // asked to see the screen: the bubble takes one picture and hands it to eye:picture, and the
  // same task goes on.
  async function follow(panel, task, sender, signal) {
    const minion = state.minion.id;
    const until = Date.now() + POLL_LIMIT_MS;
    while (Date.now() < until) {
      await nap(POLL_MS, signal);
      if (signal.aborted) return CANCELLED;
      const got = await call(panel, 'GET', `/api/tasks?minion=${encodeURIComponent(minion)}`);
      if (signal.aborted) return CANCELLED;
      const row = got.json && (got.json.tasks || []).find((t) => t.id === task);
      if (row && row.state === 'running' && row.look) return { ok: false, look: true, task };
      // The words while they are being written, straight into the bubble -- the eye first, the
      // panel after.
      if (row && row.state === 'running' && row.result && !sender.isDestroyed()) {
        sender.send('eye:partial', String(row.result));
      }
      if (row && !['queued', 'running'].includes(row.state)) {
        const answer = String(row.result || '').trim();
        // Their words and the answer go in together, the way the panel writes them down -- a message
        // that got no answer is not left in the conversation the ball brings back.
        if (row.state === 'completed' && state.talk && state.pending) {
          state.talk.entries.push(state.pending, { who: 'them', text: answer, looked: false });
        }
        state.pending = null;
        return { ok: row.state === 'completed', answer, state: row.state, task, voice: !!row.voice,
          envelope: row.state === 'completed' && row.envelope ? row.envelope : null,
          said: row.state === 'completed' ? null : String(row.detail || '') };
      }
    }
    return { ok: false, why: 'failed' };
  }

  // Their words. No picture goes with any of them -- not even the first, as with a normal
  // agent; the minion asks for one when it wants to see, and it comes through eye:picture.
  // `live`: said in the live conversation -- the user may talk over its answer (barge.py).
  // `shot`: the part of the screen the user cut with the snip key, sent with this message -- once.
  ipcMain.handle('eye:send', async (e, text, live, shot) => {
    if (!bubble || e.sender !== bubble.webContents) return { ok: false };
    const panel = panelOf(panelUrl());
    if (!panel) return { ok: false, why: 'noPanel' };
    if (!state.minion) return { ok: false, why: 'failed' };
    const first = !begun.has(state.minion.id);
    const body = { minion: state.minion.id, text: String(text || ''), level: state.level, live: live === true,
      talk: first ? 'new' : (state.talk ? state.talk.id : null),
      // the user chose something else to look at since this conversation's last picture
      switched: !first && !!state.lookedAt && !!state.source && state.source.id !== state.lookedAt };
    const cut = shot && shot.picture && snipped ? snipped : null;
    if (cut) {
      body.picture = String(shot.picture);
      body.observed = { source: 'region', width: Number(shot.width), height: Number(shot.height) };
    }
    // Typed while the microphone was open (Enter on what it had heard):
    // the panel's ear closes too -- begin() alone would forget it here and leave it open there, and the
    // next press of the microphone would be told it was on.
    if (eyeState.state === 'listening') await closeMic();
    const signal = eyeState.begin();                 // a turn before this one, if any, ends here
    marks.clear('question');                         // and the marks of its answer go
    state.seen = null;                               // this turn's marks are on this turn's picture only
    eyeState.go('thinking');
    const sent = await call(panel, 'POST', '/api/eye', body);
    const task = sent.status === 202 && sent.json && sent.json.task ? String(sent.json.task.id) : null;
    if (signal.aborted) {
      // Cancelled while the question was on its way: the turn the panel just started ends too.
      if (task) call(panel, 'POST', '/api/eye-talk', { minion: body.minion, act: 'cancel', task });
      return CANCELLED;
    }
    if (task) turnTask = { id: task, minion: body.minion };
    if (sent.status !== 202 || !sent.json || !sent.json.task) {
      eyeState.go('failed');
      return { ok: false, why: 'failed', said: sent.json && sent.json.error };
    }
    begun.add(state.minion.id);
    if (!state.talk || state.talk.id !== sent.json.talk) {
      state.talk = { id: String(sent.json.talk), minion: state.minion.id, entries: [] };
    }
    // The cut part is this turn's picture: its marks are drawn over that part, and it is used up.
    if (cut && sent.json.observation) {
      state.seen = { id: String(sent.json.observation), at: Date.now(), width: Number(shot.width),
        height: Number(shot.height), ...cut };
    }
    if (cut) snipped = null;
    state.pending = { who: 'you', text: String(text || ''), looked: !!cut };
    return settle(await follow(panel, sent.json.task.id, e.sender, signal), signal);
  });

  // The picture the minion asked for, into the turn that waits for it -- only while that turn is taking
  // one. What goes with it is what was taken (eye_contract.py checks it against the picture): the kind
  // of source and the size. Not the window's name: that is theirs, and it stays here.
  ipcMain.handle('eye:picture', async (e, task, shot) => {
    if (!bubble || e.sender !== bubble.webContents || !state.minion) return { ok: false };
    if (eyeState.state !== 'capturing' || !shot) return CANCELLED;
    const panel = panelOf(panelUrl());
    if (!panel) { eyeState.go('failed'); return { ok: false, why: 'noPanel' }; }
    const signal = eyeState.signal;
    eyeState.go('thinking');
    const observed = { source: state.source && state.source.region ? 'region'
      : state.source && state.source.id.startsWith('screen:') ? 'screen' : 'window',
      width: Number(shot.width), height: Number(shot.height) };
    // The window's number, so the panel can say which program it is (its own name and version,
    // read from the program -- never the title). A screen or a part of one has none.
    const window = armed && armed.kind === 'window' && armed.handle ? armed.handle : undefined;
    const sent = await call(panel, 'POST', '/api/eye-picture',
      { minion: state.minion.id, task: String(task), picture: String(shot.picture || ''), observed, window });
    if (signal.aborted) return CANCELLED;
    if (sent.status !== 202) { eyeState.go('failed'); return { ok: false, why: 'failed', said: sent.json && sent.json.error }; }
    if (state.pending) state.pending.looked = true;
    state.lookedAt = state.source ? state.source.id : null;   // what this conversation's last picture is of
    state.seen = sent.json && sent.json.observation && armed
      ? { id: String(sent.json.observation), at: Date.now(), width: observed.width, height: observed.height, ...armed } : null;
    armed = null;
    return settle(await follow(panel, String(task), e.sender, signal), signal);
  });

  const shortcut = String((settings.eye && settings.eye.shortcut) || DEFAULT_SHORTCUT);
  let shortcutTaken = false;
  try { shortcutTaken = globalShortcut.register(shortcut, () => open('ask')); } catch { shortcutTaken = false; }
  const liveShortcut = String((settings.eye && settings.eye.live_shortcut) || DEFAULT_LIVE_SHORTCUT);
  let liveTaken = false;
  try { liveTaken = globalShortcut.register(liveShortcut, liveKey); } catch { liveTaken = false; }
  const snipShortcut = String((settings.eye && settings.eye.snip_shortcut) || DEFAULT_SNIP_SHORTCUT);
  let snipTaken = false;
  try { snipTaken = globalShortcut.register(snipShortcut, snipKey); } catch { snipTaken = false; }

  if (onProbe) onProbe({ ball, bubble: () => bubble, state, shortcut, shortcutTaken, open, eyeState, liveKey,
    liveShortcut, liveTaken, snipKey, snipShortcut, snipTaken, marks, drawMarks });
  const toggleVisibility = () => {
    if (ball.isVisible()) {
      hidden(); dropTurn(); eyeState.cancel(); marks.clear('hidden');
      if (bubble) { bubble.webContents.send('eye:live-off'); bubble.hide(); }
      const panel = panelOf(panelUrl());
      if (panel && state.minion) call(panel, 'POST', '/api/eye-listen', { minion: state.minion.id, act: 'drop' });
      ball.hide();
    } else ball.showInactive();
    return ball.isVisible();
  };
  return { ball, toggle: toggleVisibility, shortcut, shortcutTaken, liveShortcut, liveTaken, snipShortcut, snipTaken };
}

module.exports = { start, panelOf, wordsFor, DEFAULT_SHORTCUT, DEFAULT_LIVE_SHORTCUT, DEFAULT_SNIP_SHORTCUT };
