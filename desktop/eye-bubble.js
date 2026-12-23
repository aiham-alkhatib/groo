// The bubble: choose (minion + window/screen), ask, then talk on with a bar under the answer. A normal conversation -- no picture goes with any message until the minion asks for
// one; the capture is in grab(). Two views: the last answer only (as it was first), or the whole
// conversation -- their choice, kept by the main process while the program runs.
const $ = (id) => document.getElementById(id);
const api = window.eye;
let W = {};              // the eye's words, in the panel's language (eye.js WORDS)
let chosen = { minion: null, source: null };
let minions = [];
let talk = null;         // { id, entries: [{ who: 'you'|'them', text, looked }] } -- the main process keeps it
let writing = false;     // an answer is on its way; its words land in the last line of the thread
let live = null;         // the answer as far as it is written
let view = 'last';       // 'last': the last answer only · 'all': the whole conversation
let mode = 'ask';
let hearing = false;     // the microphone is open for this conversation (eye.js eye:listen)
let talking = false;     // the live conversation: the microphone opens again after each answer
let reading = false;     // an ended conversation, opened from the list: its words, and no bar
const lostMarks = new Map();   // task -> why its marks were not drawn; for this run of the bubble only

const ICON = {
  screen: '<svg viewBox="0 0 16 16"><rect x="2" y="3" width="12" height="9" rx="2"/><path d="M6 14h4"/></svg>',
  copy: '<svg viewBox="0 0 16 16"><rect x="5" y="5" width="8" height="8" rx="1.5"/><path d="M3 10V4.5A1.5 1.5 0 0 1 4.5 3H10"/></svg>',
  send: '<svg viewBox="0 0 16 16"><path d="M8 12.8V3.4M4.2 7.2L8 3.4l3.8 3.8"/></svg>',
  stop: '<svg viewBox="0 0 16 16"><rect x="4.5" y="4.5" width="7" height="7" rx="1.6"/></svg>',
};

// A look the minion asked for, waiting for them to choose what it sees (capture): resolved true when the user
// chose, false when the user went anywhere else.
let looking = null;

function show(next) {
  if (looking && next !== 'pick') { const done = looking; looking = null; done(false); }
  mode = next;
  // The list, the settings, the picker: the live one stops -- not the picker a look opened in it.
  if (next !== 'chat' && next !== 'ask' && !(next === 'pick' && looking)) talking = false;
  for (const id of ['pick', 'talks', 'ask', 'chat', 'settings', 'keys']) $(id).hidden = id !== next;
  $('fresh').hidden = next !== 'chat' && next !== 'talks';
  $('settings-open').setAttribute('aria-pressed', String(next === 'settings' || next === 'talks' || next === 'keys'
    || (next === 'pick' && !looking)));
  paintClip();
  $('bar').hidden = reading;
  $('ended').hidden = !reading || next !== 'chat';
  $('err').hidden = true;
  if (next === 'ask') setTimeout(() => $('words').focus(), 0);
  if (next === 'chat') setTimeout(() => $('more').focus(), 0);
  fit();
}
function fail(text) { $('err').textContent = text; $('err').hidden = false; fit(); }
const fill = (t, v) => t.replace(/\{(\w+)\}/g, (_, k) => v[k] ?? '');

// The window follows what is in the card: its natural height, measured with no cap on it (a card
// held to the window's height can only ever shrink it -- the first build's bug).
function fit() {
  requestAnimationFrame(() => {
    const card = $('card');
    card.style.maxHeight = 'none';
    const natural = card.offsetHeight;
    card.style.maxHeight = '';
    api.fit(natural + 12);
    const thread = $('thread');
    thread.scrollTop = thread.scrollHeight;
  });
}

function paintWho() {
  const m = chosen.minion;
  $('name').textContent = m ? m.name : '';
  document.documentElement.style.setProperty('--c', (m && m.color) || '#e2a03f');
  // No window needed to ask: the screen is chosen when the minion asks for a look.
  $('send').disabled = !m;
  paintMic();
}

// ---- the settings -- who, how the answer shows, how hard it thinks, what it sees, the old ones.

// How the answer shows: the last one only (as it was first) or the whole conversation.
function paintView() {
  $('views').replaceChildren(...['last', 'all'].map((v) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('role', 'radio');
    b.setAttribute('aria-checked', String(v === view));
    b.textContent = W[v === 'all' ? 'sViewAll' : 'sViewLast'] || v;
    b.onclick = () => { view = v; api.view(v); paintView(); drawThread(); };
    return b;
  }));
}

