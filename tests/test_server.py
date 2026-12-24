"""Server tests over real sockets with a fake clipboard and a throwaway data folder."""
import functools; print = functools.partial(print, flush=True)
import hashlib, http.client, io, json, os, socket, ssl, sys, tempfile, threading, time
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix="copyhop-test-"))
os.environ["COPYHOP_DATA"], os.environ["COPYHOP_RECEIVED"] = str(tmp / "data"), str(tmp / "received")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pc"))
import store as st
from server import Server
from PIL import Image
class Clip:
    paused, hotkey_ok, hotkey_name, log = False, True, "Ctrl+Alt+V", []
    def set_text(s, t): s.log.append(("text", t))
    def set_image(s, p): s.log.append(("image", p))
    def set_files(s, p): s.log.append(("files", list(p)))
(tmp / "data").mkdir()
(tmp / "data/config.json").write_text(json.dumps({"port": 18765, "pair_port": 18766, "ui_port": 18764, "relay_port": 18767, "control_port": 18768}))
cfg, clip = st.Config(), Clip()
srv = Server(cfg, st.Store(), clip, lambda *a: None); srv.start()
n = 0
def ok(name, cond):
    global n
    if not cond: print("FAIL", name); os._exit(1)
    n += 1; print("ok  ", name)
def phone(m, p, body=None, key=None, dev="My%20Phone", raw=False):
    c = http.client.HTTPSConnection("127.0.0.1", 18765, context=ssl._create_unverified_context(), timeout=10)
    c.request(m, p, body, {"X-Key": cfg.key if key is None else key, "X-Device": dev}); r = c.getresponse(); b = r.read()
    return r.status, (b if raw or r.status >= 400 else json.loads(b)), r.headers
def pc(m, p, body=None, h=None, port=18764):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(m, p, body, {"X-Key": cfg.local_key} if h is None else h); r = c.getresponse(); return r.status, r.read(), r.headers
# identity and access
s = ssl._create_unverified_context().wrap_socket(socket.create_connection(("127.0.0.1", 18765)))
ok("certificate matches the QR fingerprint", hashlib.sha256(s.getpeercert(True)).hexdigest() == cfg.fingerprint)
ok("wrong key refused", phone("GET", "/api/items", key="x")[0] == 401)
ok("PC's key does not work from the network", phone("GET", "/api/items", key=cfg.local_key)[0] == 401)
ok("phone cannot reach PC-only calls", phone("POST", "/api/clear", "{}")[0] == 404)
ok("page needs its key", pc("GET", "/api/items", h={})[0] == 401)
ok("foreign Host refused", pc("GET", "/api/items", h={"Host": "evil.example", "X-Key": cfg.local_key})[0] == 403)
r = pc("GET", f"/open?k={cfg.local_key}", h={}); ck = r[2]["Set-Cookie"]
ok("open sets a strict cookie", r[0] == 302 and "SameSite=Strict" in ck and "HttpOnly" in ck)
ok("cookie opens the page", b"CopyHop" in pc("GET", "/", h={"Cookie": ck.split(";")[0]})[1])
ok("pairing page closed by default", pc("GET", "/", port=18766, h={})[0] == 404)
pc("GET", "/api/pair"); ok("pairing page opens on demand", pc("GET", "/", port=18766, h={})[0] == 200)
ok("QR image", pc("GET", "/api/pair.png")[1][:4] == b"\x89PNG")
ok("key only in the URL fragment", cfg.key not in srv.pair_url().split("#")[0] and cfg.key in srv.pair_url().split("#")[1])
# live events
ev = []
def listen():
    c = http.client.HTTPSConnection("127.0.0.1", 18765, context=ssl._create_unverified_context(), timeout=30)
    c.request("GET", "/api/events", headers={"X-Key": cfg.key, "X-Device": "My%20Phone"}); r = c.getresponse()
    while True:
        l = r.readline()
        if l.startswith(b"data: "): ev.append(json.loads(l[6:]))
threading.Thread(target=listen, daemon=True).start()
def wait(f, t=5):
    e = time.time() + t
    while time.time() < e:
        if any(f(x) for x in ev): return next(x for x in reversed(ev) if f(x))
        time.sleep(.02)
