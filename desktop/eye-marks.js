// The eye's marks on the user's real screen.
//
// The minion answers from ONE picture and may mark places on it (eye.MARK_NOTE): 0..1 of the picture,
// checked on the panel (eye_contract.marks_to_show) before they reach here. This turns them into places
// on the screen, and draws them on a window of their own over that display:
// * never takes the mouse or the focus: every press goes through to their program (click-through, not
// focusable), and it is kept out of every picture (content protection) -- the next look sees the user's
// screen, not our marks on it;
// * only on the picture it was drawn from: a screen whose shape is not the picture's, a window that
// moved, changed size, was minimised or closed since the picture -- nothing is drawn, and marks
// already drawn go (watched while they show). A mark is not drawn "somewhere near";
// * gone on its own after a while, and at once when a new question starts, the conversation or the
// minion changes, or the picture is older than the panel lets it be pointed at;
// * display only: nothing here clicks or types. Moving the mouse is another road, through
// the action gate, with the user's yes and a way back.
'use strict';

const path = require('path');

const SHOW_MS = 30_000;       // how long marks stay when nothing ends them sooner
const WATCH_MS = 700;         // how often a marked window is asked where it is
const TTL_MS = 120_000;       // eye_contract.OBSERVATION_TTL: a picture older than this is not pointed at
const SHAPE = 0.01;           // a picture and what it shows may differ this much in shape (1 %)
const SIZE_PX = 4;            //... and a window's picture and the window this much in real pixels
const MOVED_PX = 2;           // a window that moved more than this since the picture is another place

const sameRect = (a, b, px = MOVED_PX) => !!a && !!b && Math.abs(a.x - b.x) <= px && Math.abs(a.y - b.y) <= px
  && Math.abs(a.w - b.w) <= px && Math.abs(a.h - b.h) <= px;
// The same window's owner, still alive (winrect.py `life`): a size that matches is not a
// window that is the same. Either side not knowing is a doubt, and on a doubt nothing is pointed at.
const sameLife = (a, b) => !!a && !!b && typeof a.life === 'string' && a.life.length > 0 && a.life === b.life;
const sameShape = (w1, h1, w2, h2) => w1 > 0 && h1 > 0 && w2 > 0 && h2 > 0 && Math.abs(w1 / h1 - w2 / h2) <= SHAPE * (w2 / h2);

// The window's number, from the capture source's id ("window:<handle>:<n>"); the only thing asked about.
function handleOf(sourceId) {
  const m = /^window:(\d+):/.exec(String(sourceId || ''));
  const n = m ? Number(m[1]) : NaN;
  return Number.isSafeInteger(n) && n > 0 ? n : null;
}

// Marks, 0..1 of the picture, to places on the display the overlay covers (DIP, from its top-left).
// Returns only the marks that fall on that display: one past its edge is not drawn half on another. A
// point on the line between two displays belongs to the one it starts (x = width is the next one's 0).
function toDisplay(marks, rect, display) {
  const d = display.bounds;
  const out = [];
  marks.forEach((m, i) => {
    const x = rect.x + m.x * rect.width - d.x;
    const y = rect.y + m.y * rect.height - d.y;
    const w = m.type === 'box' ? m.w * rect.width : 0;
    const h = m.type === 'box' ? m.h * rect.height : 0;
    if (x < 0 || y < 0 || (w ? x + w > d.width : x >= d.width) || (h ? y + h > d.height : y >= d.height)) return;
    out.push({ type: m.type, x, y, w, h, label: String(m.label || '').slice(0, 80), n: i + 1 });
  });
  return out;
}

// A picture that spans two displays has marks on both (a single overlay on the display that
// matched most would drop the other's). One entry per display that has any, in the displays' order; each
// mark keeps its number from the whole answer, so on the right screen is still the second step.
// A box across the line between two is drawn on neither -- not half of it twice.
function byDisplay(marks, rect, displays) {
  const out = [];
  for (const display of displays) {
    const drawn = toDisplay(marks, rect, display);
    if (drawn.length) out.push({ display, drawn });
  }
  return out;
}