// How hard it thinks: the three levels,
// each with what it means, the chosen one marked. The main process keeps the choice while it runs.
let level = 'direct';

// The two as drop-downs:
// closed, the chosen one and what it means under it; open, the three with theirs. Drawn here, not a
// <select> -- Windows draws that one's list white, outside the panel's ink. One open at a time; Escape
// or a choice closes it. It opens in place, so the bubble grows to it rather than clipping it.
let openDrop = null;
const CHEVRON = '<svg viewBox="0 0 16 16"><path d="M4.5 6.5L8 10l3.5-3.5"/></svg>';

// `look` (optional): how a value is shown -- its title, what it means, and a colour dot before it. By
// default the words file names them; the minions bring their own name and colour.
function dropdown(host, name, values, value, pick, look = {}) {
  const open = openDrop === name;
  const chosenOne = values.includes(value) ? value : values[0];
  const titleOf = look.title || ((v) => W[v] || v);
  const hintOf = look.hint || ((v) => W[`${v}Hint`] || '');
  const dotOf = look.dot || (() => '');
  const withDot = (node, v) => {
    const c = dotOf(v);
    if (!c) return;
    const dot = document.createElement('i');
    dot.className = 'dot';
    dot.style.background = c;
    node.prepend(dot);
  };
  const head = document.createElement('button');
  head.type = 'button';
  head.className = 'dd-head';
  head.setAttribute('aria-haspopup', 'listbox');
  head.setAttribute('aria-expanded', String(open));
  const title = document.createElement('span');
  title.className = 'title';
  title.textContent = titleOf(chosenOne);
  const chev = document.createElement('i');
  chev.className = 'chev';
  chev.innerHTML = CHEVRON;
  head.append(title, chev);
  withDot(head, chosenOne);
  head.onclick = () => { openDrop = open ? null : name; paintDrops(); if (!open) focusChosen(host); };
  if (!open) {
    const hint = document.createElement('p');
    hint.className = 'quiet dd-hint';
    hint.textContent = hintOf(chosenOne);
    host.replaceChildren(...(hint.textContent ? [head, hint] : [head]));
    return;
  }
  const list = document.createElement('div');
  list.className = 'dd-list';
  list.setAttribute('role', 'listbox');
  list.replaceChildren(...values.map((v) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'talk';
    b.setAttribute('role', 'option');
    b.setAttribute('aria-selected', String(v === chosenOne));
    b.setAttribute('aria-current', String(v === chosenOne));
    const t = document.createElement('span');
    t.className = 'title';
    t.textContent = titleOf(v);
    withDot(t, v);
    const meta = document.createElement('span');
    meta.className = 'meta';
    meta.textContent = hintOf(v);
    b.append(...(meta.textContent ? [t, meta] : [t]));
    b.onclick = () => { openDrop = null; pick(v); paintDrops(); head.focus(); };
    return b;
  }));
  // Up and down move between the three, as in any list.
  list.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const all = [...list.querySelectorAll('button')];
    const at = all.indexOf(document.activeElement);
    all[(at + (e.key === 'ArrowDown' ? 1 : all.length - 1)) % all.length].focus();
  });
  host.replaceChildren(head, list);
}

// After the window has grown to it (fit, one frame): the open list in sight -- the settings scroll
// once the window is at its cap, and an open list low down was below the edge.
function focusChosen(host) {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const list = host.querySelector('.dd-list');
    if (list) list.scrollIntoView({ block: 'nearest' });
    const b = host.querySelector('[aria-selected="true"]');
    if (b) b.focus({ preventScroll: true });
  }));
}

function paintDrops() {
  paintMinions();
  paintLevel();
  paintPointer();
  fit();
}

function paintLevel() {
  dropdown($('levels'), 'levels', ['direct', 'medium', 'deep'], level, (l) => { level = l; api.level(l); });
}

// How the marks on their screen look: the three, each with what it means.
let pointer = 'steps';

function paintPointer() {
  dropdown($('pointers'), 'pointers', ['steps', 'ball', 'light'], pointer, (p) => { pointer = p; api.pointer(p); });
}

// The keyboard's keys: what each does and its keys -- and, if another program holds
// them, that it does not work here.
let keys = [];
const KEY_WORD = { open: 'keyOpen', live: 'keyLive', snip: 'keySnip' };

