// The program's window: one bar on top, one view per space under it.
//
// Two things this shell exists for:
// 1. The discrete GPU. The browser renders the panel on Intel and a page
// cannot choose (measured all three powerPreference values ->
// Intel). An exe of our own can: with this switch the same machine
// renders on the NVIDIA card.
// 2. The four spaces as pages of one program, like Claude's own apps.
//
// The space that is on
// is a tab cut from the same cloth as the page under it. The page under it is
// not one flat colour -- the panel paints a gradient and a scene -- so the
// shell reads the colour off the panel's top edge and hands it to the tab.
const path = require('path');
const fs = require('fs');
const http = require('http');
const { app, BrowserWindow, WebContentsView, ipcMain, shell, session } = require('electron');
const SPACES = require('./spaces');
const eyeScheme = require('./eye-scheme');
eyeScheme.register();
let eyeWindow = null;

app.commandLine.appendSwitch('force_high_performance_gpu');

const ROOT = path.resolve(__dirname, '..');
const BAR_HEIGHT = 44;
const TITLE = '#08090c';
const CLOTH_FALLBACK = [11, 13, 16]; // the panel's --bg, until the edge is read

// Which panel this window belongs to (instance.py). Groo has one, and it keeps a profile folder of
// its own: the one-window lock lives in that folder, so another Electron app on the machine never
// takes this window's lock. An edition this file does not know opens nothing.
const EDITIONS = { programmers: 'groo' };
const EDITION = process.env.MINION_EDITION || 'programmers';
const KNOWN = Object.prototype.hasOwnProperty.call(EDITIONS, EDITION);
if (KNOWN && EDITIONS[EDITION]) app.setPath('userData', path.join(app.getPath('appData'), EDITIONS[EDITION]));
// A probe run (MINION_SHELL_PROBE, below) keeps a profile of its own: with the user's window open, the
// one-window lock would hand the probe over to it and the probe would measure nothing.
if (process.env.MINION_SHELL_PROBE) app.setPath('userData', path.join(app.getPath('appData'), `groo-probe-${EDITION}`));

// The panel writes its address to a file (instance.py), and the launcher names it
// (app_window.window_env). A window started by hand uses the default file.
function addressFile(edition) {
  const named = process.env[`MINION_PANEL_FILE_${edition.toUpperCase()}`];
  if (named) return named;
  if (edition === EDITION && process.env.MINION_PANEL_FILE) return process.env.MINION_PANEL_FILE;
  return edition === 'programmers' ? path.join(ROOT, 'panel-url.txt') : null;
}

// The window's own errors go to a log beside the panel's errors.log. Installed before anything
// else can fail.
if (KNOWN) {
  const own = addressFile(EDITION);
  require('./shell-errors').install({ dir: own ? path.dirname(own) : ROOT, app, edition: EDITION });
}

// run.py writes the panel's address (with its session token) on every start
// and removes it when the panel stops. Read it, never print it. null = the
// panel is not running -- a normal state, not an error: the window opens
// first and the panel may come up after it.
function panelUrl(edition = EDITION) {
  if (process.env.MINION_PANEL_URL) return process.env.MINION_PANEL_URL; // tests: a stand-in panel
  const file = addressFile(edition);
  if (!file) return null;
  try { return fs.readFileSync(file, 'utf8').trim() || null; } catch { return null; }
}

function answers(url) {
  return new Promise((done) => {
    const req = http.get(url, { timeout: 1500 }, (res) => { res.resume(); done(res.statusCode < 500); });
    req.on('timeout', () => { req.destroy(); done(false); });
    req.on('error', () => done(false));
  });
}

function sameOrigin(a, b) {
  try { return new URL(a).origin === new URL(b).origin; } catch { return false; }
}

