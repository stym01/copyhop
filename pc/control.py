"""See and control the phone from this PC, through the CopyHop link instead of a cable.

adb/scrcpy --> 127.0.0.1:control_port --> (phone dials back over its own encrypted link) --> the phone's adb service
"""
import asyncio
import logging
import os
import secrets
import subprocess
import threading

import tools

log = logging.getLogger("control")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Control:
    def __init__(self, cfg, server):
        self.cfg, self.server = cfg, server
        self.waiting = {}
        self.busy = threading.Lock()
        self.target = f"127.0.0.1:{cfg.control_port}"

    async def listen(self):
        await asyncio.start_server(self._accept, "127.0.0.1", self.cfg.control_port)

    async def _accept(self, reader, writer):
        """A local program wants the phone: ask the phone to dial back, then join the two."""
        q = self.server.phone_queue()
        if not q:
            writer.close()
            return
        ticket, taken = secrets.token_hex(16), asyncio.Event()
        self.waiting[ticket] = (reader, writer, taken)
        q.put_nowait({"type": "dial", "id": ticket})
        try:
            await asyncio.wait_for(taken.wait(), 40)
        except asyncio.TimeoutError:
            if self.waiting.pop(ticket, None):
                writer.close()

    def take(self, ticket):
        w = self.waiting.pop(ticket, None)
        if w:
            w[2].set()
            return w[0], w[1]

    # ---- the button --------------------------------------------------------
    @staticmethod
    def _adb(*a, timeout=30):
        r = subprocess.run([tools.adb(), *a], capture_output=True, text=True, encoding="utf8",
                           errors="replace", timeout=timeout, creationflags=NOWIN)
        return (r.stdout + r.stderr).strip()

    def connect(self):
        """Returns None when adb reaches the phone, otherwise what to tell the user."""
        if not self.server.phones:
            return "Your phone isn't connected right now."
        if not self.cfg.d.get("usb_done"):
            return "usb"  # the page turns this into the one-time setup steps
        tools.fetch("scrcpy")
        try:
            if self._adb("-s", self.target, "shell", "echo", "ok", timeout=8) == "ok":
                self._keep_port()
                return None
        except subprocess.TimeoutExpired:
            pass
        self._adb("disconnect", self.target)
        out = ""
        for _ in range(2):
            try:
                out = self._adb("connect", self.target, timeout=45)
                if self._adb("-s", self.target, "wait-for-device", "shell", "echo", "ok", timeout=20).endswith("ok"):
                    self._keep_port()
                    return None
            except subprocess.TimeoutExpired:
                pass
            self._adb("disconnect", self.target)
        log.info("adb connect: %s", out)
        return ("Your phone didn't allow control. In CopyHop on the phone, check that Let my PC control this phone is on. "
                "After restarting the phone, connect it to Wi-Fi once.")

    def _keep_port(self):
        """After a phone restart we arrive through wireless debugging, which needs Wi-Fi.
        Switch to the plain port, which also works on mobile data, and turn the former off again."""
        if self._adb("-s", self.target, "shell", "getprop", "service.adb.tcp.port") == "5555":
            return
        self._adb("-s", self.target, "tcpip", "5555")
        self._adb("disconnect", self.target)
        self._adb("connect", self.target, timeout=45)
        self._adb("-s", self.target, "wait-for-device", "shell", "settings", "put", "global", "adb_wifi_enabled", "0", timeout=20)

    def open(self):
        if not self.busy.acquire(blocking=False):
            return "Already connecting."
        try:
            problem = self.connect()
            if problem:
                return problem
            slow = self.server.far
            quality = ["--max-size=800", "--video-bit-rate=1M", "--max-fps=20", "--no-audio"] if slow else ["--max-size=1280", "--video-bit-rate=4M"]
            # CopyHop already handles the clipboard, so scrcpy must not do it as well.
            subprocess.Popen([tools.path("scrcpy"), "-s", self.target, "--window-title=Phone", "--no-clipboard-autosync", "--stay-awake", *quality],
                             creationflags=NOWIN, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env={**os.environ, "ADB": tools.adb()})
            return None
        except subprocess.TimeoutExpired:
            return "The phone took too long to answer. Try again."
        except OSError as e:
            return f"Couldn't get what's needed: {e}"
        finally:
            self.busy.release()