ok("hello", wait(lambda e: e["type"] == "hello")["name"] == cfg.name)
ok("phone shown as online", json.loads(pc("GET", "/api/status")[1])["phones"] == ["My Phone"])
srv.on_pc_copy(("text", "hello नमस्ते 😀"))
e = wait(lambda e: e["type"] == "item"); ok("PC copy reaches the phone", e["item"]["text"] == "hello नमस्ते 😀" and e["item"]["source"] == "pc" and not e["item"]["push"])
a, b, _ = phone("POST", "/api/text", json.dumps({"text": "from phone"}))
ok("phone text lands on the PC clipboard", a == 200 and clip.log[-1] == ("text", "from phone"))
srv.on_pc_copy(("text", "hello नमस्ते 😀"))
l = phone("GET", "/api/items")[1]["items"]; ok("a repeat moves to the top, no duplicate", [i["text"] for i in l] == ["hello नमस्ते 😀", "from phone"])
# images and files
def png(c):
    b = io.BytesIO(); Image.new("RGBA", (900, 500), c).save(b, "PNG"); return b.getvalue()
red = png((255, 0, 0, 128)); srv.on_pc_copy(("image", red, "d1"))
it = wait(lambda e: e["type"] == "item" and e["item"]["kind"] == "image")["item"]
ok("image bytes intact", phone("GET", f"/api/items/{it['id']}/blob", raw=True)[1] == red)
t = phone("GET", f"/api/items/{it['id']}/thumb", raw=True); ok("thumbnail", max(Image.open(io.BytesIO(t[1])).size) == 640)
a, b, _ = phone("POST", "/api/upload?name=Shot.png&shot=1", png("blue"))
ok("screenshot saved and on clipboard", a == 200 and (tmp / "received/Screenshots/Shot.png").exists() and clip.log[-1][0] == "image")
phone("POST", "/api/upload?name=Shot.png&shot=1", png("blue"))
ok("resend makes no copy", len(list((tmp / "received/Screenshots").iterdir())) == 1)
def enc(im, f):
    b = io.BytesIO(); im.save(b, f); return b.getvalue()
import random; pic = Image.frombytes("RGB", (60, 40), random.Random(1).randbytes(7200)).resize((600, 400)); jpg = enc(pic, "JPEG"); again = enc(Image.open(io.BytesIO(jpg)), "PNG")
before = len(phone("GET", "/api/items?limit=200")[1]["items"])
one = phone("POST", "/api/upload?name=S.jpg&shot=1", jpg)[1]["id"]; two = phone("POST", "/api/upload?name=IMG.png", again)[1]["id"]
ok("a screenshot's clipboard copy is not kept twice", one == two and len(phone("GET", "/api/items?limit=200")[1]["items"]) == before + 1 and not (tmp / "received/IMG.png").exists())
other = pic.copy(); other.paste((0, 0, 0), (100, 100, 160, 130)); ok("a slightly different picture is kept", phone("POST", "/api/upload?name=IMG2.png", enc(other, "PNG"))[1]["id"] != one)
big = os.urandom(40 << 20); a, b, _ = phone("POST", "/api/upload?name=big.bin", big)
ok("40 MB file intact", a == 200 and (tmp / "received/big.bin").read_bytes() == big)
phone("POST", "/api/upload?name=" + "..%5C..%2F..%2Fevil%3A.txt", b"x")
ok("path tricks stay inside the folder", not (tmp / "evil_.txt").exists() and any("evil" in p.name for p in (tmp / "received").iterdir()))
for i in (1, 2): phone("POST", f"/api/upload?name=m{i}.txt&batch=B", str(i).encode())
ok("several files share one clipboard entry", clip.log[-1][0] == "files" and len(clip.log[-1][1]) == 2)
s = ssl._create_unverified_context().wrap_socket(socket.create_connection(("127.0.0.1", 18765)))
s.sendall(f"POST /api/upload?name=cut.bin HTTP/1.1\r\nHost: x\r\nX-Key: {cfg.key}\r\nContent-Length: 1000\r\n\r\nabc".encode()); time.sleep(.3); s.close(); time.sleep(.5)
ok("interrupted upload leaves nothing", not list((tmp / "received").glob("cut*")))
f = tmp / "report.html"; f.write_text("<script>1</script>")
pc("POST", "/api/sendpaths", json.dumps({"paths": [str(f)]}))
it = wait(lambda e: e["type"] == "item" and e["item"]["name"] == "report.html")["item"]; ok("Send to marks it for download", it["push"])
h = pc("GET", f"/api/items/{it['id']}/blob")[2]; ok("web files never open inside the page", h["Content-Disposition"].startswith("attachment"))
miss = phone("GET", "/api/items?since=0&limit=200")[1]["items"]; ok("catch-up keeps the download mark", [i for i in miss if i["name"] == "report.html"][0]["push"])
ok("search", [i["text"] for i in phone("GET", "/api/items?q=from%20ph")[1]["items"]] == ["from phone"])
s0 = json.loads(pc("GET", "/api/status")[1]); ok("outside services stay off until chosen", s0["internet_on"] is False and s0["internet_state"] == "off" and not srv.tunnel.proc)
r = pc("POST", "/api/control", "{}"); ok("phone control asks for the USB setup first", r[0] == 409 and r[1] == b"usb")
ok("first pairing is remembered", s0["paired_once"] and json.loads((tmp / "data/config.json").read_text())["paired_once"])
ok("search treats % literally", phone("GET", "/api/items?q=%25")[1]["items"] == [])
# keep / clear
pid = [i for i in l if i["text"] == "from phone"][0]["id"]; phone("POST", f"/api/items/{pid}/pin", '{"on":true}'); pc("POST", "/api/clear", "{}")
ok("clear keeps pinned, received files and originals", [i["id"] for i in phone("GET", "/api/items")[1]["items"]] == [pid] and (tmp / "received/big.bin").exists() and f.exists())
ok("clear removes stored clipboard images", not list((tmp / "data/images").iterdir()))
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.settimeout(2); u.sendto(f"COPYHOP?{cfg.id}".encode(), ("127.0.0.1", 18765))
ok("discovery answers its own phone", u.recv(200).decode() == f"COPYHOP!{cfg.id}:18765")
u.settimeout(.5); u.sendto(b"COPYHOP?other", ("127.0.0.1", 18765))
try: u.recv(200); ok("ignores strangers", False)
except TimeoutError: ok("discovery ignores others", True)
# the internet path, minus Cloudflare: WebSocket relay -> TLS port
import asyncio, aiohttp, tunnel
async def relay():
    base = "http://127.0.0.1:18767"
    async with aiohttp.ClientSession() as s:
        ok("relay hides everything but its own path", [(await s.get(base + p)).status for p in ("/api/items", "/", "/t/guess")] == [404] * 3)
        ws = await s.ws_connect(base + "/t/" + tunnel.derive(cfg.key, "path").hex()[:32])
        i, o = ssl.MemoryBIO(), ssl.MemoryBIO(); t = ssl._create_unverified_context().wrap_bio(i, o)
        async def go(f, *a):
            while True:
                try: r = f(*a); err = None
                except ssl.SSLWantReadError as e: err = e
                if o.pending: await ws.send_bytes(o.read())
                if not err: return r
                m = await ws.receive(10); i.write(m.data)
        await go(t.do_handshake)
        ok("relay carries our own pinned encryption", hashlib.sha256(t.getpeercert(True)).hexdigest() == cfg.fingerprint)
        await go(t.write, f"GET /api/items HTTP/1.1\r\nHost: x\r\nX-Key: {cfg.key}\r\n\r\n".encode())
        ok("request works through it", b"200 OK" in await go(t.read, 9999))
        await ws.close()
