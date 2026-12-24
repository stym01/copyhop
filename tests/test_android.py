"""Drives the real phone app on an Android emulator against the real server. Used by CI; never point it at your own phone.

usage: test_android.py <folder for screenshots>
"""
import functools; print = functools.partial(print, flush=True)
import io, json, os, re, subprocess, sys, tempfile, time, traceback, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
root = Path(__file__).resolve().parent.parent; shots = Path(sys.argv[1]); shots.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp()); os.environ["COPYHOP_DATA"], os.environ["COPYHOP_RECEIVED"] = str(tmp / "data"), str(tmp / "received")
sys.path[:0] = [str(root / "pc"), str(root / "tests")]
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
def pad():
    """Open an empty text field in another app."""
    sh("am force-stop test.pad"); sh("am start -W -n test.pad/.Pad"); wait(lambda: "test.pad" in sh("dumpsys window | grep mCurrentFocus"), 15); time.sleep(2)
def shows(t, secs=20):
    """Old Android versions report the page to the test tool late, so look more than once."""
    return wait(lambda: any(t in x for x, *_ in screen()), secs)
def typed(): return next((t for t, _, _, a in screen() if a["package"] == "test.pad" and "EditText" in a["class"]), None)
def allow_logs(t):
    if sdk >= 33: tap("allow one-time access", t)
size = list(map(int, re.findall(r"\d+", sh("wm size").splitlines()[-1]))); dpi = int(re.findall(r"\d+", sh("wm density").splitlines()[-1])[0])
def first_key_row(): sh(f"input tap {size[0] // 2} {size[1] - int((232 + 36) * dpi / 160)}")  # the test tool can't see inside keyboards
def files(): d = tmp / "received/Screenshots"; return [p for p in d.glob("*") if p.suffix != ".part"] if d.exists() else []
cfg.d["name"] = "My PC"
try:
    adb("install", "-r", str(root / "build/pad/pad.apk")); adb("install", "-r", "-g", str(root / "CopyHop.apk"))
    sh(f"settings put global device_name 'Pixel 8'; dumpsys deviceidle whitelist +{PKG}; pm grant {PKG} android.permission.READ_LOGS; pm grant {PKG} android.permission.WRITE_SECURE_SETTINGS")
    sh(f"appops set {PKG} SYSTEM_ALERT_WINDOW allow"); sh("logcat -c")
    q = urllib.parse.urlencode({"h": "10.0.2.2", "p": cfg.port, "k": cfg.key, "f": cfg.fingerprint, "id": cfg.id, "n": "My PC"}, quote_via=urllib.parse.quote)
    sh(f"am start -W -a android.intent.action.VIEW -d 'copyhop://pair?{q}'"); time.sleep(4); shot("1-pair")
    ok("asks before connecting", tap("connect")); ok("connects to the PC", wait(lambda: srv.phones)); time.sleep(4); shot("2-after-pairing")
    if sdk >= 33: ok("offers the Quick Settings button", tap("do not add tile|don.t add.*", 10))
    allow_logs(5); ok("setup ends in the app, not in system settings", wait(lambda: PKG in sh("dumpsys window | grep mCurrentFocus"), 10))
    sh(f"am start {PKG}/.MainActivity"); time.sleep(2); allow_logs(5)
    srv.on_pc_copy(("text", "HelloFromPC42")); time.sleep(4); shot("3-list"); ok("PC copy shows in the app", shows("HelloFromPC42"))
    pad(); sh("input keyevent 279"); time.sleep(2); ok("PC copy can be pasted in another app", typed() == "HelloFromPC42")
    if sdk >= 31:
        pad(); sh("input text phonecopy77"); time.sleep(1); ok("(test types in the other app)", typed() == "phonecopy77")
        sh("input keycombination 113 29"); time.sleep(1); sh("input keyevent 278"); ok("copy in another app reaches the PC by itself", wait(lambda: "phonecopy77" in clip.log, 20))
        ok("the other app keeps its place", "test.pad" in sh("dumpsys window | grep mCurrentFocus"))
    sh(f"am start -n {PKG}/.SendActivity -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT sharedtext88")
    ok("shared text reaches the PC", wait(lambda: "sharedtext88" in clip.log, 20))
    im = Image.new("RGB", (900, 600), "#0f766e"); b = io.BytesIO(); im.save(b, "PNG"); srv.on_pc_copy(("image", b.getvalue(), "d1"))
    ok("PC image lands in the gallery folder", wait(lambda: "PC " in sh("ls /sdcard/Pictures/CopyHop 2>/dev/null"), 25))
    f = tmp / "hello file.txt"; f.write_text("file contents 99"); srv.publish_item(srv.db.add_file(f, "pc")[0], push=True)
    ok("sent file lands in Download/CopyHop, intact", wait(lambda: "file contents 99" in sh("cat '/sdcard/Download/CopyHop/hello file.txt' 2>/dev/null"), 25))
    time.sleep(3); sh("input keyevent 120"); got = wait(files, 45); ok("phone screenshot reaches the PC, as a readable picture", got and Image.open(got[0]).size[0] > 100)
    # tidy sample content, for the pictures in the guide as well
    import demo_content; [srv.db.delete(r["id"]) for r in srv.db.list(limit=200)]; demo_content.fill(srv, tmp); srv.publish({"type": "changed"}); time.sleep(3)
    sh("settings put system screen_off_timeout 600000"); sh(f"am start {PKG}/.MainActivity"); time.sleep(6); shot("4-history"); ok("history shows", shows("Meeting moved"))
    sh("cmd statusbar expand-notifications"); time.sleep(3); shot("5-notification"); sh("cmd statusbar collapse"); time.sleep(1)
    sh(f"ime enable {PKG}/.ClipKeys"); pad(); sh(f"ime set {PKG}/.ClipKeys"); time.sleep(5); shot("6-keyboard"); first_key_row()
    ok("tapping a clipboard keyboard entry types it", wait(lambda: (typed() or "").startswith("Meeting moved"), 12)); shot("7-typed"); time.sleep(1)
    ok("the normal keyboard comes back", PKG not in sh("settings get secure default_input_method"))
    sh(f"am start {PKG}/.MainActivity"); time.sleep(3); tap("settings", 8); time.sleep(2); shot("8-settings"); ok("settings open", shows("Send my screenshots"))
    sh(f"am force-stop {PKG}"); wait(lambda: not srv.phones, 60); srv.db.add_text("while away", "pc"); sh(f"am start {PKG}/.MainActivity"); ok("reconnects after being closed", wait(lambda: srv.phones, 30))
    ok("no crash", PKG not in "".join(re.findall(r"FATAL EXCEPTION.*(?:\n.*){3}", sh("logcat -d -s AndroidRuntime:E"))))
except Exception: traceback.print_exc(); bad.append("error"); shot("error")
(shots / f"api{sdk}-log.txt").write_text(sh("logcat -d -s CopyHop AndroidRuntime:E ClipboardService:E"), "utf8")
print("FAILED: " + ", ".join(bad) if bad else "all passed"); os._exit(bool(bad))
