// The eye's pages' only door to the shell (eye.js). The ball says click/menu/move; the bubble lists
// sources, chooses, arms the one capture and sends. Neither page ever sees the panel's token.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('eye', {
  // the ball
  ball: (what) => ipcRenderer.send('eye:ball', what),
  move: (dx, dy) => ipcRenderer.send('eye:ball-move', dx, dy),
  onMinion: (fn) => ipcRenderer.on('eye:minion', (_e, color) => fn(color)),
  onKind: (fn) => ipcRenderer.on('eye:kind', (_e, kind) => fn(String(kind || ''))),
  onMood: (fn) => ipcRenderer.on('eye:mood', (_e, mood) => fn(mood)),
  // how loud the user is while the microphone is open, and how loud the voice is while the eye speaks (0..1)
  onMic: (fn) => ipcRenderer.on('eye:mic', (_e, value) => fn(Number(value) || 0)),
  onLevel: (fn) => ipcRenderer.on('eye:level', (_e, value) => fn(Number(value) || 0)),
  onSize: (fn) => ipcRenderer.on('eye:size', (_e, d) => fn(d)),
  // tucked at the left or right edge ('left' | 'right'), or back (''): with how far the window moved
  // (shift) or how far the edge is beyond it (gap), for the slide
  onDock: (fn) => ipcRenderer.on('eye:dock', (_e, m) => fn({ side: String(m && m.side || ''),
    shift: Number(m && m.shift) || 0, gap: Number(m && m.gap) || 0 })),
  // to the taskbar (true) and back (false): it shrinks away, and grows back
  onAway: (fn) => ipcRenderer.on('eye:away', (_e, on) => fn(on === true)),
  // only the ball takes the mouse; the window's corners let it through (eye-ball.js)
  solid: (on) => ipcRenderer.send('eye:solid', !!on),
  // the bubble
  onState: (fn) => ipcRenderer.on('eye:state', (_e, s) => fn(s)),
  sources: () => ipcRenderer.invoke('eye:sources'),
  choose: (pick) => ipcRenderer.invoke('eye:choose', pick),
  // a part of the screen: the user drags it; { ok, source } back
  region: () => ipcRenderer.invoke('eye:region'),
  arm: () => ipcRenderer.invoke('eye:arm'),
  snipDone: () => ipcRenderer.send('eye:snip-done'),
  // the minion asked for a look, the picker was shown, and the user left it without choosing: the turn ends
  unchosen: () => ipcRenderer.send('eye:unchosen'),
  // words, and a picture only when the user cut one with the snip key; otherwise it goes when the minion
  // asks for one, through `picture`. `live`: in the live conversation, where the user may talk over the answer
  send: (text, live, shot) => ipcRenderer.invoke('eye:send', text, live === true, shot && shot.picture
    ? { picture: String(shot.picture), width: Number(shot.width), height: Number(shot.height) } : null),
  // the snip key: the part of the screen the user dragged over, as fractions of its display
  onSnip: (fn) => ipcRenderer.on('eye:snip', (_e, crop) => fn({ x: Number(crop && crop.x), y: Number(crop && crop.y),
    w: Number(crop && crop.w), h: Number(crop && crop.h) })),
  // { picture (base64), width, height } -- the size is checked against the picture on the panel
  picture: (task, shot) => ipcRenderer.invoke('eye:picture', task,
    { picture: String(shot && shot.picture || ''), width: Number(shot && shot.width), height: Number(shot && shot.height) }),
  onPartial: (fn) => ipcRenderer.on('eye:partial', (_e, text) => fn(text)),
  // the bar's stop, while the answer is on its way: that turn ends, nothing of it is kept
  stop: () => ipcRenderer.invoke('eye:stop'),
  // their words did not come through: the ear started its recognition again by itself (ear.py refresh)
  onUnheard: (fn) => ipcRenderer.on('eye:unheard', () => fn()),
  // The microphone was open with no word for minutes (hub.EYE_IDLE_AFTER): it closes, and says so.
  onIdle: (fn) => ipcRenderer.on('eye:idle', (_e, said) => fn(typeof said === 'string' ? said : '')),
  fresh: () => ipcRenderer.invoke('eye:new'),
  // the minion's past conversations (titles only), and one of them to read -- or to go on with, when
  // it is the one still open
  talks: () => ipcRenderer.invoke('eye:talks'),
  talk: (id) => ipcRenderer.invoke('eye:talk', String(id)),
  // the microphone: 'on' opens it, 'send' closes it and gives back the words, 'drop' keeps nothing
  // (`live`: in the live conversation, where asking to hear it again gets `again` back)
  listen: (act, live) => ipcRenderer.invoke('eye:listen', String(act), live === true),
  // slow to choose what to show: the minion says one fixed line by its voice
  remind: () => ipcRenderer.invoke('eye:remind'),
  // their words while the user is still saying them (the whole of them so far, not the last piece)
  onHeard: (fn) => ipcRenderer.on('eye:heard', (_e, text) => fn(String(text || ''))),
  // the live conversation: the user finished saying something · wait until an answer has been said
  onQuiet: (fn) => ipcRenderer.on('eye:quiet', () => fn()),
  said: (task) => ipcRenderer.invoke('eye:said', String(task || '')),
  // the user talked over the answer with a sentence (barge.py) · the keyboard's live key · hidden: live ends
  onBarged: (fn) => ipcRenderer.on('eye:barged', (_e, text) => fn(String(text || ''))),
  // the user went on talking while it thought: the turn stopped · then what the user added ('' for a cough)
  onMoreStart: (fn) => ipcRenderer.on('eye:more-start', () => fn()),
  onMore: (fn) => ipcRenderer.on('eye:more', (_e, text) => fn(String(text || ''))),
  onLive: (fn) => ipcRenderer.on('eye:live', () => fn()),
  onLiveOff: (fn) => ipcRenderer.on('eye:live-off', () => fn()),
  // an answer's marks could not be drawn: its task, and the words' key ('marksMoved'...)
  onMarksLost: (fn) => ipcRenderer.on('eye:marks-lost', (_e, m) => fn({ task: String(m && m.task || ''), why: String(m && m.why || '') })),
  fit: (height) => ipcRenderer.send('eye:fit', height),
  view: (v) => ipcRenderer.send('eye:view', v),
  // how hard it thinks on the next question: 'direct' · 'medium' · 'deep'
  level: (v) => ipcRenderer.send('eye:level', String(v)),
  // how the marks on their screen look: 'steps' · 'ball' · 'light'
  pointer: (v) => ipcRenderer.send('eye:pointer', String(v)),
  hide: () => ipcRenderer.send('eye:hide'),
  // to the taskbar: the ball hides and a button of its own there brings it back
  minimize: () => ipcRenderer.send('eye:minimize'),
});