function showKeys() {
  if (mode === 'keys') { settings(); return; }
  $('key-list').replaceChildren(...keys.map((k) => {
    const row = document.createElement('div');
    row.className = 'key';
    const what = document.createElement('span');
    what.className = 'what';
    what.textContent = W[KEY_WORD[k.what]] || k.what;
    const caps = document.createElement('span');
    caps.className = 'caps';
    caps.dir = 'ltr';
    for (const part of String(k.keys).split('+')) {
      const cap = document.createElement('kbd');
      cap.textContent = part === 'Ctrl' ? 'Ctrl' : part;
      caps.append(cap);
    }
    row.append(what, caps);
    if (!k.taken) {
      const no = document.createElement('p');
      no.className = 'quiet taken';
      no.textContent = W.keyTaken || '';
      row.append(no);
    }
    return row;
  }));
  show('keys');
}

// What the eye sees: the window it looks at when the minion asks, or nothing yet.
function paintSee() {
  $('s-source').textContent = chosen.source ? chosen.source.name : W.sSeeNone;
  $('s-change').textContent = W.sSeeChange;
}

function settings() {
  // Not while an answer is written -- except from the picker a look opened: that is their way out of it.
  if (writing && !looking) return;
  if (mode === 'settings') { back(); return; }         // the same icon closes them
  openDrop = null;
  paintMinions();
  paintView();
  paintLevel();
  paintPointer();
  paintSee();
  show('settings');
}

// Back to the conversation the user was in, or to asking.
function back() {
  if (talk && talk.entries.length) { drawThread(); show('chat'); } else show('ask');
}

// Who the eye talks to -- a drop-down too: the chosen one closed, all of them open, each
// with its colour; a long list scrolls inside the bubble.
function paintMinions() {
  const byId = new Map(minions.map((m) => [m.id, m]));
  const ids = minions.map((m) => m.id);
  if (!ids.length) { $('minions').replaceChildren(); return; }
  dropdown($('minions'), 'minions', ids, chosen.minion && chosen.minion.id, async (id) => {
    const m = byId.get(id);
    if (!m || (chosen.minion && chosen.minion.id === id)) return;
    chosen.minion = m;
    paintWho();
    talk = await api.choose({ minion: m });
  }, { title: (id) => (byId.get(id) || {}).name || id, hint: () => '', dot: (id) => (byId.get(id) || {}).color || '' });
}

// The windows and screens to look at -- `why` above them when a look opened it (capture).
async function pick(why) {
  show('pick');
  $('pick-why').textContent = why || '';
  $('pick-why').hidden = !why;
  const grid = $('sources');
  grid.replaceChildren();
  const list = await api.sources();
  // First: a part of the screen (C2) -- dragged over the screen, not a thumbnail.
  const part = document.createElement('button');
  part.type = 'button';
  part.id = 'region';
  part.title = W.region || '';
  part.innerHTML = '<i class="thumb"><svg viewBox="0 0 32 20"><rect x="7" y="4" width="18" height="12" rx="1.5" stroke-dasharray="3 2.5"/>'
    + '<path d="M3 7V3h4M29 7V3h-4M3 13v4h4M29 13v4h-4"/></svg></i>';
  const partName = document.createElement('span');
  partName.textContent = W.region || '';
  part.append(partName);
  part.setAttribute('aria-pressed', String(!!chosen.source && chosen.source.id.startsWith('region:')));
  part.onclick = async () => {
    const got = await api.region();
    if (!got || !got.ok) return;
    chosen.source = got.source;
    paintWho();
    if (looking) { const done = looking; looking = null; show('chat'); done(true); return; }
    back();
  };
  grid.replaceChildren(part, ...list.map((s) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.title = s.name;
    const img = document.createElement('img');
    img.src = s.thumb;
    img.alt = '';
    const name = document.createElement('span');
    name.textContent = s.name;
    b.append(img, name);
    b.setAttribute('aria-pressed', String(!!chosen.source && chosen.source.id === s.id));
    b.onclick = async () => {
      chosen.source = { id: s.id, name: s.name };
      const view = await api.choose({ source: chosen.source });
      paintWho();
      // A look waiting for this choice: back to the answer being written, and the picture is taken.
      // The conversation is the bubble's own meanwhile (their words are in it), not the main process's.
      if (looking) { const done = looking; looking = null; show('chat'); done(true); return; }
      talk = view;
      back();
    };
    return b;
  }));
  fit();
}

