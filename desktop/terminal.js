// The real terminal on the Work page: a shell the user types into, like the Terminal panel in
// Claude's app. It sits beside the work, with its tabs on its edge.
//
// The shell lives here, in the window's own process, through node-pty (N-API prebuilds, no rebuild). The panel page reaches it through preload-panel.js, and only the panel:
// every message is checked against the panel's own address, so no other page in the window -- a site
// the browser on Work shows is a frame inside the panel, with an origin of its own -- can start one.
//
// Honest limit: the panel is the trust line. A script running in the panel's own origin could start a
// shell; what keeps one from getting there is the panel's policy (no inline script, nothing from
// anywhere else -- server.py), not this file.
//
// Quitting: the app waits for every shell to end before it goes. Quitting with a live pty crashed
// Electron (0xC0000374, measured on the probe), so before-quit kills them and waits.
const fs = require('fs');
const os = require('os');
const path = require('path');

const MAX = 8;                 // shells at once, all windows together
const QUIT_WAIT_MS = 3000;

function shellPath() {
  const seven = path.join(process.env.ProgramFiles || 'C:\\Program Files', 'PowerShell', '7', 'pwsh.exe');
  if (fs.existsSync(seven)) return { file: seven, name: 'pwsh' };
  return { file: 'powershell.exe', name: 'powershell' };
}

// A folder the page asked for, if it is a real folder; their home otherwise.
function startIn(asked) {
  try {
    if (typeof asked === 'string' && path.isAbsolute(asked) && fs.statSync(asked).isDirectory()) return asked;
  } catch { /* not a folder */ }
  return os.homedir();
}

// `pty` is for the tests (tests/test_terminal_shell.mjs): a stand-in with node-pty's spawn.
function install({ ipcMain, app, isPanel, pty = null }) {
  if (!pty) { try { pty = require('node-pty'); } catch { pty = null; } }
  const shells = new Map();     // id -> { proc, owner, ended }
  let next = 1;

  // The panel's own document, its main frame: not a frame inside it (the browser on Work's pages).
  const allowed = (e) => !!pty && (!e.senderFrame || e.senderFrame === e.sender.mainFrame) && isPanel(e.sender);

  ipcMain.handle('term:available', (e) => allowed(e));
  ipcMain.handle('term:create', (e, opts = {}) => {
    if (!allowed(e)) return { ok: false, why: 'unavailable' };
    if (shells.size >= MAX) return { ok: false, why: 'too-many' };
    const { file, name } = shellPath();
    const cols = Math.max(20, Math.min(400, Number(opts.cols) || 100));
    const rows = Math.max(5, Math.min(200, Number(opts.rows) || 30));
    const proc = pty.spawn(file, ['-NoLogo'], { name: 'xterm-256color', cols, rows, cwd: startIn(opts.cwd), env: process.env, useConpty: true });
    const id = next++;
    const owner = e.sender;
    const entry = { proc, owner, ended: null };
    entry.ended = new Promise((done) => proc.onExit(({ exitCode }) => {
      shells.delete(id);
      if (!owner.isDestroyed()) owner.send('term:exit', { id, code: exitCode });
      done();
    }));
    proc.onData((data) => { if (!owner.isDestroyed()) owner.send('term:data', { id, data }); });
    shells.set(id, entry);
    watch(owner);
    return { ok: true, id, shell: name };
  });

  // A page that goes takes its shells with it: closed (destroyed), or reloaded or moved on (a new
  // document in the same webContents -- did-navigate is the main frame's, not the browser's frames).
  const watched = new WeakSet();
  function watch(owner) {
    if (watched.has(owner)) return;
    watched.add(owner);
    const end = () => { for (const s of shells.values()) if (s.owner === owner) { try { s.proc.kill(); } catch { /* gone */ } } };
    owner.on('did-navigate', end);
    owner.once('destroyed', end);
  }

  const mine = (e, id) => {
    const s = shells.get(Number(id));
    return s && s.owner === e.sender ? s : null;
  };
  ipcMain.on('term:write', (e, id, data) => { if (typeof data === 'string' && data.length <= 65536) mine(e, id)?.proc.write(data); });
  ipcMain.on('term:resize', (e, id, cols, rows) => {
    const s = mine(e, id);
    if (s && cols >= 2 && rows >= 1) s.proc.resize(Math.min(400, Math.floor(cols)), Math.min(200, Math.floor(rows)));
  });
  ipcMain.on('term:kill', (e, id) => mine(e, id)?.proc.kill());

  let leaving = false;
  app.on('before-quit', (event) => {
    if (leaving || !shells.size) return;
    event.preventDefault();
    leaving = true;
    const ends = [...shells.values()].map((s) => { try { s.proc.kill(); } catch { /* already gone */ } return s.ended; });
    Promise.race([Promise.all(ends), new Promise((r) => setTimeout(r, QUIT_WAIT_MS))]).then(() => app.quit());
  });

  return { count: () => shells.size };
}

module.exports = { install, startIn, shellPath };
