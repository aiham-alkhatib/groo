// The panel page's door into the window: the terminal on Work (terminal.js). Nothing else: no file
// access, no shell of its own choosing, no other channel. The window checks every call against the panel's address as well, so
// these doors exist only where the panel is.
const { contextBridge, ipcRenderer } = require('electron');

const listeners = { data: new Set(), exit: new Set() };
ipcRenderer.on('term:data', (_e, msg) => { for (const fn of listeners.data) fn(msg); });
ipcRenderer.on('term:exit', (_e, msg) => { for (const fn of listeners.exit) fn(msg); });

contextBridge.exposeInMainWorld('grooTerminal', {
  available: () => ipcRenderer.invoke('term:available'),
  create: (opts) => ipcRenderer.invoke('term:create', { cols: opts?.cols, rows: opts?.rows, cwd: opts?.cwd }),
  write: (id, data) => ipcRenderer.send('term:write', id, String(data)),
  resize: (id, cols, rows) => ipcRenderer.send('term:resize', id, cols, rows),
  kill: (id) => ipcRenderer.send('term:kill', id),
  onData: (fn) => { listeners.data.add(fn); return () => listeners.data.delete(fn); },
  onExit: (fn) => { listeners.exit.add(fn); return () => listeners.exit.delete(fn); },
});