// One frame of the armed source, native size, then the track is stopped. Memory only.
// `crop`: a part of the screen (C2), as fractions of it -- only that part is kept.
async function grab(crop) {
  const stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
  const [track] = stream.getVideoTracks();
  try {
    const frame = await new ImageCapture(track).grabFrame();
    const cut = crop ? { x: Math.round(crop.x * frame.width), y: Math.round(crop.y * frame.height),
      w: Math.max(1, Math.round(crop.w * frame.width)), h: Math.max(1, Math.round(crop.h * frame.height)) }
      : { x: 0, y: 0, w: frame.width, h: frame.height };
    const canvas = new OffscreenCanvas(cut.w, cut.h);
    canvas.getContext('2d').drawImage(frame, cut.x, cut.y, cut.w, cut.h, 0, 0, cut.w, cut.h);
    frame.close();
    let blob = await canvas.convertToBlob({ type: 'image/png' });
    // eye.py caps a picture at 8 MB; a photo-like screen as PNG can pass that, as JPEG it will not.
    if (blob.size > 7.5 * 1024 * 1024) blob = await canvas.convertToBlob({ type: 'image/jpeg', quality: 0.92 });
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let bin = '';
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return { picture: btoa(bin), width: canvas.width, height: canvas.height };
  } finally {
    stream.getTracks().forEach((t) => t.stop());
  }
}

// The picture of the chosen window, now, with its size -- or null, with the picker open, when the
// window is gone.
// Nothing chosen yet (the bubble opens on words now): the picker, with why, and the turn waits for them.
// Left without a choice, the turn ends -- nothing is taken.
const LOOK_CHOICE_MS = 55_000;              // under the panel's own wait for the picture (EYE_PICTURE_WAIT)
// Slow to choose: the
// minion says -- after a while, and once more before the wait runs out. The line
// shows over the list too, so it is there with the voice off.
const LOOK_REMIND_MS = [8_000, 30_000];

async function capture() {
  let armed = await api.arm();
  if (!armed.ok && armed.why === 'choose') {
    const chose = await new Promise((done) => {
      looking = done;
      setTimeout(() => { if (looking === done) { looking = null; done(false); } }, LOOK_CHOICE_MS);
      for (const at of LOOK_REMIND_MS) {
        setTimeout(() => {
          if (looking !== done) return;
          $('pick-why').textContent = W.remind || '';
          $('pick-why').hidden = false;
          api.remind();
        }, at);
      }
      pick(fill(W.choose, { name: chosen.minion ? chosen.minion.name : '' }));
    });
    if (!chose) {
      api.unchosen();
      if (mode === 'pick') back();
      fail(W.noLook);
      return null;
    }
    armed = await api.arm();
  }
  if (!armed.ok) { chosen.source = null; paintWho(); await pick(); fail(W.gone); return null; }
  try {
    const shot = await grab(armed.crop || null);
    window.__eyeLastShot = { width: shot.width, height: shot.height };   // for the probe: size, never pixels
    return shot;
  } catch (why) {
    window.__eyeLastError = String(why && why.name || why);   // for the probe: the kind, not a path
    fail(W.failed);
    return null;
  }
}

// ---- the conversation ------------------------------------------------------------------------

function lineNode(entry) {
  const node = document.createElement('div');
  node.className = `msg ${entry.who}`;
  const words = document.createElement('div');
  words.className = 'words';
  words.textContent = entry.text;
  node.append(words);
  // Its marks were not drawn (138): one quiet line under the answer, saying why.
  const lost = entry.who === 'them' && entry.task && lostMarks.get(entry.task);
  if (lost && W[lost]) {
    const note = document.createElement('div');
    note.className = 'lost';
    note.textContent = W[lost];
    words.append(note);
  }
  if (entry.who === 'you' && entry.looked) {
    const mark = document.createElement('span');
    mark.className = 'looked';
    mark.innerHTML = ICON.screen;
    node.prepend(mark);
  }
  if (entry.who === 'them' && entry.text) {
    const copy = document.createElement('button');
    copy.type = 'button';
    copy.className = 'icon copy';
    copy.title = W.copy;
    copy.setAttribute('aria-label', W.copy);
    copy.innerHTML = ICON.copy;
    copy.onclick = () => navigator.clipboard.writeText(entry.text);
    node.append(copy);
  }
  return node;
}

// The whole conversation, or only the answer (the one being written, else the last one).
function drawThread() {
  const entries = (talk && talk.entries) || [];
  let shown;
  if (view === 'all' || reading) {
    shown = entries.slice();
    if (live != null) shown.push({ who: 'them', text: live, live: true });
  } else if (live != null) {
    shown = [{ who: 'them', text: live, live: true }];
  } else {
    const last = [...entries].reverse().find((e) => e.who === 'them');
    shown = last && !writing ? [last] : [];
  }
  $('thread').replaceChildren(...shown.map((e) => {
    const n = lineNode(e);
    if (e.live) n.classList.add('live');
    return n;
  }));
  $('thread').hidden = !shown.length;
  fit();
}

