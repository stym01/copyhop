"""Windows clipboard: watch it, read it, write it. Also owns the global hotkey."""
import ctypes
import hashlib
import io
import queue
import struct
import threading
import time

import pywintypes
import win32api
import win32clipboard as cb
import win32con
import win32gui

WM_CLIPBOARDUPDATE = 0x031D
user32 = ctypes.windll.user32

F_PNG = cb.RegisterClipboardFormat("PNG")
# Password managers set these to say "do not record this".
F_EXCLUDE = cb.RegisterClipboardFormat("ExcludeClipboardContentFromMonitorProcessing")
F_IGNORE = cb.RegisterClipboardFormat("Clipboard Viewer Ignore")
F_CAN_HISTORY = cb.RegisterClipboardFormat("CanIncludeInClipboardHistory")
F_CAN_CLOUD = cb.RegisterClipboardFormat("CanUploadToCloudClipboard")


class _Open:
    """OpenClipboard with retries: any other program may be holding it."""

    def __enter__(self):
        for i in range(25):
            try:
                cb.OpenClipboard(None)
                return
            except pywintypes.error:
                time.sleep(0.02 + 0.01 * i)
        raise OSError("The clipboard is busy")

    def __exit__(self, *a):
        cb.CloseClipboard()


def _private():
    if cb.IsClipboardFormatAvailable(F_EXCLUDE) or cb.IsClipboardFormatAvailable(F_IGNORE):
        return True
    for f in (F_CAN_HISTORY, F_CAN_CLOUD):
        if cb.IsClipboardFormatAvailable(f):
            try:
                v = cb.GetClipboardData(f)
                if isinstance(v, bytes) and len(v) >= 4 and struct.unpack("<I", v[:4])[0] == 0:
                    return True
            except pywintypes.error:
                pass
    return False


def read():
    """-> ("text", str) | ("files", [paths]) | ("image", png_bytes, digest) | None"""
    with _Open():
        if _private():
            return None
        if cb.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            t = cb.GetClipboardData(win32con.CF_UNICODETEXT)
            if t and t.strip():
                return "text", t.split("\0")[0]
        if cb.IsClipboardFormatAvailable(win32con.CF_HDROP):
            return "files", list(cb.GetClipboardData(win32con.CF_HDROP))
        has_image = cb.IsClipboardFormatAvailable(win32con.CF_DIB) or cb.IsClipboardFormatAvailable(F_PNG)
    if not has_image:
        return None
    from PIL import Image, ImageGrab
    im = ImageGrab.grabclipboard()
    if not isinstance(im, Image.Image):
        return None
    if im.mode == "RGBA" and im.getchannel("A").getextrema() == (0, 0):
        im = im.convert("RGB")  # some apps leave alpha at zero, which would look blank
    digest = hashlib.sha256(repr((im.size, im.mode)).encode() + im.tobytes()).hexdigest()
    b = io.BytesIO()
    im.save(b, "PNG")
    return "image", b.getvalue(), digest


class Clipboard:
    """Runs a hidden window; calls on_change(content) for copies made on this PC."""

    def __init__(self, on_change, on_hotkey=None):
        self.on_change, self.on_hotkey = on_change, on_hotkey
        self.own_seq = -1
        self.write_lock = threading.Lock()
        self.q = queue.Queue()
        self.paused = False
        self.hotkey_ok, self.hotkey_name = False, ""
        self.ready = threading.Event()
        threading.Thread(target=self._window, daemon=True, name="clip-window").start()
        threading.Thread(target=self._worker, daemon=True, name="clip-worker").start()

    def _window(self):
        def proc(hwnd, msg, w, l):
            if msg == WM_CLIPBOARDUPDATE:
                self.q.put(1)
                return 0
            if msg == win32con.WM_HOTKEY and self.on_hotkey:
                threading.Thread(target=self.on_hotkey, daemon=True).start()
                return 0
            return win32gui.DefWindowProc(hwnd, msg, w, l)

        wc = win32gui.WNDCLASS()
        wc.lpfnWndProc, wc.lpszClassName = proc, "CopyHopListener"
        wc.hInstance = win32api.GetModuleHandle(None)
        win32gui.RegisterClass(wc)
        hwnd = win32gui.CreateWindowEx(0, wc.lpszClassName, "CopyHopListener", 0, 0, 0, 0, 0,
                                       win32con.HWND_MESSAGE, 0, wc.hInstance, None)
        user32.AddClipboardFormatListener(ctypes.c_void_p(hwnd))
        ctrl_alt = win32con.MOD_CONTROL | win32con.MOD_ALT | 0x4000  # 0x4000 = no auto-repeat
        for mods, key, name in ((ctrl_alt, "V", "Ctrl+Alt+V"), (ctrl_alt, "C", "Ctrl+Alt+C"),
                                (ctrl_alt | win32con.MOD_SHIFT, "V", "Ctrl+Alt+Shift+V")):
            # another program may own the first choice
            if self.on_hotkey and user32.RegisterHotKey(ctypes.c_void_p(hwnd), 1, mods, ord(key)):
                self.hotkey_ok, self.hotkey_name = True, name
                break
        self.ready.set()
        win32gui.PumpMessages()

    def _worker(self):
        while True:
            self.q.get()
            time.sleep(0.15)  # apps often write the clipboard in several steps
            while not self.q.empty():
                self.q.get_nowait()
            with self.write_lock:
                seq = user32.GetClipboardSequenceNumber()
                if self.paused or seq == self.own_seq:
                    continue
                content = None
                for _ in range(4):
                    try:
                        content = read()
                        break
                    except (OSError, pywintypes.error):
                        time.sleep(0.15)
            if content:
                try:
                    self.on_change(content)
                except Exception:
                    import logging
                    logging.exception("clipboard change")

    def _write(self, fill):
        with self.write_lock:
            with _Open():
                cb.EmptyClipboard()
                fill()
            self.own_seq = user32.GetClipboardSequenceNumber()

    def set_text(self, text):
        self._write(lambda: cb.SetClipboardData(win32con.CF_UNICODETEXT, text))

    def set_image(self, path):
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            png, dib = io.BytesIO(), io.BytesIO()
            im.save(png, "PNG")
            im.convert("RGB").save(dib, "BMP")

        def fill():
            cb.SetClipboardData(win32con.CF_DIB, dib.getvalue()[14:])
            cb.SetClipboardData(F_PNG, png.getvalue())
        self._write(fill)

    def set_files(self, paths):
        blob = struct.pack("<IiiII", 20, 0, 0, 0, 1) + ("\0".join(map(str, paths)) + "\0\0").encode("utf-16-le")
        self._write(lambda: cb.SetClipboardData(win32con.CF_HDROP, blob))
