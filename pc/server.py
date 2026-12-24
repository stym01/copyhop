"""HTTP side: a TLS port for the phone, a localhost page for the PC, a pairing port."""
import asyncio
import hashlib
import hmac
import io
import json
import logging
import os
import shutil
import socket
import ssl
import threading
import time
import urllib.parse
from pathlib import Path

from aiohttp import web

import control
import store as st
import tunnel
import usb_setup

HERE = st.HERE
APK = next((p for p in (HERE / "CopyHop.apk", HERE.parent / "CopyHop.apk") if p.exists()), HERE / "CopyHop.apk")
PAIR_SECONDS = 600


class Server:
    def __init__(self, cfg, db, clip, notify):
        self.cfg, self.db, self.clip, self.notify = cfg, db, clip, notify
        self.listeners = set()       # (queue, is_phone)
        self.phones = {}             # name -> open connection count
        self.phone_links = []        # (queue, came through the internet), newest last
        self.control = control.Control(cfg, self)
        self.pair_until = 0
        self.batches = {}            # batch id -> [paths]
        self.loop = None
        self.started = threading.Event()
        self.error = None
        self.startup = None          # set by the app: startup() reads, startup(True/False) changes
        self.tunnel = tunnel.Tunnel(cfg, cfg.relay_port, lambda url: self.publish({"type": "tunnel", "url": url}))

    # ---- lifecycle -------------------------------------------------------
    def start(self):
        threading.Thread(target=self._run, daemon=True, name="server").start()
        self.started.wait(20)
        if self.error:
            raise self.error

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._serve())
        except Exception as e:
            self.error = e
            self.started.set()
            return
        self.started.set()
        self.loop.run_forever()

    async def _serve(self):
        async def listen(app, host, port, tls=None):
            runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
            await runner.setup()
            await web.TCPSite(runner, host, port, ssl_context=tls).start()

        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(self.cfg.cert, self.cfg.cert_key)
        await listen(self._app(local=True), "127.0.0.1", self.cfg.ui_port)
        await listen(self._app(local=False), "0.0.0.0", self.cfg.port, tls)
        await listen(self._pair_app(), "0.0.0.0", self.cfg.pair_port)
        await listen(tunnel.relay_app(self.cfg), "127.0.0.1", self.cfg.relay_port)
        await self.control.listen()
        server = self

        class Finder(asyncio.DatagramProtocol):
            def connection_made(self, t):
                self.t = t

            def datagram_received(self, data, addr):
                if data == f"COPYHOP?{server.cfg.id}".encode():
                    self.t.sendto(f"COPYHOP!{server.cfg.id}:{server.cfg.port}".encode(), addr)

        await self.loop.create_datagram_endpoint(Finder, local_addr=("0.0.0.0", self.cfg.port))

    # ---- apps ------------------------------------------------------------
    def _app(self, local):
        cfg = self.cfg
        hosts = {f"127.0.0.1:{cfg.ui_port}", f"localhost:{cfg.ui_port}"}

        @web.middleware
        async def guard(req, handler):
            if local:
                if req.host not in hosts:  # DNS rebinding
                    raise web.HTTPForbidden()
                given, want = req.cookies.get("k") or req.headers.get("X-Key", ""), cfg.local_key
                if req.path == "/open":
                    given = req.query.get("k", "")
            else:
                given, want = req.headers.get("X-Key", ""), cfg.key
            if not hmac.compare_digest(given.encode(), want.encode()):
                raise web.HTTPUnauthorized(text="Not paired")
            resp = await handler(req)
            if not resp.prepared:
                resp.headers["X-Content-Type-Options"] = "nosniff"
            return resp

        app = web.Application(middlewares=[guard], client_max_size=32 << 20)
        app["local"] = local
        r = app.router
        r.add_get("/api/status", self.status)
        r.add_get("/api/items", self.items)
        r.add_get("/api/events", self.events)
        r.add_get("/api/items/{id:\\d+}", self.item)
        r.add_get("/api/items/{id:\\d+}/blob", self.blob)
        r.add_get("/api/items/{id:\\d+}/thumb", self.thumb)
        r.add_post("/api/items/{id:\\d+}/copy", self.copy)
        r.add_post("/api/items/{id:\\d+}/push", self.push)
        r.add_post("/api/items/{id:\\d+}/pin", self.pin)
        r.add_delete("/api/items/{id:\\d+}", self.delete)
        r.add_post("/api/text", self.text)
        r.add_post("/api/upload", self.upload)
        if not local:
            r.add_get("/api/dial/{id:[0-9a-f]+}", self.dial)
        if local:
            r.add_post("/api/control", self.control_phone)
            r.add_post("/api/usb", self.usb)
            r.add_post("/api/startup", self.set_startup)
            r.add_get("/open", self.open)
            r.add_get("/", self.index)
            r.add_get("/api/pair", self.pair_info)
            r.add_get("/api/pair.png", self.pair_png)
            r.add_post("/api/pair/reset", self.pair_reset)
            r.add_post("/api/clear", self.clear)
            r.add_post("/api/internet", self.internet)
            r.add_post("/api/sendpaths", self.sendpaths)
            r.add_post("/api/items/{id:\\d+}/reveal", self.reveal)
        return app

    def _pair_app(self):
        """Plain HTTP because the phone has nothing installed yet. It holds no secrets:
        the pairing key travels in the URL fragment, which browsers never send."""
        async def page(req):
            if time.time() > self.pair_until:
                raise web.HTTPNotFound(text="Open 'Pair phone' on the PC first, then scan again.")
            return web.FileResponse(HERE / "pair.html", headers={"Cache-Control": "no-store"})

        async def apk(req):
            if time.time() > self.pair_until or not APK.exists():
                raise web.HTTPNotFound(text="Open 'Pair phone' on the PC first, then try again.")
            return web.FileResponse(APK, headers={
                "Content-Type": "application/vnd.android.package-archive",
                "Content-Disposition": 'attachment; filename="CopyHop.apk"'})

        app = web.Application()
        app.router.add_get("/", page)
        app.router.add_get("/CopyHop.apk", apk)
        return app

    # ---- events ----------------------------------------------------------
    def publish(self, event):
        """Safe from any thread."""
        def go():
            for q in list(self.listeners):
                q.put_nowait(event)
        self.loop.call_soon_threadsafe(go)

    def publish_item(self, row, push=False):
        if push:
            row = self.db.mark_push(row["id"])
        self.publish({"type": "item", "item": self.db.public(row, 200_000)})

    async def events(self, req):
        local = req.app["local"]
        name = urllib.parse.unquote(req.headers.get("X-Device", ""))[:60] or "Phone"
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store"})
        await resp.prepare(req)
        q = asyncio.Queue()

        async def send(e):
            await resp.write(b"data: " + json.dumps(e).encode() + b"\n\n")

        self.listeners.add(q)
        if not local:
            self.phones[name] = self.phones.get(name, 0) + 1
            link = (q, req.remote == "127.0.0.1")  # only the tunnel relay connects from this PC
            self.phone_links.append(link)
            if not self.cfg.d["paired_once"]:
                self.cfg.d["paired_once"] = True
                self.cfg.save()
            self.publish({"type": "phones", "phones": self.online()})
        try:
            await send({"type": "hello", "version": st.VERSION, "seq": self.db.last_seq(), "name": self.cfg.name,
                        "ips": st.lan_ips(), "phones": self.online(), "tunnel": self.tunnel.url})
            while True:
                try:
                    await send(await asyncio.wait_for(q.get(), 15))
                except asyncio.TimeoutError:
                    await send({"type": "ping"})
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            self.listeners.discard(q)
            if not local:
                self.phone_links.remove(link)
                self.phones[name] -= 1
                if not self.phones[name]:
                    del self.phones[name]
                self.publish({"type": "phones", "phones": self.online()})
        return resp

    def phone_queue(self):
        return self.phone_links[-1][0] if self.phone_links else None

    @property
    def far(self):
        return bool(self.phone_links) and self.phone_links[-1][1]

    async def dial(self, req):
        ends = self.control.take(req.match_info["id"])
        if not ends:
            raise web.HTTPNotFound()
        ws = web.WebSocketResponse(max_msg_size=1 << 20, compress=False)
        await ws.prepare(req)
        await tunnel.join(ws, *ends)
        return ws

    async def usb(self, req):
        try:
            missing = await asyncio.to_thread(usb_setup.run, self.cfg, APK)
        except usb_setup.Problem as e:
            raise web.HTTPConflict(text=str(e))
        except Exception as e:
            logging.exception("usb setup")
            raise web.HTTPConflict(text=f"That didn't work: {e}")
        self.cfg.d["usb_done"] = True
        self.cfg.save()
        return web.json_response({"missing": missing})

    async def set_startup(self, req):
        if self.startup:
            self.startup(bool((await req.json()).get("on")))
        return web.json_response({"ok": True})

    async def control_phone(self, req):
        problem = await asyncio.to_thread(self.control.open)
        if problem:
            raise web.HTTPConflict(text=problem)
        return web.json_response({"ok": True})

    def online(self):
        return sorted(self.phones)

    # ---- content arriving from this PC -----------------------------------
    def on_pc_copy(self, content):
        kind = content[0]
        if kind == "text":
            self.publish_item(self.db.add_text(content[1], "pc"))
        elif kind == "image":
            _, png, digest = content
            p = st.IMAGES / time.strftime(f"PC %Y-%m-%d %H-%M-%S {digest[:6]}.png")
            if not p.exists():
                p.write_bytes(png)
            row, new = self.db.add_file(p, "pc", owned=1, digest=digest)
            if row["path"] != str(p):
                p.unlink(missing_ok=True)  # same picture as before, keep the first copy
            self.publish_item(row)
        else:
            for f in reversed(content[1][:30]):
                if os.path.isfile(f):
                    self.publish_item(self.db.add_file(f, "pc")[0])

    async def sendpaths(self, req):
        paths = [p for p in (await req.json())["paths"] if os.path.isfile(p)]
        for p in paths:
            self.publish_item(self.db.add_file(p, "pc")[0], push=True)
        return web.json_response({"sent": len(paths), "phones": self.online()})

    # ---- handlers --------------------------------------------------------
    def _row(self, req, need_file=False):
        r = self.db.get(int(req.match_info["id"]))
        if not r:
            raise web.HTTPNotFound(text="That item was deleted")
        if need_file and not (r["path"] and os.path.isfile(r["path"])):
            raise web.HTTPNotFound(text="The file was moved or deleted on the PC")
        return r

    async def status(self, req):
        return web.json_response({"name": self.cfg.name, "version": st.VERSION, "paired_once": self.cfg.d["paired_once"],
                                  "internet_state": self.tunnel.state, "usb_done": bool(self.cfg.d.get("usb_done")),
                                  "startup": bool(self.startup and self.startup()), "hotkey_name": self.clip.hotkey_name, "phones": self.online(),
                                  "paused": self.clip.paused, "internet": bool(self.tunnel.url),
                                  "internet_on": self.cfg.d["internet"], "far": self.far, "hotkey": self.clip.hotkey_ok, **self.db.stats()})

    async def items(self, req):
        q = req.query
        rows = self.db.list(before=int(q.get("before", 0)) or None, q=q.get("q", ""), kind=q.get("kind", ""),
                            limit=min(int(q.get("limit", 60)), 200),
                            since=int(q["since"]) if "since" in q else None)
        return web.json_response({"items": [self.db.public(r) for r in rows]})

    async def item(self, req):
        return web.json_response(self.db.public(self._row(req), 50_000_000))

    async def blob(self, req):
        r = self._row(req, True)
        inline = r["mime"] in st.SAFE_IMAGE_MIMES and "dl" not in req.query
        name = urllib.parse.quote(r["name"])
        return web.FileResponse(r["path"], headers={
            "Content-Type": r["mime"],
            "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{name}"})

    async def thumb(self, req):
        r = self._row(req, True)
        if r["kind"] != "image":
            raise web.HTTPNotFound()
        try:
            p = await asyncio.to_thread(self.db.thumb, r)
        except Exception:
            raise web.HTTPNotFound(text="No preview")
        return web.FileResponse(p, headers={"Content-Type": "image/jpeg", "Cache-Control": "private, max-age=86400"})

    def _to_clipboard(self, r):
        if r["kind"] == "text":
            self.clip.set_text(r["text"])
        elif r["kind"] == "image":
            self.clip.set_image(r["path"])
        else:
            self.clip.set_files([r["path"]])

    async def copy(self, req):
        r = self._row(req, False)
        if r["kind"] != "text":
            self._row(req, True)
        await asyncio.to_thread(self._to_clipboard, r)
        # From the PC page this counts as a fresh PC copy, so the phone gets it too.
        self.publish_item(self.db.bump(r["id"], "pc" if req.app["local"] else r["source"]))
        return web.json_response({"ok": True})

    async def push(self, req):
        r = self._row(req, False)
        self.publish_item(self.db.bump(r["id"], "pc"), push=True)
        return web.json_response({"ok": True, "phones": self.online()})

    async def pin(self, req):
        self.db.set_pinned(self._row(req)["id"], bool((await req.json()).get("on")))
        self.publish({"type": "changed"})
        return web.json_response({"ok": True})

    async def delete(self, req):
        self.db.delete(int(req.match_info["id"]))
        self.publish({"type": "changed"})
        return web.json_response({"ok": True})

    async def internet(self, req):
        self.tunnel.set_enabled(bool((await req.json()).get("on")))
        return web.json_response({"ok": True})

    async def clear(self, req):
        await asyncio.to_thread(self.db.clear)
        self.publish({"type": "changed"})
        return web.json_response({"ok": True})

    def _device(self, req):
        return "pc" if req.app["local"] else (
            urllib.parse.unquote(req.headers.get("X-Device", ""))[:60] or "Phone")

    async def text(self, req):
        t = (await req.json()).get("text", "")
        if not t.strip():
            raise web.HTTPBadRequest(text="Nothing to send")
        await asyncio.to_thread(self.clip.set_text, t)
        row = self.db.add_text(t, self._device(req))
        self.publish_item(row)
        return web.json_response({"id": row["id"], "seq": row["seq"]})

    async def upload(self, req):
        """Raw body, streamed to disk. ?name= &shot=1 &batch= """
        q, local = req.query, req.app["local"]
        size = req.content_length or 0
        if size + (500 << 20) > shutil.disk_usage(st.RECEIVED).free:
            raise web.HTTPInsufficientStorage(text="The PC is almost out of disk space")
        folder = st.RECEIVED / ("Sent from PC" if local else "Screenshots" if q.get("shot") else "")
        dest = st.unique_path(folder, q.get("name") or "file")
        part = dest.with_name(dest.name + ".part")
        h, got = hashlib.sha256(), 0
        try:
            with open(part, "wb") as f:
                async for chunk in req.content.iter_chunked(1 << 18):
                    h.update(chunk)
                    got += len(chunk)
                    await asyncio.to_thread(f.write, chunk)
            if req.content_length is not None and got != size:
                raise web.HTTPBadRequest(text="Upload was cut off")
            os.replace(part, dest)
        except ConnectionError:  # phone left Wi-Fi mid-upload; it keeps the file and retries
            part.unlink(missing_ok=True)
            raise web.HTTPBadRequest(text="Upload was cut off")
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        if not local and not q.get("batch") and st.guess_mime(dest.name) in st.SAFE_IMAGE_MIMES:
            twin = await asyncio.to_thread(self.db.same_picture, dest, self._device(req))
            if twin:
                dest.unlink(missing_ok=True)
                return web.json_response({"id": twin["id"], "seq": twin["seq"]})
        row, new = self.db.add_file(dest, self._device(req), owned=1, digest=h.hexdigest())
        if not new and row["path"] != str(dest):
            dest.unlink(missing_ok=True)  # a retry of something we already have
        if not local:
            try:
                await asyncio.to_thread(self._file_to_clipboard, row, q.get("batch"))
            except Exception:
                logging.exception("could not put the file on the clipboard")
            self.notify("Screenshot from phone" if q.get("shot") else "File from phone", row["name"])
        self.publish_item(row, push=local)
        return web.json_response({"id": row["id"], "seq": row["seq"]})

    def _file_to_clipboard(self, row, batch):
        if batch:
            paths = self.batches.setdefault(batch, [])
            paths.append(row["path"])
            while len(self.batches) > 20:
                self.batches.pop(next(iter(self.batches)))
            if len(paths) > 1:
                return self.clip.set_files(paths)
        self._to_clipboard(row)

    # ---- PC-only pages ---------------------------------------------------
    async def open(self, req):
        resp = web.HTTPFound("/" + {"pair": "#pair", "usb": "#usb"}.get(req.query.get("page"), ""))
        resp.set_cookie("k", self.cfg.local_key, httponly=True, samesite="Strict", max_age=10 ** 8)
        return resp

    async def index(self, req):
        return web.FileResponse(HERE / "ui.html", headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                       "img-src 'self' data:; connect-src 'self'; form-action 'none'; "
                                       "base-uri 'none'; frame-ancestors 'none'"})

    async def reveal(self, req):
        import subprocess
        r = self._row(req, True)
        subprocess.Popen(f'explorer /select,"{r["path"]}"')
        return web.json_response({"ok": True})

    def pair_params(self):
        return urllib.parse.urlencode({
            "h": ",".join(st.lan_ips()), "p": self.cfg.port, "k": self.cfg.key,
            "f": self.cfg.fingerprint, "id": self.cfg.id, "n": self.cfg.name})

    def pair_url(self):
        ip = (st.lan_ips() or ["127.0.0.1"])[0]
        return f"http://{ip}:{self.cfg.pair_port}/#{self.pair_params()}"

    async def pair_info(self, req):
        self.pair_until = time.time() + PAIR_SECONDS
        ips = st.lan_ips()
        return web.json_response({"address": f"{ips[0]}:{self.cfg.pair_port}" if ips else None,
                                  "apk": APK.exists(), "phones": self.online()})

    async def pair_png(self, req):
        import qrcode
        b = io.BytesIO()
        qrcode.make(self.pair_url(), box_size=8, border=3,
                    error_correction=qrcode.constants.ERROR_CORRECT_L).save(b, "PNG")
        return web.Response(body=b.getvalue(), content_type="image/png", headers={"Cache-Control": "no-store"})

    async def pair_reset(self, req):
        self.cfg.reset_pairing()
        return web.json_response({"ok": True, "note": "restart"})
