const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("interviewDesktop", {
  setExpanded(expanded) {
    ipcRenderer.send("interview:set-expanded", Boolean(expanded));
  },
  onFocusCommand(callback) {
    const listener = () => callback();
    ipcRenderer.on("interview:focus-command", listener);
    return () => ipcRenderer.removeListener("interview:focus-command", listener);
  },
  onTogglePause(callback) {
    const listener = () => callback();
    ipcRenderer.on("interview:toggle-pause", listener);
    return () => ipcRenderer.removeListener("interview:toggle-pause", listener);
  },
  onToggleExpanded(callback) {
    const listener = () => callback();
    ipcRenderer.on("interview:toggle-expanded", listener);
    return () => ipcRenderer.removeListener("interview:toggle-expanded", listener);
  }
});