asyncio.run(relay())
# control: a local program connects, the phone is asked to dial back, bytes flow both ways
async def dialback():
    r, w = await asyncio.open_connection("127.0.0.1", 18768); e = None
    for _ in range(200):
        e = next((x for x in ev if x["type"] == "dial"), None)
        if e: break
        await asyncio.sleep(.02)
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False)) as s:
        u = "https://127.0.0.1:18765/api/dial/"
        ok("dial-back needs the phone's key", (await s.get(u + e["id"], headers={"X-Key": "no"})).status == 401)
        ok("made-up dial-back refused", (await s.get(u + "0" * 32, headers={"X-Key": cfg.key})).status == 404)
        ws = await s.ws_connect(u + e["id"], headers={"X-Key": cfg.key})
        w.write(b"ping"); got = (await ws.receive(5)).data; await ws.send_bytes(b"pong"); ok("control bytes flow both ways", got == b"ping" and await asyncio.wait_for(r.read(4), 5) == b"pong")
        await ws.close(); ok("hanging up ends the local side", await asyncio.wait_for(r.read(4), 5) == b"")
        w.close()
        ok("a ticket works once", (await s.get(u + e["id"], headers={"X-Key": cfg.key})).status == 404)
asyncio.run(dialback())
from cryptography.hazmat.primitives.ciphers.aead import AESGCM; import base64
b = base64.urlsafe_b64decode(tunnel.seal(cfg.key, "https://x.trycloudflare.com"))
ok("posted address is encrypted", b"trycloudflare" not in b and b"trycloudflare" in AESGCM(tunnel.derive(cfg.key, "seal")).decrypt(b[:12], b[12:], None))
print(n, "passed"); import shutil; srv.db.db.close(); shutil.rmtree(tmp, ignore_errors=True); os._exit(0)