function doing(text) {
  $('doing').textContent = text || '';
  $('doing').hidden = !text;
  fit();
}

function busy(on) {
  writing = on;
  $('more').disabled = on;
  paintPush();
}
// The bar's arrow sends; while the answer is on its way it is Stop. One place, the way the user would look for it.
function paintPush() {
  const b = $('push');
  b.disabled = !writing && !$('more').value.trim();
  b.classList.toggle('stop', writing);
  b.innerHTML = writing ? ICON.stop : ICON.send;
  b.title = (writing ? W.stop : W.send) || '';
  b.setAttribute('aria-label', b.title);
  paintMic();
}

// Stop the answer on its way: the turn ends (eye.js eye:stop), their words go back into the box (more /
// converse), and the live conversation does not open the microphone again by itself.
async function stopTurn() {
  if (!writing) return;
  talking = false;
  barge = null;
  if (adding) adding.done('');
  if (looking) { const done = looking; looking = null; done(false); }
  await api.stop();
}

// The microphone's two buttons (the first page's and the bar's): what a press does next, in the title.
function paintMic() {
  for (const id of ['mic', 'mic-more']) {
    const b = $(id);
    b.setAttribute('aria-pressed', String(hearing || talking));
    b.title = (hearing ? W.listening : W.listen) || '';
    b.setAttribute('aria-label', b.title);
    b.disabled = writing || !chosen.minion;
  }
  $('words').placeholder = (hearing ? W.listening : W.ask) || '';
  $('more').placeholder = (hearing ? W.listening : W.follow) || '';
}

// Speak instead of typing, and talk on, live. A press opens the microphone and the
// conversation goes on by itself: the user stops talking, it goes (eye:quiet); the answer is said, the
// microphone opens again (eye:said). A press while it listens sends what was heard now, and stops there.
// A press while the answer is being said cuts the voice and listens (the panel hushes it, eye_listen).
// What was heard and could not go is put in the box, not lost.
async function mic() {
  if (writing) return;
  if (!hearing) { talking = true; await open(); return; }
  talking = false;
  await heard();
}

// A soft tick when the live conversation opens the microphone again by itself: the user
// hears that it is their turn without looking. Before the microphone opens, so the ear does not take it --
// and not on their own press, which the user already knows about.
let ding = null;
function tick() {
  try {
    ding = ding || new AudioContext();
    if (ding.state === 'suspended') ding.resume();
    const at = ding.currentTime;
    const tone = ding.createOscillator();
    const gain = ding.createGain();
    tone.frequency.value = 1320;
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(0.05, at + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.07);
    tone.connect(gain).connect(ding.destination);
    tone.start(at);
    tone.stop(at + 0.08);
  } catch { /* no sound: the ball still says it listens */ }
}

async function open() {
  const got = await api.listen('on');
  if (!got.ok) {
    talking = false;
    paintMic();
    if (got.why !== 'cancelled') fail(got.said || W[got.why] || W.failed);
    return;
  }
  hearing = true;
  $('err').hidden = true;
  paintMic();
}

async function heard() {
  hearing = false;
  paintMic();
  const got = await api.listen('send', talking);
  const box = mode === 'ask' ? $('words') : $('more');
  box.value = '';                           // the words while the user said them; the heard ones go now
  if (box === $('more')) grow();
  if (got.why === 'cancelled') { talking = false; paintMic(); return; }
  if (!got.ok) { talking = false; paintMic(); fail(got.said || W[got.why] || W.failed); return; }
  // after the answer: the panel is saying it again, nothing went to the minion (hub.eye_again).
  if (got.again) { if (talking) again({ task: got.again, voice: true }); return; }
  if (!got.text) {                          // a noise the ear would not send: listening goes on
    if (talking) { again(null); return; }
    fail(W.heardNothing);
    return;
  }
  const answered = await converseLive(got.text);
  if (barge) { takeBarge(); return; }       // the user talked over it: their words go next
  if (!answered) { talking = false; paintMic(); box.value = got.text; if (box === $('more')) grow(); return; }
  if (talking) again(answered);
}

// The user went on talking while it thought. The panel stopped the
// turn (eye:more-start) and hands over what the user added once the user goes quiet (eye:more) -- their first words
// and these go again as one message. '' (a cough): the first words go again alone.
let adding = null;
api.onMoreStart(() => {
  if (!talking || adding) return;
  let done;
  adding = { heard: new Promise((resolve) => { done = resolve; }), done };
  doing(W.listening || '');
});
api.onMore((text) => {
  if (adding) adding.done(text);
});

