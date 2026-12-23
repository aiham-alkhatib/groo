// The region page's only door (eye-region.js): it is told the hint, and says the rectangle -- or null.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('region', {
  onWords: (fn) => ipcRenderer.on('region:words', (_e, w) => fn(w)),
  done: (r) => ipcRenderer.send('region:done', r && { x: Number(r.x), y: Number(r.y), w: Number(r.w), h: Number(r.h) }),
});
