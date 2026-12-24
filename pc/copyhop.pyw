"""CopyHop for Windows. Run with no arguments to start (or bring up) the app.

  copyhop.pyw            start in the tray, or open the window if already running
  copyhop.pyw --quiet    start in the tray without opening a window (used at login)
  copyhop.pyw --pair     open the pairing page
  copyhop.pyw --send F.. send files to the phone (used by Explorer's Send to menu)
  copyhop.pyw --cleanup  remove shortcuts and the login entry (used by the uninstaller)
"""
import ctypes
import json
import logging
import logging.handlers
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
import winreg

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store as st  # noqa: E402

cfg = st.Config()
BASE = f"http://127.0.0.1:{cfg.ui_port}"


def call(path, body=None, timeout=5):
    req = urllib.request.Request(BASE + path, headers={"X-Key": cfg.local_key},
                                 data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
SEND_TO = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\SendTo", "Phone (CopyHop).lnk")


def command(*args):
    """How to start this app again, packaged or from source."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    exe = sys.executable.replace("python.exe", "pythonw.exe")
    return [exe, os.path.abspath(__file__), *args]


def startup(on=None):
    """Start with Windows: read the setting, or change it."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, "CopyHop", 0, winreg.REG_SZ, subprocess.list2cmdline(command("--quiet")))
        elif on is False:
            try:
                winreg.DeleteValue(k, "CopyHop")
            except OSError:
                pass
        try:
            return bool(winreg.QueryValueEx(k, "CopyHop")[0])
        except OSError:
            return False


def add_send_to():
    import pythoncom
    from win32com.client import Dispatch
    pythoncom.CoInitialize()
    exe, *args = command("--send")
    link = Dispatch("WScript.Shell").CreateShortcut(SEND_TO)
    link.TargetPath, link.Arguments = exe, subprocess.list2cmdline(args)
    link.IconLocation = str(st.HERE / "copyhop.ico")
    link.Save()


def running():
    try:
        return bool(call("/api/status", timeout=1.5))
    except Exception:
        return False


def message(text, title="CopyHop"):
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x40 | 0x10000)


def browsers():
    """Chromium browsers that can show a page as a plain app window, the default one first."""
    known = {"brave": r"BraveSoftware\Brave-Browser\Application\brave.exe",
             "chrome": r"Google\Chrome\Application\chrome.exe",
             "msedge": r"Microsoft\Edge\Application\msedge.exe"}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations"
                                                      r"\UrlAssociations\http\UserChoice") as k:
            default = winreg.QueryValueEx(k, "ProgId")[0].lower()
    except OSError:
        default = ""
    for name in sorted(known, key=lambda n: n not in default):
        for root in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            p = os.path.join(os.environ.get(root, ""), known[name])
            if os.path.exists(p):
                yield p
                break


def find_window():
    import win32gui
    hits = []

    def look(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h) == "CopyHop" \
                and win32gui.GetClassName(h).startswith("Chrome_WidgetWin"):
            hits.append(h)
    win32gui.EnumWindows(look, None)
    return hits


def open_window(page=""):
    import win32con
    import win32gui
    before = find_window()
    if before and not page:
        try:
            win32gui.ShowWindow(before[0], win32con.SW_RESTORE)
            ctypes.windll.user32.keybd_event(0x12, 0, 2, 0)  # lets us take the foreground
            win32gui.SetForegroundWindow(before[0])
            return
        except Exception:
            pass
    url = f"{BASE}/open?k={cfg.local_key}" + (f"&page={page}" if page else "")
    for exe in browsers():
        subprocess.Popen([exe, f"--app={url}", "--window-size=470,780"])
        for _ in range(40):  # a broken browser exits without a window, so try the next one
            time.sleep(0.2)
            if set(find_window()) - set(before):
                return
    webbrowser.open(url)