// A message of the live conversation, and the words the user adds while it thinks: one message each time.
async function converseLive(text) {
  for (;;) {
    const answered = await converse(text);
    if (!adding) return answered;
    const extra = (await adding.heard).trim();
    adding = null;
    doing('');
    if (!talking) return false;
    text = extra ? `${text} ${extra}` : text;
  }
}

// The user talked over the answer with a sentence of their own (barge.py on the panel, which
// stopped the voice, and the answer too if it was still being written). Their words go next, as if the user
// had stopped talking with the microphone open; the live conversation goes on after their answer.
let barge = null;
api.onBarged((text) => {
  if (!talking || reading || !text) return;
  barge = text;
  if (!writing) takeBarge();                // else: the answer being written ends first (cancelled)
});

async function takeBarge() {
  const text = barge;
  barge = null;
  if (!text || !talking) return;
  const answered = await converseLive(text);
  if (barge) { takeBarge(); return; }
  if (!answered) { talking = false; paintMic(); return; }
  if (talking) again(answered);
}

// The keyboard's live key (eye.js liveKey): the same as the microphone, from anywhere -- the bubble
// may be hidden. Pressed again, the live conversation ends: nothing heard is sent.
api.onLive(async () => {
  if (writing && !talking) return;
  if (talking || hearing) {
    talking = false;
    if (adding) adding.done('');
    if (hearing) { hearing = false; paintMic(); await api.listen('drop'); }
    paintMic();
    return;
  }
  if (!chosen.minion) return;
  if (!['ask', 'chat'].includes(mode) || reading) {
    reading = false;
    show(talk && talk.entries.length ? 'chat' : 'ask');
  }
  talking = true;
  if (!writing) await open();
});

// Hidden by them: the live conversation ends here (eye.js closed the microphone).
api.onLiveOff(() => {
  talking = false;
  barge = null;
  if (adding) adding.done('');                 // the wait for what the user added ends; nothing goes
  hearing = false;
  paintMic();
});

// The next turn of the live conversation: once the answer has been said (not only written), and only
// if the user is still in it -- not hidden, not reading an old one, not typing a question of their own.
async function again(answered) {
  if (answered && answered.voice) await api.said(answered.task);
  if (!talking || hearing || writing || !['ask', 'chat'].includes(mode) || reading) return;
  if (answered) {                                          // after an answer, not after a noise of theirs
    tick();
    await new Promise((done) => setTimeout(done, 110));   // the tick is over before the ear opens
    if (!talking || hearing || writing) return;
  }
  await open();
}

// The user stopped talking (the panel's ear, eye:quiet): what the user said goes, as if the user had pressed.
api.onQuiet(() => { if (hearing && talking) heard(); });

// Their words while the user is still saying them, in the box the user would have typed them in. What is sent is what the ear heard at the
// end, not this draft.
// The user talked and no word came back: the ear started its recognition again by itself (ear.py) -- the
// microphone is still open, so the user is told to say it again rather than left talking to nobody.
api.onUnheard(() => { if (hearing) fail(W.unheard); });

// Open for minutes with no word of their (a ~40-minute sitting sent all of it): the panel
// stopped listening; the microphone closes here as their own drop would, and the line says why.
api.onIdle(async (said) => {
  if (!hearing) return;
  talking = false;
  hearing = false;
  paintMic();
  await api.listen('drop');
  fail(said || W.unheard || '');
});

api.onHeard((text) => {
  if (!hearing) return;
  const box = mode === 'ask' ? $('words') : $('more');
  box.value = text;
  if (box === $('more')) grow();
});

// ---- the conversations ---------------------------------------------------------------------

const when = (seconds) => {
  try {
    return new Intl.DateTimeFormat(W.lang || 'en', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
      .format(new Date(seconds * 1000));
  } catch { return ''; }
};

// The minion's conversations, newest first.
async function listTalks() {
  if (writing || !chosen.minion) return;
  if (mode === 'talks') { backFromTalks(); return; }     // the same icon closes the list
  show('talks');
  const list = $('talk-list');
  list.replaceChildren();
  const got = await api.talks();
  if (mode !== 'talks') return;
  if (!got.ok) { fail(W[got.why] || W.failed); return; }
  $('talks-none').textContent = W.noTalks;
  $('talks-none').hidden = got.talks.length > 0;
  list.replaceChildren(...got.talks.map((t) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'talk';
    b.setAttribute('aria-current', String(!!talk && talk.id === t.id && !reading));
    const title = document.createElement('span');
    title.className = 'title';
    title.textContent = t.title || W.untitled;
    const meta = document.createElement('span');
    meta.className = 'meta';
    meta.textContent = when(t.updated);
    b.append(title, meta);
    b.onclick = () => openTalk(t.id);
    return b;
  }));
  fit();
}

