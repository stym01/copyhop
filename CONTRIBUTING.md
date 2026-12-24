# Contributing

Bug reports with your phone model, Android version and steps are the most useful thing you can send.

## Run from source (Windows)

```powershell
git clone https://github.com/stym01/copyhop; cd copyhop
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw pc\copyhop.pyw
```

## Build

- **Phone app:** `bash android/build.sh` (Git Bash, JDK 17+). The first run downloads Google's build packages into `sdk/`. No Android Studio or Gradle. It creates a signing key in `android/`; keep it, because Android refuses updates signed with another key.
- **Installer:** `.venv\Scripts\pip install pyinstaller`, install [Inno Setup 6](https://jrsoftware.org/isinfo.php), then `powershell -ExecutionPolicy Bypass -File scripts\build-windows.ps1`.

## Test

`.venv\Scripts\python tests\test_server.py` checks the server over real sockets with a fake clipboard. `tests\test_far.py` checks the internet path through a real Cloudflare tunnel. `tests\test_android.py` drives the phone app on an emulator (CI runs it on Android 10, 13 and 15). `tests\test_winclip.py` briefly uses your real clipboard and puts it back.

## Layout

`pc/` is the Windows app: `server.py` (API), `winclip.py` (clipboard), `store.py` (history), `tunnel.py` (internet), `control.py` (phone control), `ui.html` (the screen, shared with the phone). `android/` is the phone app in plain Java.
