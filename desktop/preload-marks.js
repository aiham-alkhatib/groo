// The marks' page's only door to the shell (eye-marks.js): it is told what to draw and when to stop.
// It says nothing back, and it has no way to the panel, the bubble, or the mouse.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('marks', {
  onDraw: (fn) => ipcRenderer.on('marks:draw', (_e, what) => fn(what)),
  onClear: (fn) => ipcRenderer.on('marks:clear', () => fn()),
});