// The panel listens to the user's voice, so it may use the microphone -- and nothing
// else may ask for anything.
function permissions(ses) {
  const panels = [...new Set(SPACES.filter((s) => s.panel).map((s) => s.panel))];
  const allowed = (wc, permission) => {
    if (permission !== 'media' || !wc) return false;
    return panels.some((edition) => { const panel = panelUrl(edition); return !!panel && sameOrigin(wc.getURL(), panel); });
  };
  ses.setPermissionRequestHandler((wc, permission, done) => done(allowed(wc, permission)));
  ses.setPermissionCheckHandler((wc, permission) => allowed(wc, permission));
}

// A space may only ever show its own origin. Anything else a page tries to
// open goes to the system browser, never into our window.
function fence(view) {
  const wc = view.webContents;
  wc.setWindowOpenHandler(({ url }) => {
    if (/^https?:/.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  wc.on('will-navigate', (e, url) => {
    if (!sameOrigin(url, wc.getURL())) {
      e.preventDefault();
      if (/^https?:/.test(url)) shell.openExternal(url);
    }
  });
}

function note(view, text) {
  view.webContents.loadFile(path.join(__dirname, 'placeholder.html'), { hash: text });
}

// A panel's space: wait for the panel, show it, and go back to waiting if
// it stops. Checked once a second; the check is a file read and one request.
// The window starts nothing: the panel starts the window, not the other way.
function followPanel(view, edition) {
  return follow(view, () => panelUrl(edition), () => false, 'Waiting for the panel to start…');
}

// The panel is told it sits inside this window: its profile and settings move to the bar, beside the
// keep-awake switch (ui/shellbar.js). In a browser it gets no such word and keeps them.
function withShell(url) {
  const at = url.indexOf('#');
  const head = at < 0 ? url : url.slice(0, at);
  const hash = at < 0 ? '' : url.slice(at);
  return `${head}${head.includes('?') ? '&' : '?'}shell=bar${hash}`;
}

function follow(view, urlOf, start, waiting) {
  let showing = null;
  note(view, waiting);
  let asked = false;
  const check = async () => {
    const url = urlOf();
    const up = url && (await answers(url));
    if (!up && !asked) {
      asked = true;
      if (start()) note(view, 'Starting…');
    }
    if (up && url !== showing) {
      showing = url;
      view.webContents.loadURL(withShell(url));
    } else if (!up && showing) {
      showing = null;
      note(view, waiting);
    }
  };
  check();
  const timer = setInterval(check, 1000);
  view.webContents.once('destroyed', () => clearInterval(timer));
  return () => !!showing;
}

function makeSpaceView(space) {
  // The panel gets one door, the terminal on Work (preload-panel.js, terminal.js).
  const door = space.source === 'panel' && space.panel === 'programmers' ? { preload: path.join(__dirname, 'preload-panel.js') } : {};
  const view = new WebContentsView({
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, ...door },
  });
  view.setBackgroundColor('#0b0d10');
  fence(view);
  if (space.source === 'panel') view.isLive = followPanel(view, space.panel);
  else { view.isLive = () => false; note(view, `${space.label} is not built yet.`); }
  return view;
}

// The colour of a view's top row between x0 and x1, averaged. Bounded: if a
// capture does not come back in a second, the tab keeps the colour it has.
// A capture can also fail (UnknownVizError while the window is minimised or hidden -- three in
// window-errors.log): it is caught on the promise itself, so one that fails after the
// timeout won the race is not left unhandled either.
async function edgeColour(view, x0, x1) {
  const width = Math.max(1, Math.round(x1 - x0));
  const shot = view.webContents.capturePage({ x: Math.round(x0), y: 0, width, height: 1 }).catch(() => null);
  const image = await Promise.race([shot, new Promise((r) => setTimeout(() => r(null), 1000))]);
  if (!image || image.isEmpty()) return null;
  const bmp = image.toBitmap(); // BGRA
  const sum = [0, 0, 0];
  const n = bmp.length / 4;
  for (let i = 0; i < bmp.length; i += 4) { sum[0] += bmp[i + 2]; sum[1] += bmp[i + 1]; sum[2] += bmp[i]; }
  return sum.map((v) => Math.round(v / n));
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1380, height: 900, minWidth: 900, minHeight: 600,
    backgroundColor: TITLE,
    title: 'Minions',
    icon: path.join(ROOT, 'assets', 'groo.ico'),
    titleBarStyle: 'hidden',
    titleBarOverlay: { color: TITLE, symbolColor: '#8a94a2', height: BAR_HEIGHT },
    webPreferences: {
      preload: path.join(__dirname, 'preload-bar.js'),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
    },
  });
  win.loadFile(path.join(__dirname, 'bar.html'));

  const linked = SPACES.filter((s) => s.linked && s.editions.includes(EDITION));
  const views = new Map(); // built on first open, then kept: switching back keeps its state
  let active = null;
  let tab = null; // the active tab's x-range in the bar, reported by the bar

  function layout() {
    const [w, h] = win.getContentSize();
    const v = views.get(active);
    if (v) v.setBounds({ x: 0, y: BAR_HEIGHT, width: w, height: h - BAR_HEIGHT });
  }

  async function matchCloth() {
    const v = views.get(active);
    if (!v || !tab) return;
    const rgb = (v.isLive() && (await edgeColour(v, tab.x0, tab.x1))) || CLOTH_FALLBACK;
    if (!win.isDestroyed()) win.webContents.send('spaces:cloth', rgb);
  }

  function open(id) {
    const space = linked.find((s) => s.id === id);
    if (!space || id === active) return;
    if (!views.has(id)) {
      views.set(id, makeSpaceView(space));
      win.contentView.addChildView(views.get(id));
    }
    for (const [key, v] of views) v.setVisible(key === id);
    active = id;
    layout();
    win.webContents.send('spaces:active', id);
  }

  // The window can be made again (second-instance, after it was closed): the last one's handlers go,
  // or handle() throws on the second and the new window never opens.
  ipcMain.removeHandler('spaces:list');
  ipcMain.removeAllListeners('spaces:open');
  ipcMain.removeAllListeners('spaces:tab');
  ipcMain.handle('spaces:list', () => ({
    spaces: linked.map(({ id, label }) => ({ id, label })),
    active,
  }));
  ipcMain.on('spaces:open', (_e, id) => open(id));
  ipcMain.on('spaces:tab', (_e, range) => { tab = range; matchCloth(); });
  win.on('resize', () => { layout(); matchCloth(); });

  // The panel's scene moves and its looks change colour; a slow re-read keeps
  // the seam closed without watching every frame.
  const clothTimer = setInterval(matchCloth, 3000);
  win.on('closed', () => clearInterval(clothTimer));

  // The bar's keep-awake switch, profile and settings: the bar has no token, so each press is asked of
  // the panel on screen, which does it through its own server (ui/shellbar.js). The calls are fixed
  // names here; nothing from the bar is ever run as code.
  const panelView = () => { const v = views.get(active); return v && v.isLive() ? v : null; };
  const ask = async (call) => {
    const v = panelView();
    if (!v) return null;
    try {
      return await v.webContents.executeJavaScript(`window.__grooShell ? window.__grooShell.${call}() : null`, true);
    } catch { return null; }
  };
  const tell = async () => { const state = await ask('awake'); if (state && !win.isDestroyed()) win.webContents.send('bar:awake', state); };
  const openIn = (call) => { const v = panelView(); ask(call); v?.webContents.focus(); };
  ipcMain.removeHandler('bar:awake');
  ipcMain.removeHandler('bar:awake-toggle');
  ipcMain.removeAllListeners('bar:settings');
  ipcMain.removeAllListeners('bar:profile');
  ipcMain.removeHandler('bar:eye');
  ipcMain.removeHandler('bar:eye-toggle');
  const eyeStatus = () => ({ on: !!eyeWindow && !eyeWindow.ball.isDestroyed() && eyeWindow.ball.isVisible() });
  ipcMain.handle('bar:eye', (e) => e.sender === win.webContents ? eyeStatus() : null);
  ipcMain.handle('bar:eye-toggle', (e) => {
    if (e.sender !== win.webContents) return null;
    if (!eyeWindow || eyeWindow.ball.isDestroyed()) {
      eyeWindow = require('./eye').start({ root: ROOT, settingsDir: path.dirname(addressFile(EDITION) || ROOT),
        panelUrl: () => panelUrl(EDITION), wake: () => { if (win.isMinimized()) win.restore(); } });
    } else eyeWindow.toggle();
    return eyeStatus();
  });
  win.on('closed', () => app.quit());
  ipcMain.handle('bar:awake', () => ask('awake'));
  ipcMain.handle('bar:awake-toggle', () => ask('toggleAwake'));
  ipcMain.on('bar:settings', () => openIn('settings'));
  ipcMain.on('bar:profile', () => openIn('profile'));
  // A slow re-read: the page's language and a change made elsewhere reach the bar.
  const awakeTimer = setInterval(tell, 4000);
  win.on('closed', () => clearInterval(awakeTimer));

  open(linked[0].id);
  win.probeIds = linked.map((s) => s.id);
  return win;
}