async function openTalk(id) {
  const got = await api.talk(id);
  if (!got.ok) { fail(W[got.why] || W.failed); return; }
  reading = got.closed;
  talk = got.talk;
  live = null;
  drawThread();
  show('chat');
}

// Out of the list: back to the conversation the user was in, or to asking.
const backFromTalks = back;

// The part of the screen the user cut with the snip key (eye.js snipKey): taken once, held here, and sent
// with their next message -- then gone. Shown small over the box the user writes in, with ✕ to drop it.
let clip = null;

function paintClip() {
  const box = $('clip');
  const where = mode === 'chat' ? $('bar') : mode === 'ask' ? $('words') : null;
  box.hidden = !clip || !where;
  if (!clip || !where) return;
  if (box.nextElementSibling !== where) where.parentNode.insertBefore(box, where);
  $('clip-img').src = `data:image/png;base64,${clip.picture}`;
  $('clip-name').textContent = W.snip || '';
  $('clip-x').title = W.snipDrop || '';
  $('clip-x').setAttribute('aria-label', W.snipDrop || '');
}

api.onSnip(async (crop) => {
  try {
    clip = await grab(crop);
  } catch (why) {
    window.__eyeLastError = String(why && why.name || why);   // for the probe: the kind, not a path
    fail(W.failed);
    return;
  } finally {
    api.snipDone();
  }
  if (!['ask', 'chat'].includes(mode) || reading) { reading = false; back(); } else paintClip();
  fit();
  setTimeout(() => (mode === 'chat' ? $('more') : $('words')).focus(), 0);
});

$('clip-x').onclick = () => { clip = null; paintClip(); fit(); };

// A message and its answer. No picture goes with it -- unless the user cut one with the snip key; otherwise
// the minion asks for one when it needs to see.
async function converse(text) {
  talk = talk || { id: null, entries: [] };
  const shot = clip;
  clip = null;
  talk.entries.push({ who: 'you', text, looked: !!shot });
  live = null;
  busy(true);
  drawThread();
  show('chat');
  doing(fill(W.thinking, { name: chosen.minion.name }));
  let got = await api.send(text, talking, shot);
  // Not sent (refused, cancelled, failed): the cut part stays for the next try.
  if (shot && !got.ok && !got.task && !got.look) { clip = shot; paintClip(); }
  while (got.look) {
    doing(fill(W.looking, { name: chosen.minion.name }));
    const shot = await capture();
    if (!shot) { busy(false); doing(''); talk.entries.pop(); live = null; drawThread(); return false; }
    talk.entries[talk.entries.length - 1].looked = true;
    drawThread();
    doing(fill(W.thinking, { name: chosen.minion.name }));
    got = await api.picture(got.task, shot);
  }
  busy(false);
  doing('');
  live = null;
  // Cancelled (another minion, a new conversation): nothing to say, and nothing of it stays.
  // Or stopped because the user talked over it (barge): not a failure to show.
  if (got.why === 'cancelled' || (!got.ok && (barge || adding))) { talk.entries.pop(); drawThread(); return false; }
  if (!got.ok) { talk.entries.pop(); drawThread(); fail(got.said || W[got.why] || W.failed); return false; }
  talk.entries.push({ who: 'them', text: got.answer, looked: false, task: got.task ? String(got.task) : '' });
  drawThread();
  return { task: got.task, voice: !!got.voice };   // truthy: answered; the live conversation reads it
}

// Typed (or Enter on what the microphone heard) in the live conversation: the microphone closes for
// this message (eye.js closes the panel's ear) and opens again after its answer, as after a spoken one

function typedOverTheMic() {
  if (!hearing) return;
  hearing = false;
  paintMic();
}

async function send() {
  const text = $('words').value.trim();
  if (!text || $('send').disabled) return;
  $('words').value = '';
  typedOverTheMic();
  const answered = await converse(text);
  // Not answered (stopped, failed): their words back in the box the user is looking at -- converse has moved
  // to the conversation by now, so the first page's box alone would have lost them (Stop).
  if (!answered) {
    const box = mode === 'ask' ? $('words') : $('more');
    box.value = text;
    if (box === $('more')) grow();
    return;
  }
  if (talking) again(answered);
}

