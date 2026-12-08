# JobHunter Interview Desktop

Electron wrapper for the global interview overlay.

## Development

```powershell
cd D:\chrome_moni\desktop
npm install
npm start
```

The client loads the local JobHunter Web app at `http://127.0.0.1:8765`.
Set `JOBHUNTER_WEB_URL` to override it.

## Protocol

The Web interview page launches:

```text
jobhunter://interview/start?session=<uuid>
```

## Global shortcuts

- `Ctrl+Shift+Space`: focus the model command input.
- `Ctrl+Shift+P`: pause/resume recording.
- `Ctrl+Shift+T`: expand/collapse the overlay.

The overlay is a normal visible, always-on-top Windows window. It does not
attempt to hide from screen sharing or recording software.