// MINION_SHELL_PROBE=<file.json>: open, wait, click through the spaces, write
// what the window shows, quit. No URLs are written.
async function probe(win, out) {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const bar = (js) => win.webContents.executeJavaScript(js);
  const report = { steps: [] };
  const look = async (label) => {
    const [view] = win.contentView.children.filter((v) => v.getVisible());
    report.steps.push({
      label,
      barSays: await bar(`document.querySelector('[aria-current]')?.dataset.id`),
      cloth: await bar(`getComputedStyle(document.documentElement).getPropertyValue('--cloth')`),
      tabBg: await bar(`getComputedStyle(document.querySelector('[aria-current]')).backgroundColor`),
      live: view.isLive(),
      page: view.isLive()
        ? await view.webContents.executeJavaScript(`!!document.querySelector('canvas')`).then((c) => (c ? 'panel' : 'panel?'))
        : await view.webContents.executeJavaScript(`document.getElementById('t')?.textContent`),
    });
  };
  await wait(Number(process.env.MINION_SHELL_PROBE_WAIT || 9000));
  await look('start');
  const ids = win.probeIds || [];
  for (const id of [...ids.slice(1), ids[0]]) {
    await bar(`document.querySelector('[data-id="${id}"]').click()`);
    await wait(3500);
    await look(id);
  }
  fs.writeFileSync(out, JSON.stringify(report, null, 1));
  app.quit();
}

// One window. The panel opens it on every start and from the tray; a second
// launch hands over to the window that is already open and leaves.
if (!KNOWN || !app.requestSingleInstanceLock()) {
  app.quit();
} else {
  // The panel's own window, by name -- not whichever window happens to be first.
  let panel = null;
  app.on('second-instance', () => {
    if (!app.isReady()) return;
    if (!panel || panel.isDestroyed()) {
      panel = createWindow();
      return;
    }
    if (panel.isMinimized()) panel.restore();
    panel.show();
    panel.focus();
  });
  app.whenReady().then(() => {
    permissions(session.defaultSession);
    // The terminal on Work: for the panel only, checked by its address on every call.
    require('./terminal').install({
      ipcMain, app,
      isPanel: (wc) => { const panel = panelUrl('programmers'); return !!panel && sameOrigin(wc.getURL(), panel); },
    });
    const win = panel = createWindow();
    if (process.env.MINION_SHELL_PROBE) probe(win, process.env.MINION_SHELL_PROBE);
  });
}
app.on('window-all-closed', () => app.quit());
app.on('will-quit', () => require('electron').globalShortcut.unregisterAll());
