"""Real Windows clipboard round trip. Puts back whatever was there; skips if it can't."""
import functools; print = functools.partial(print, flush=True)
import os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pc"))
import win32clipboard as cb, win32con, winclip
from PIL import Image
with winclip._Open(): empty = cb.CountClipboardFormats() == 0
saved = None if empty else winclip.read()
if not empty and saved is None: print("SKIPPED: clipboard holds something I can't restore"); os._exit(0)
tmp = Path(tempfile.mkdtemp()); got = []
c = winclip.Clipboard(got.append); c.ready.wait(5); time.sleep(.3); got.clear()
def outside(fill):
    time.sleep(.1)
    with winclip._Open(): cb.EmptyClipboard(); fill()
    time.sleep(.8)
bad = 0
def ok(n, v):
    global bad; print("ok  " if v else "FAIL", n); bad += not v
try:
    outside(lambda: cb.SetClipboardData(win32con.CF_UNICODETEXT, "test ✓ नमस्ते")); ok("sees text copied elsewhere", got == [("text", "test ✓ नमस्ते")]); got.clear()
    c.set_text("ours"); time.sleep(.6); ok("own text does not echo", not got and winclip.read() == ("text", "ours"))
    p = tmp / "a.png"; Image.new("RGB", (30, 20), (10, 200, 30)).save(p)
    c.set_image(p); time.sleep(.6); r = winclip.read(); import io
    ok("image round trip, no echo", not got and r[0] == "image" and Image.open(io.BytesIO(r[1])).convert("RGB").getpixel((5, 5)) == (10, 200, 30))
    c.set_files([p]); time.sleep(.6); ok("file round trip, no echo", not got and winclip.read() == ("files", [str(p)]))
    def secret(): cb.SetClipboardData(win32con.CF_UNICODETEXT, "pw"); cb.SetClipboardData(winclip.F_EXCLUDE, b"\0\0\0\0")
    outside(secret); ok("password manager copies ignored", not got)
    def secret2(): cb.SetClipboardData(win32con.CF_UNICODETEXT, "pw"); cb.SetClipboardData(winclip.F_CAN_HISTORY, b"\0\0\0\0")
    outside(secret2); ok("'no history' copies ignored", not got)
finally:
    if saved is None:
        with winclip._Open(): cb.EmptyClipboard()
    elif saved[0] == "text": c.set_text(saved[1])
    elif saved[0] == "files": c.set_files(saved[1])
    else: q = tmp / "s.png"; q.write_bytes(saved[1]); c.set_image(q)
    print("clipboard restored")
os._exit(bad)