async function more() {
  const text = $('more').value.trim();
  if (!text || writing) return;
  $('more').value = '';
  grow();
  typedOverTheMic();
  const answered = await converse(text);
  if (!answered) { $('more').value = text; grow(); return; }
  if (talking) again(answered);
}

// The box grows with what the user writes, up to the CSS cap (96); only past that does it scroll -- so the
// bar never shows while everything fits. border-box: the height is the text, its padding and borders.
const MORE_CAP = 96;
function grow() {
  const box = $('more');
  box.style.height = 'auto';
  const need = box.scrollHeight + box.offsetHeight - box.clientHeight;
  box.style.height = `${Math.min(need, MORE_CAP)}px`;
  box.style.overflowY = need > MORE_CAP ? 'auto' : 'hidden';
  paintPush();
  fit();
}

// An answer's marks that could not be drawn (138), by its task: the line may come before the answer
// is in the thread, or after.
api.onMarksLost(({ task, why }) => {
  if (!task || !why) return;
  lostMarks.set(task, why);
  drawThread();
});

// The answer as it is being written: shown here first, the panel gets it when it is whole.
api.onPartial((text) => {
  if (!writing) return;
  live = text;
  drawThread();
});

api.onState((s) => {
  W = s.words || W;
  document.documentElement.lang = W.lang || 'en';
  document.documentElement.dir = W.dir || 'ltr';
  minions = s.minions || [];
  chosen = { minion: s.minion || null, source: s.source || null };
  if (!writing) talk = s.talk || null;
  reading = false;                          // the bubble comes back to the conversation, not to a read one
  view = s.view === 'all' ? 'all' : 'last';
  level = ['direct', 'medium', 'deep'].includes(s.level) ? s.level : 'direct';
  pointer = ['steps', 'ball', 'light'].includes(s.pointer) ? s.pointer : 'steps';
  hearing = !!s.hearing;                   // hiding closed it (eye.js), so this is false after a hide
  keys = Array.isArray(s.keys) ? s.keys : [];
  // The live conversation is not ended here: hiding ends it (eye:live-off), and one started from the
  // keyboard goes on when the ball opens the bubble over it.
  $('send').textContent = W.send;
  $('ended').textContent = W.ended;
  for (const [id, key] of [['close', 'close'], ['minimize', 'minimize'], ['fresh', 'fresh'], ['push', 'send'], ['settings-open', 'settings']]) {
    $(id).title = W[key];
    $(id).setAttribute('aria-label', W[key]);
  }
  for (const [id, key] of [['s-minion', 'sMinion'], ['s-view', 'sView'], ['s-level', 'sLevel'], ['s-marks', 'sMarks'], ['s-see', 'sSee']]) {
    $(id).textContent = W[key];
  }
  $('s-talks').querySelector('.title').textContent = W.sTalks;
  $('s-keys').querySelector('.title').textContent = W.sKeys;
  paintWho();
  paintPush();
  if (!s.panel) { show('ask'); fail(W.noPanel); return; }
  if (writing) { show('chat'); return; }
  if (s.mode === 'chat' && talk && talk.entries.length) { drawThread(); show('chat'); return; }
  // Words first: the picker only from the ball's menu, or with no minion to talk to.
  if (s.mode === 'pick') pick();
  else if (!chosen.minion) settings();
  else show('ask');
});

$('send').onclick = send;
$('words').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
});
$('more').addEventListener('input', grow);
$('more').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); more(); }
});
$('push').onclick = () => (writing ? stopTurn() : more());
$('mic').onclick = mic;
$('mic-more').onclick = mic;
$('settings-open').onclick = settings;
$('s-change').onclick = () => pick();
$('s-talks').onclick = listTalks;
$('s-keys').onclick = showKeys;
// ✕, Escape and a press outside only hide: the ball brings the same conversation back. A new one is the + icon.
$('close').onclick = () => api.hide();
$('minimize').onclick = () => api.minimize();
$('fresh').onclick = async () => {
  if (writing) return;
  const got = await api.fresh();
  if (!got.ok) { fail(W[got.why] || W.failed); return; }
  talk = { id: null, entries: [] };
  live = null;
  reading = false;
  lostMarks.clear();
  $('thread').replaceChildren();
  show('ask');
};
// Escape closes an open drop-down first, then the keys' list back to the settings, then the bubble.
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (openDrop) { const was = openDrop; openDrop = null; paintDrops(); $(was).querySelector('.dd-head').focus(); return; }
  if (mode === 'keys') { settings(); return; }
  api.hide();
});
