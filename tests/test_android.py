"""Drives the real phone app on an Android emulator against the real server. Used by CI; never point it at your own phone.

usage: test_android.py <folder for screenshots>
"""
import functools; print = functools.partial(print, flush=True)
import io, json, os, re, subprocess, sys, tempfile, time, traceback, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
root = Path(__file__).resolve().parent.parent; shots = Path(sys.argv[1]); shots.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp()); os.environ["COPYHOP_DATA"], os.environ["COPYHOP_RECEIVED"] = str(tmp / "data"), str(tmp / "received")
sys.path.insert(0, str(root / "pc"))
import store as st; from server import Server; from PIL import Image
PKG = "io.github.stym01.copyhop"
class Clip:
    paused, hotkey_ok, hotkey_name, log = False, True, "", []
    def set_text(s, t): s.log.append(t)
    def set_image(s, p): s.log.append(p)
    def set_files(s, p): s.log.append(p)
def adb(*a, check=True):
    r = subprocess.run(["adb", *a], capture_output=True, text=True, timeout=120, errors="replace")
    if check and r.returncode: raise RuntimeError(f"adb {a}: {r.stdout}{r.stderr}")
    return r.stdout
sh = lambda c, check=False: adb("shell", c, check=check)
if not sh("getprop ro.kernel.qemu").strip() == "1" and not sh("getprop ro.boot.qemu").strip() == "1": sys.exit("This is not an emulator. Stopping.")
sdk = int(sh("getprop ro.build.version.sdk")); print("Android API", sdk)
def screen():
    for _ in range(4):
        x = sh("uiautomator dump /data/local/tmp/u.xml >/dev/null 2>&1; cat /data/local/tmp/u.xml")
        if "<hierarchy" in x:
            out = []
            for n in ET.fromstring(x[x.index("<hierarchy"):].strip()).iter("node"):
                b = list(map(int, re.findall(r"-?\d+", n.attrib["bounds"])))
                out.append((n.attrib.get("text") or n.attrib.get("content-desc") or "", (b[0] + b[2]) // 2, (b[1] + b[3]) // 2, n.attrib))
            return out
        time.sleep(1)
    return []
def tap(pattern, t=20):
    end = time.time() + t
    while time.time() < end:
        for text, x, y, a in screen():
            if re.fullmatch(pattern, text.strip(), re.I): sh(f"input tap {x} {y}"); return True
        time.sleep(1)
    return False
def shot(name): (shots / f"api{sdk}-{name}.png").write_bytes(subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True).stdout)
def wait(f, t=30):
    end = time.time() + t
    while time.time() < end:
        v = f()
        if v: return v
        time.sleep(.5)
bad = []
def ok(name, v):
    print("ok  " if v else "FAIL", name)
    if not v: bad.append(name); shot("fail-" + re.sub(r"\W+", "-", name)[:40])
cfg, clip = st.Config(), Clip(); srv = Server(cfg, st.Store(), clip, lambda *a: None); srv.start()
newest = lambda **k: next((i for i in map(dict, srv.db.list(limit=20)) if all(i[a] == b for a, b in k.items())), None)
def search_field():
    sh("am force-stop com.android.settings.intelligence; am start -a android.settings.APP_SEARCH_SETTINGS"); time.sleep(4)
def clear(): sh("input keycombination 113 29" if sdk >= 31 else "input keyevent 123"); [sh("input keyevent 67" + " 67" * 40) for _ in range(1)]
try:
    adb("install", "-r", "-g", str(root / "CopyHop.apk"))
    sh(f"dumpsys deviceidle whitelist +{PKG}; pm grant {PKG} android.permission.READ_LOGS; pm grant {PKG} android.permission.WRITE_SECURE_SETTINGS")
    sh(f"appops set {PKG} SYSTEM_ALERT_WINDOW allow; ime enable {PKG}/.ClipKeys"); sh("logcat -c")
    q = urllib.parse.urlencode({"h": "10.0.2.2", "p": cfg.port, "k": cfg.key, "f": cfg.fingerprint, "id": cfg.id, "n": "Test PC"}, quote_via=urllib.parse.quote)
    sh(f"am start -W -a android.intent.action.VIEW -d 'copyhop://pair?{q}'"); time.sleep(3); shot("1-pair")
    ok("asks before connecting", tap("connect")); ok("connects to the PC", wait(lambda: srv.phones)); time.sleep(4); shot("2-after-pairing")
    for t, *_ in screen():
        if re.search(r"add tile|do not add|quick settings", t, re.I): tap("do not add tile|don.t add.*|cancel", 5); break
    tap("allow one-time access", 6); sh(f"am start {PKG}/.MainActivity"); time.sleep(3); tap("allow one-time access", 4)
    srv.on_pc_copy(("text", "HelloFromPC42")); time.sleep(3); shot("3-list")
    ok("PC copy shows in the app", any("HelloFromPC42" in t for t, *_ in screen()))
    search_field(); sh("input keyevent 279"); time.sleep(2); ok("PC copy can be pasted on the phone", any("HelloFromPC42" in t for t, *_ in screen()))
    clear(); time.sleep(1); sh("input text phonecopy77"); time.sleep(1)
    if sdk >= 31:
        sh("input keycombination 113 29"); time.sleep(.5); sh("input keyevent 278")
        got = wait(lambda: "phonecopy77" in clip.log, 15); ok("copy in another app reaches the PC by itself", got)
        shot("4-auto-copy")
    sh(f"am start -n {PKG}/.SendActivity -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT sharedtext88")
    ok("shared text reaches the PC", wait(lambda: "sharedtext88" in clip.log, 20))
    im = Image.new("RGB", (900, 600), "#0f766e"); b = io.BytesIO(); im.save(b, "PNG"); srv.on_pc_copy(("image", b.getvalue(), "d1"))
    ok("PC image lands in the gallery folder", wait(lambda: "PC " in sh("ls /sdcard/Pictures/CopyHop 2>/dev/null"), 25))
    f = tmp / "hello file.txt"; f.write_text("file contents 99"); srv.publish_item(srv.db.add_file(f, "pc")[0], push=True)
    ok("sent file lands in Download/CopyHop, intact", wait(lambda: "file contents 99" in sh("cat '/sdcard/Download/CopyHop/hello file.txt' 2>/dev/null"), 25))
    time.sleep(3); sh("input keyevent 120"); got = wait(lambda: list((tmp / "received/Screenshots").glob("*")) if (tmp / "received/Screenshots").exists() else None, 40); ok("phone screenshot reaches the PC", got)
    if got: ok("screenshot opens as a picture", Image.open([p for p in got if p.suffix != ".part"][0]).size[0] > 100)
    search_field(); sh(f"ime set {PKG}/.ClipKeys"); time.sleep(4); shot("5-keyboard"); ok("clipboard keyboard lists copies", any("sharedtext88" in t for t, *_ in screen()) or tap("sharedtext88", 5))
    ok("tapping an entry types it", tap("sharedtext88", 8) and wait(lambda: any(t.strip() == "sharedtext88" and "EditText" in a["class"] for t, _, _, a in screen()), 12))
    sh(f"am start {PKG}/.MainActivity"); time.sleep(3); tap("settings", 6); time.sleep(2); shot("6-settings"); ok("settings open", any("Send my screenshots" in t for t, *_ in screen()))
    srv.db.add_text("while away", "pc"); adb("shell", f"am force-stop {PKG}"); time.sleep(2); sh(f"am start {PKG}/.MainActivity"); ok("reconnects after being closed", wait(lambda: srv.phones, 30))
    ok("no crash", PKG not in "".join(re.findall(r"FATAL EXCEPTION.*(?:\n.*){3}", sh("logcat -d -s AndroidRuntime:E"))))
except Exception: traceback.print_exc(); bad.append("error"); shot("error")
(shots / f"api{sdk}-log.txt").write_text(sh("logcat -d -s CopyHop AndroidRuntime:E ClipboardService:E"), "utf8")
print("FAILED: " + ", ".join(bad) if bad else "all passed"); os._exit(bool(bad))
