// A part of the screen for the eye to look at (Clicky study C2). The user drags a
// rectangle over the display the mouse is on; the eye's picture is then that rectangle only -- the rest of
// the screen does not go. The rectangle is kept in the display's own places (DIP, from its corner), so the
// marks of an answer come back to it (eye-marks.js).
//
// The window that takes the drag is ours for that moment only: it covers one display, takes the mouse and
// Escape, is kept out of every picture, and closes on the drag's end, on Escape or a right press, or after
// a minute with nothing done. Nothing is taken while it is open.
'use strict';

const path = require('path');

const WAIT_MS = 60_000;
const SMALLEST = 16;          // a drag smaller than this (DIP) is a slip, not a part of the screen

// words: { hint } -- in their language. Resolves { display, x, y, w, h } or null.
function pickRegion({ words = {}, lang = 'en' } = {}) {
  const { BrowserWindow, ipcMain, screen, session } = require('electron');
  const display = screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
  const ses = session.fromPartition('eye-region');
  ses.setPermissionRequestHandler((_wc, _p, done) => done(false));
  ses.setPermissionCheckHandler(() => false);
  const win = new BrowserWindow({
    ...display.bounds, frame: false, transparent: true, resizable: false, movable: false, alwaysOnTop: true,
    skipTaskbar: true, show: false, hasShadow: false, backgroundColor: '#00000000', enableLargerThanScreen: true,
    webPreferences: { preload: path.join(__dirname, 'preload-region.js'), partition: 'eye-region',
      contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.setAlwaysOnTop(true, 'screen-saver');
  win.setContentProtection(true);
  win.loadFile(path.join(__dirname, 'eye-region.html'), { query: { lang } });
  return new Promise((resolve) => {
    let done = false;
    const finish = (value) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      ipcMain.removeListener('region:done', onDone);
      if (!win.isDestroyed()) win.close();
      resolve(value);
    };
    const onDone = (e, r) => {
      if (win.isDestroyed() || e.sender !== win.webContents) return;
      const ok = r && [r.x, r.y, r.w, r.h].every(Number.isFinite) && r.w >= SMALLEST && r.h >= SMALLEST;
      if (!ok) return finish(null);
      // Inside the display, whole DIP.
      const x = Math.max(0, Math.round(r.x)), y = Math.max(0, Math.round(r.y));
      const w = Math.min(display.bounds.width - x, Math.round(r.w)), h = Math.min(display.bounds.height - y, Math.round(r.h));
      finish(w >= SMALLEST && h >= SMALLEST ? { display: String(display.id), x, y, w, h } : null);
    };
    ipcMain.on('region:done', onDone);
    const timer = setTimeout(() => finish(null), WAIT_MS);
    win.on('closed', () => finish(null));
    win.webContents.once('did-finish-load', () => {
      win.webContents.send('region:words', { hint: String(words.hint || '') });
      win.show();
      win.focus();
    });
  });
}

module.exports = { pickRegion, SMALLEST };