def icon_image(on=True):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (128, 128))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, 124, 124), 30, fill=(15, 118, 110) if on else (110, 118, 120))
    d.rounded_rectangle((26, 40, 74, 100), 9, outline="white", width=9)
    d.rounded_rectangle((56, 26, 104, 86), 9, fill="white")
    return im


def main():
    args = sys.argv[1:]
    if args == ["--cleanup"]:
        startup(False)
        if os.path.exists(SEND_TO):
            os.unlink(SEND_TO)
        return
    if args[:1] == ["--send"]:
        files = [a for a in args[1:] if os.path.isfile(a)]
        if not files:
            return message("Folders can't be sent directly. Zip the folder first, then send the zip.")
        if not running():
            return message("CopyHop isn't running. Open it from the Start menu and try again.")
        r = call("/api/sendpaths", {"paths": files}, 30)
        if not r["phones"]:
            message("Your phone isn't connected right now. It will get this when it reconnects.")
        return
    if running():
        return None if "--quiet" in args else open_window(page="pair" if "--pair" in args else "")

    log = logging.handlers.RotatingFileHandler(st.DATA / "copyhop.log", maxBytes=500_000, backupCount=1, encoding="utf8")
    logging.basicConfig(level=logging.INFO, handlers=[log], format="%(asctime)s %(levelname)s %(message)s")

    import pystray
    from server import Server
    from winclip import Clipboard

    if "installed" not in cfg.d:  # first start: be ready after every login without asking anything
        cfg.d["installed"] = True
        cfg.save()
        startup(True)
    try:
        add_send_to()
    except Exception:
        logging.exception("send to")

    icon = pystray.Icon("CopyHop", icon_image(), "CopyHop")

    def notify(title, text):
        try:
            icon.notify(text, title)
        except Exception:
            logging.exception("notify")

    srv = None
    clip = Clipboard(lambda c: srv and srv.loop and srv.on_pc_copy(c), on_hotkey=open_window)
    clip.ready.wait(5)
    srv = Server(cfg, st.Store(), clip, notify)
    srv.startup = startup
    try:
        srv.start()
    except Exception as e:
        logging.exception("start")
        return message(f"CopyHop could not start:\n{e}")
    logging.info("started; hotkey=%s", clip.hotkey_ok)
    srv.tunnel.start()

    def control(*_):
        def go():
            problem = srv.control.open()
            if problem == "usb":
                open_window(page="usb")
            elif problem:
                notify("Control phone", problem)
        threading.Thread(target=go, daemon=True).start()

    def toggle(*_):
        clip.paused = not clip.paused
        icon.icon = icon_image(not clip.paused)

    def reset(*_):
        cfg.reset_pairing()
        icon.notify("Old phones are disconnected. Pair again to reconnect.", "Pairing reset")
        time.sleep(1.5)
        restart()

    def restart():
        icon.visible = False
        subprocess.Popen(command("--quiet", "--wait", "--pair-after"))
        os._exit(0)

    icon.menu = pystray.Menu(
        pystray.MenuItem(f"Open CopyHop  ({clip.hotkey_name})" if clip.hotkey_ok else "Open CopyHop", lambda *_: open_window(), default=True),
        pystray.MenuItem("Control phone", control),
        pystray.MenuItem("Pair a phone", lambda *_: open_window(page="pair")),
        pystray.MenuItem("Open received files", lambda *_: os.startfile(st.RECEIVED)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Pause recording this PC", toggle, checked=lambda _: clip.paused),
        pystray.MenuItem("Disconnect all phones", reset),
        pystray.MenuItem("Quit", lambda *_: icon.stop()))
    if "--quiet" not in args:
        threading.Timer(0.5, open_window, kwargs={"page": "pair" if "--pair" in args else ""}).start()
    if "--pair-after" in args:
        threading.Timer(0.5, open_window, kwargs={"page": "pair"}).start()
    icon.run()
    os._exit(0)


if __name__ == "__main__":
    if "--wait" in sys.argv:
        time.sleep(2)
    main()
