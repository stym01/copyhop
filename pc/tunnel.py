"""Reach this PC from anywhere, with no account and no router changes.

phone --WebSocket--> Cloudflare --cloudflared--> /t/<path> here --TCP--> our own TLS port

The bytes inside the WebSocket are the same pinned TLS the phone uses on Wi-Fi, so Cloudflare
only relays ciphertext. A quick tunnel's address changes whenever cloudflared restarts, so the
current one is posted, encrypted, to a private ntfy.sh topic derived from the pairing key.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import socket
import ssl
import subprocess
import threading
import time
import urllib.request

from aiohttp import WSMsgType, web
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import store as st
import tools

log = logging.getLogger("tunnel")
NTFY = "https://ntfy.sh/"


def derive(key, what):
    return hmac.new(key.encode(), b"copyhop-" + what.encode(), hashlib.sha256).digest()


def seal(key, url):
    nonce = os.urandom(12)
    body = json.dumps({"url": url, "ts": int(time.time())}).encode()
    return base64.urlsafe_b64encode(nonce + AESGCM(derive(key, "seal")).encrypt(nonce, body, None)).decode()


async def join(ws, reader, writer):
    """Copy both ways between a WebSocket and a TCP connection until either side ends."""
    async def down():
        try:
            while data := await reader.read(32768):
                await ws.send_bytes(data)
        except (ConnectionError, OSError):
            pass
        await ws.close()

    task = asyncio.create_task(down())
    try:
        async for m in ws:
            if m.type != WSMsgType.BINARY:
                break
            writer.write(m.data)
            await writer.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        task.cancel()
        writer.close()


def relay_app(cfg):
    """The only thing the tunnel exposes: a pipe to the TLS port, which does its own checks."""
    path = "/t/" + derive(cfg.key, "path").hex()[:32]

    async def pipe(req):
        ws = web.WebSocketResponse(max_msg_size=1 << 20, autoping=True, compress=False)
        await ws.prepare(req)
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", cfg.port)
        except OSError:
            await ws.close()
            return ws

        await join(ws, reader, writer)
        return ws

    async def health(req):
        return web.Response(text=cfg.id)

    app = web.Application()
    app.router.add_get(path, pipe)
    app.router.add_get("/health", health)
    return app


class Tunnel:
    def __init__(self, cfg, port, on_url):
        self.cfg, self.port, self.on_url = cfg, port, on_url
        self.url = None      # set once the address is known to work
        self.proc = None
        self.job = None
        self.wake = threading.Event()
        self.state = "off"   # off, "downloading 40%", starting, ready, or a problem to show

    def start(self):
        self._make_job()
        threading.Thread(target=self._run, daemon=True, name="tunnel").start()

    def set_enabled(self, on):
        self.cfg.d["internet"] = on
        self.cfg.save()
        if not on:
            self._kill()
        self.wake.set()

    def _make_job(self):
        """Windows ends cloudflared with us, even if we crash."""
        import win32job
        self.job = win32job.CreateJobObject(None, "")
        info = win32job.QueryInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation)
        info["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation, info)

    def _kill(self):
        self.url = None
        if self.proc and self.proc.poll() is None:
            self.proc.kill()

    def _run(self):
        pause = 5
        while True:
            self.wake.clear()
            if not self.cfg.d.get("internet"):
                self.state = "off"
                self.wake.wait()
                continue
            t = time.time()
            try:
                if not tools.path("cloudflared"):
                    self.state = "downloading"
                    tools.fetch("cloudflared", lambda pct: setattr(self, "state", f"downloading {pct}%"))
                self.state = "starting"
                self._session()
                self.state = "starting"
            except Exception as e:
                log.exception("tunnel")
                self.state = str(e) if isinstance(e, OSError) and "download" in str(e) else "No connection. Trying again soon."
            self._kill()
            self.on_url(None)
            # New tunnels are rate limited by Cloudflare, so slow down while they fail.
            pause = 5 if time.time() - t > 600 else min(pause * 2, 300)
            self.wake.wait(pause)

    def _session(self):
        import win32api
        import win32con
        import win32job
        conf = st.DATA / "cloudflared.yml"  # our own, so any tunnel settings you have elsewhere are not used
        conf.write_text("no-autoupdate: true\n")
        p = self.proc = subprocess.Popen(
            [tools.path("cloudflared"), "tunnel", "--config", str(conf), "--no-autoupdate", "--url", f"http://127.0.0.1:{self.port}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            text=True, encoding="utf8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        h = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, p.pid)
        win32job.AssignProcessToJobObject(self.job, h)
        found, ready = {}, threading.Event()

        def read():
            for line in p.stderr:
                m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if m and "api." not in m.group(0):
                    found["url"] = m.group(0)
                if "Registered tunnel connection" in line:
                    ready.set()
                if " ERR " in line:
                    log.info("cloudflared: %s", line.strip()[:200])
            ready.set()
        threading.Thread(target=read, daemon=True).start()
        ready.wait(60)
        url = found.get("url")
        if not url or p.poll() is not None:
            log.warning("no tunnel this time")
            return
        time.sleep(2)
        bad, posted = 0, 0
        while p.poll() is None and self.cfg.d.get("internet"):
            if self._healthy(url):
                bad = 0
                if self.url != url:
                    self.url, self.state = url, "ready"
                    log.info("internet access ready")
                    self.on_url(url)
                    posted = 0
                if time.time() - posted > 3 * 3600 and self._post(url):  # ntfy keeps messages for 12 hours
                    posted = time.time()
            elif self._online():
                bad += 1
                if bad >= (4 if self.url else 10):
                    log.warning("tunnel stopped answering; starting a new one")
                    return
            self.wake.wait(120 if self.url and posted and not bad else 5 if not self.url else 15)

    def _healthy(self, url):
        """Asks Cloudflare's edge for our name directly. Looking up a minutes-old name can fail, and
        Windows then remembers the failure for a while, so the parent domain's address is used."""
        host = url[8:]
        try:
            raw = socket.create_connection(("trycloudflare.com", 443), timeout=10)
            with ssl.create_default_context().wrap_socket(raw, server_hostname=host) as s:
                s.sendall(f"GET /health HTTP/1.1\r\nHost: {host}\r\nUser-Agent: CopyHop\r\nConnection: close\r\n\r\n".encode())
                got = b""
                while part := s.recv(4096):
                    got += part
            if got.startswith(b"HTTP/1.1 200") and self.cfg.id.encode() in got:
                return True
            log.info("tunnel check: %s", got[:40])
        except Exception as e:
            log.info("tunnel check: %r", e)
        return False

    def _online(self):
        try:
            self._get("https://www.cloudflare.com/cdn-cgi/trace")
            return True
        except Exception:
            return False

    @staticmethod
    def _get(url):
        r = urllib.request.Request(url, headers={"User-Agent": "CopyHop"})
        with urllib.request.urlopen(r, timeout=10) as f:
            return f.read(4000).decode("utf8", "replace")

    def _post(self, url):
        topic = "ch" + derive(self.cfg.key, "topic").hex()[:40]
        try:
            r = urllib.request.Request(NTFY + topic, data=seal(self.cfg.key, url).encode(), headers={"User-Agent": "CopyHop"})
            urllib.request.urlopen(r, timeout=15).close()
            return True
        except Exception as e:
            log.info("could not post the address: %s", e)
            return False
