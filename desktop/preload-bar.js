// The bar's only door to the shell: list the spaces, switch, hear which is on,
// say where the active tab sits, and hear the colour of the page under it.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('shell', {
  spaces: () => ipcRenderer.invoke('spaces:list'),
  open: (id) => ipcRenderer.send('spaces:open', id),
  onActive: (fn) => ipcRenderer.on('spaces:active', (_e, id) => fn(id)),
  tabAt: (x0, x1) => ipcRenderer.send('spaces:tab', { x0, x1 }),
  onCloth: (fn) => ipcRenderer.on('spaces:cloth', (_e, rgb) => fn(rgb)),
  // The keep-awake eye, the profile and the settings: the panel does the work.
  eye: () => ipcRenderer.invoke('bar:eye'),
  toggleEye: () => ipcRenderer.invoke('bar:eye-toggle'),
  awake: () => ipcRenderer.invoke('bar:awake'),
  toggleAwake: () => ipcRenderer.invoke('bar:awake-toggle'),
  onAwake: (fn) => ipcRenderer.on('bar:awake', (_e, state) => fn(state)),
  settings: () => ipcRenderer.send('bar:settings'),
  profile: () => ipcRenderer.send('bar:profile'),
});
