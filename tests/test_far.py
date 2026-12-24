"""The real internet path: phone-style client -> ntfy lookup -> Cloudflare -> relay -> TLS port.
Uses its own server, key, tunnel and a fake clipboard, so nothing live is touched."""
import functools; print = functools.partial(print, flush=True)
import asyncio, base64, hashlib, json, os, ssl, sys, tempfile, threading, time, urllib.request
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix="copyhop-far-"))
os.environ["COPYHOP_DATA"], os.environ["COPYHOP_RECEIVED"] = str(tmp / "data"), str(tmp / "r")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pc"))
(tmp / "data").mkdir(); (tmp / "data/config.json").write_text(json.dumps({"port": 38765, "pair_port": 38766, "ui_port": 38764, "relay_port": 38767, "control_port": 38768}))
import aiohttp, store as st, tunnel; from server import Server
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
class C:
    paused = False; hotkey_ok = True; hotkey_name = "Ctrl+Alt+V"
    def __getattr__(s, n): return lambda *a: None
cfg = st.Config(); srv = Server(cfg, st.Store(), C(), lambda *a: None); srv.start()
cfg.d["internet"] = True; got = threading.Event(); srv.tunnel.on_url = lambda u: u and got.set(); t0 = time.time(); srv.tunnel.start()
def end(c): srv.tunnel._kill(); os._exit(c)
if not got.wait(75): print("FAIL no tunnel in 45 s"); end(1)
print(f"tunnel ready in {time.time()-t0:.0f} s"); time.sleep(3)
topic = "ch" + tunnel.derive(cfg.key, "topic").hex()[:40]
msgs = urllib.request.urlopen(urllib.request.Request(tunnel.NTFY + topic + "/json?poll=1&since=12h", headers={"User-Agent": "CopyHop"}), timeout=10).read().decode().splitlines()
b = base64.urlsafe_b64decode(json.loads(msgs[-1])["message"]); url = json.loads(AESGCM(tunnel.derive(cfg.key, "seal")).decrypt(b[:12], b[12:], None))["url"]
print("ok   address found the way the phone does it:", url == srv.tunnel.url); assert url == srv.tunnel.url
async def req(head, body=b"", total=None):
    async with aiohttp.ClientSession() as s:
        host = url[8:]
        ws = await s.ws_connect("https://trycloudflare.com/t/" + tunnel.derive(cfg.key, "path").hex()[:32], headers={"Host": host}, server_hostname=host, max_msg_size=0)
        i, o = ssl.MemoryBIO(), ssl.MemoryBIO(); t = ssl._create_unverified_context().wrap_bio(i, o)
        async def go(f, *a):
            while True:
                try: r = f(*a); err = None
                except ssl.SSLWantReadError as e: err = e
                while o.pending: await ws.send_bytes(o.read(16384))
                if not err: return r
                m = await ws.receive(20)
                if m.type != aiohttp.WSMsgType.BINARY: raise ConnectionError(m.type)
                i.write(m.data)
        await go(t.do_handshake); assert hashlib.sha256(t.getpeercert(True)).hexdigest() == cfg.fingerprint
        await go(t.write, head.encode())
        for k in range(0, len(body), 65536): await go(t.write, body[k:k + 65536])
        out = b""
        while total is None or len(out.split(b"\r\n\r\n", 1)[-1]) < total:
            out += await go(t.read, 65536)
            if total is None and b"\r\n\r\n" in out: break
        await ws.close(); return out
async def main():
    k = f"Host: x\r\nX-Key: {cfg.key}\r\n"; data = os.urandom(6 << 20)
    t = time.time(); r = await req(f"GET /api/status HTTP/1.1\r\n{k}\r\n"); assert b"200 OK" in r; print(f"ok   small request {time.time()-t:.1f} s including connecting")
    t = time.time(); r = await req(f"POST /api/upload?name=big.bin HTTP/1.1\r\n{k}Content-Length: {len(data)}\r\n\r\n", data); s = time.time() - t
    assert b"200 OK" in r and (tmp / "r/big.bin").read_bytes() == data; print(f"ok   6 MB upload intact, {6/s:.1f} MB/s")
    t = time.time(); r = await req(f"GET /api/items/1/blob HTTP/1.1\r\n{k}\r\n", total=len(data)); s = time.time() - t
    assert r.split(b"\r\n\r\n", 1)[1] == data; print(f"ok   6 MB download intact, {6/s:.1f} MB/s")
    r = await req("GET /api/items HTTP/1.1\r\nHost: x\r\nX-Key: wrong\r\n\r\n"); assert b"401" in r[:20]; print("ok   wrong key refused through the tunnel")
try: asyncio.run(asyncio.wait_for(main(), 60)); end(0)
except BaseException as e: print("FAIL", repr(e)); end(1)
