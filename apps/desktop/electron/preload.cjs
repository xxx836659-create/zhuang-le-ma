const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('installer', {
  getSystemInfo: () => ipcRenderer.invoke('system:info'),
  chooseDirectory: () => ipcRenderer.invoke('installer:choose-directory'),
  run: (request) => ipcRenderer.invoke('installer:run', request),
  cancel: (jobId) => ipcRenderer.invoke('installer:cancel', jobId),
  onLog: (listener) => {
    const handler = (_event, payload) => listener(payload);
    ipcRenderer.on('installer:log', handler);
    return () => ipcRenderer.removeListener('installer:log', handler);
  },
  onDone: (listener) => {
    const handler = (_event, payload) => listener(payload);
    ipcRenderer.on('installer:done', handler);
    return () => ipcRenderer.removeListener('installer:done', handler);
  },
});
