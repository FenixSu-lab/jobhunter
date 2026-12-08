const { app, BrowserWindow, desktopCapturer, globalShortcut, ipcMain, session } = require("electron");
const path = require("path");

const APP_URL = process.env.JOBHUNTER_WEB_URL || "http://127.0.0.1:8765";
let mainWindow = null;

if (process.env.JOBHUNTER_ELECTRON_DEBUG_PORT) {
  app.commandLine.appendSwitch(
    "remote-debugging-port",
    process.env.JOBHUNTER_ELECTRON_DEBUG_PORT
  );
}

if (process.defaultApp && process.argv.length >= 2) {
  app.setAsDefaultProtocolClient("jobhunter", process.execPath, [path.resolve(process.argv[1])]);
} else {
  app.setAsDefaultProtocolClient("jobhunter");
}

function sessionFromArgv(argv) {
  const value = (argv || []).find((item) => item.startsWith("jobhunter://"));
  if (!value) return "";
  try {
    const parsed = new URL(value);
    return parsed.searchParams.get("session") || "";
  } catch (_) {
    return "";
  }
}

function createWindow(sessionId = "") {
  const overlay = Boolean(sessionId);
  if (mainWindow && !mainWindow.isDestroyed()) {
    if (overlay) {
      const url = `${APP_URL}/?overlay=1&session=${encodeURIComponent(sessionId)}`;
      mainWindow.loadURL(url);
      mainWindow.setBounds({ width: 760, height: 230 });
      mainWindow.setAlwaysOnTop(true, "screen-saver");
      mainWindow.show();
    }
    return mainWindow;
  }

  mainWindow = new BrowserWindow({
    width: overlay ? 760 : 1280,
    height: overlay ? 230 : 850,
    minWidth: overlay ? 560 : 980,
    minHeight: overlay ? 100 : 650,
    frame: !overlay,
    transparent: overlay,
    resizable: true,
    alwaysOnTop: overlay,
    skipTaskbar: false,
    hasShadow: !overlay,
    backgroundColor: overlay ? "#00000000" : "#f4f5ef",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false
    }
  });

  if (overlay) {
    mainWindow.setAlwaysOnTop(true, "screen-saver");
    mainWindow.loadURL(`${APP_URL}/?overlay=1&session=${encodeURIComponent(sessionId)}`);
  } else {
    mainWindow.loadURL(`${APP_URL}/#interviews`);
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
  return mainWindow;
}

function registerCaptureHandler() {
  session.defaultSession.setDisplayMediaRequestHandler(
    async (_request, callback) => {
      try {
        const sources = await desktopCapturer.getSources({
          types: ["screen", "window"],
          fetchWindowIcons: false
        });
        if (!sources.length) return callback(null);
        const preferred = sources.find((source) => source.name.includes("Entire Screen")) || sources[0];
        callback({ video: preferred, audio: "loopback" });
      } catch (_) {
        callback(null);
      }
    },
    { useSystemPicker: true }
  );
  session.defaultSession.setPermissionRequestHandler((_contents, permission, callback) => {
    callback(["media", "display-capture"].includes(permission));
  });
}

app.whenReady().then(() => {
  registerCaptureHandler();
  createWindow(sessionFromArgv(process.argv));

  globalShortcut.register("CommandOrControl+Shift+Space", () => {
    mainWindow?.webContents.send("interview:focus-command");
  });
  globalShortcut.register("CommandOrControl+Shift+P", () => {
    mainWindow?.webContents.send("interview:toggle-pause");
  });
  globalShortcut.register("CommandOrControl+Shift+T", () => {
    mainWindow?.webContents.send("interview:toggle-expanded");
  });

  app.on("activate", () => {
    if (!mainWindow) createWindow("");
  });
});

app.on("second-instance", (_event, argv) => {
  createWindow(sessionFromArgv(argv));
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});

app.on("will-quit", () => globalShortcut.unregisterAll());

ipcMain.on("interview:set-expanded", (_event, expanded) => {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const bounds = mainWindow.getBounds();
  mainWindow.setBounds({
    x: bounds.x,
    y: bounds.y,
    width: Math.max(560, bounds.width),
    height: expanded ? 660 : 230
  });
});