// where(handle) -> {x, y, w, h} in real pixels, or null (the panel's winrect.py).
// watchPress(on): the light's press watch on the panel (presses.py) -- on while the light shows.
function makeMarks({ root, lang = 'en', where, style = () => 'steps', watchPress = () => {} }) {
  const { BrowserWindow, screen, session } = require('electron');   // here: the numbers above are tested without it
  const wins = new Map();                            // display id -> its overlay (one per display)
  let timer = null;
  let watch = null;
  let seq = 0;
  const last = { drawn: 0, why: '', at: null };      // for the probe: numbers and a word, never the words

  function overlay(displayId) {
    const had = wins.get(displayId);
    if (had && !had.isDestroyed()) return had;
    const ses = session.fromPartition('eye-marks');
    ses.setPermissionRequestHandler((_wc, _p, done) => done(false));
    ses.setPermissionCheckHandler(() => false);
    const win = new BrowserWindow({
      frame: false, transparent: true, resizable: false, movable: false, focusable: false, alwaysOnTop: true,
      skipTaskbar: true, show: false, hasShadow: false, backgroundColor: '#00000000', enableLargerThanScreen: true,
      webPreferences: { preload: path.join(__dirname, 'preload-marks.js'), partition: 'eye-marks',
        contextIsolation: true, nodeIntegration: false, sandbox: true },
    });
    win.setAlwaysOnTop(true, 'screen-saver');
    win.setIgnoreMouseEvents(true);
    win.setContentProtection(true);
    win.loadFile(path.join(__dirname, 'eye-marks.html'), { query: { lang } });
    win.on('closed', () => { if (wins.get(displayId) === win) wins.delete(displayId); });
    wins.set(displayId, win);
    return win;
  }

  const live = () => [...wins.values()].filter((w) => !w.isDestroyed());

  function clear(why = 'cleared') {
    seq++;
    clearTimeout(timer);
    clearInterval(watch);
    timer = watch = null;
    if (last.drawn) last.why = why;
    if (last.drawn && last.style === 'light') watchPress(false);
    last.drawn = 0;
    last.at = null;
    for (const win of live()) {
      if (!win.isVisible()) continue;
      win.webContents.send('marks:clear');
      win.hide();
    }
  }

  // Where the picture's content is on the screen now (DIP), or why not.
  async function place(seen) {
    if (seen.kind === 'region') {
      const d = screen.getAllDisplays().find((x) => String(x.id) === String(seen.display));
      const r = seen.region;
      if (!d || !r) return { why: 'gone' };
      if (!sameShape(seen.width, seen.height, r.w, r.h)) return { why: 'shape' };
      return { rect: { x: d.bounds.x + r.x, y: d.bounds.y + r.y, width: r.w, height: r.h } };
    }
    if (seen.kind === 'screen') {
      const d = screen.getAllDisplays().find((x) => String(x.id) === String(seen.display));
      if (!d) return { why: 'gone' };
      if (!sameShape(seen.width, seen.height, d.bounds.width, d.bounds.height)) return { why: 'shape' };
      return { rect: d.bounds };
    }
    if (!seen.handle || !seen.rect) return { why: 'unknown' };
    const now = await where(seen.handle);
    if (!now) return { why: 'gone' };
    if (!sameLife(now, seen.rect)) return { why: 'another' };
    if (!sameRect(now, seen.rect)) return { why: 'moved' };
    // The picture is the window's inside or its whole frame, depending on the program (winrect.py): the
    // one its size matches. Neither -- nothing is drawn.
    const fits = [now.client, now].find((b) => b && Math.abs(b.w - seen.width) <= SIZE_PX && Math.abs(b.h - seen.height) <= SIZE_PX);
    if (!fits) return { why: 'size' };
    return { rect: screen.screenToDipRect(null, { x: fits.x, y: fits.y, width: fits.w, height: fits.h }), now };
  }

  // The answer's marks, over the picture they belong to. { ok, drawn } or { ok: false, why }.
  async function show(envelope, seen) {
    clear('replaced');
    const mine = seq;
    const marks = envelope && Array.isArray(envelope.annotations) ? envelope.annotations : [];
    const refuse = (why) => { last.why = why; last.at = null; return { ok: false, why }; };
    if (!marks.length) return refuse('none');
    if (!seen || !envelope.observation_id || envelope.observation_id !== seen.id) return refuse('picture');
    if (Date.now() - seen.at > TTL_MS) return refuse('old');
    const at = await place(seen);
    if (mine !== seq) return refuse('cancelled');
    if (!at.rect) return refuse(at.why);
    const parts = byDisplay(marks, at.rect, screen.getAllDisplays());
    if (!parts.length) return refuse('off-screen');
    const look = style();
    for (const { display, drawn } of parts) {
      const w = overlay(display.id);
      w.setBounds(display.bounds);
      const draw = () => {
        if (mine !== seq || w.isDestroyed()) return;
        w.webContents.send('marks:draw', { marks: drawn, style: look, width: display.bounds.width,
          height: display.bounds.height });
        w.showInactive();
      };
      if (w.webContents.isLoading()) w.webContents.once('did-finish-load', draw); else draw();
    }
    last.drawn = parts.reduce((n, p) => n + p.drawn.length, 0);
    last.style = look;
    last.why = '';
    // The light: any press anywhere ends it, and the screen is as it was.
    if (look === 'light') watchPress(true);
    last.at = { display: parts[0].display.id, displays: parts.map((p) => p.display.id),
      marks: parts.flatMap(({ display, drawn }) => drawn.map((m) => ({ type: m.type, n: m.n,
        x: Math.round(m.x + display.bounds.x), y: Math.round(m.y + display.bounds.y),
        w: Math.round(m.w), h: Math.round(m.h) }))) };
    const left = TTL_MS - (Date.now() - seen.at);
    timer = setTimeout(() => clear('timeout'), Math.max(0, Math.min(SHOW_MS, left)));
    if (seen.kind === 'window') {
      watch = setInterval(async () => {
        const now = await where(seen.handle);
        if (mine === seq && (!sameLife(now, seen.rect) || !sameRect(now, seen.rect))) clear('moved');
      }, WATCH_MS);
    }
    return { ok: true, drawn: last.drawn };
  }

  // Every overlay's capture id: none of them is offered as a thing to look at.
  const mediaId = () => live().map((w) => w.getMediaSourceId());
  // window(): the first display's overlay, for the probe; windows(): all of them.
  const windows = () => live();
  return { show, clear, mediaId, last, window: () => live()[0] || null, windows };
}

module.exports = { makeMarks, handleOf, toDisplay, byDisplay, sameRect, sameLife, sameShape };
