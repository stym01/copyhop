"""Optional helpers, fetched from their official releases the first time they are needed.

Each download is pinned to an exact version and SHA-256, so a changed file is refused.
"""
import hashlib
import os
import shutil
import threading
import urllib.request
import zipfile

import store as st

TOOLS = {
    "cloudflared": ("https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/cloudflared-windows-amd64.exe",
                    "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264", "cloudflared.exe"),
    "scrcpy": ("https://github.com/Genymobile/scrcpy/releases/download/v5.2/scrcpy-win64-v5.2.zip",
               "f5f70ed1f7fa09577f1b6d79743623bfd52f325c5e4d3c37eec6771d8234e0fa", "scrcpy.exe"),
}
_locks = {name: threading.Lock() for name in TOOLS}


def folder(name):
    return st.DATA / "tools" / f"{name}-{TOOLS[name][1][:8]}"


def path(name, exe=None):
    """Where the tool is, or None if it hasn't been fetched yet."""
    p = folder(name) / (exe or TOOLS[name][2])
    return str(p) if p.exists() else None


def adb():
    return path("scrcpy", "adb.exe")  # scrcpy's release includes it


def fetch(name, progress=lambda pct: None):
    url, want, exe = TOOLS[name]
    with _locks[name]:
        if path(name):
            return path(name)
        dest, tmp = folder(name), st.DATA / "tools" / f"{name}.part"
        dest.parent.mkdir(parents=True, exist_ok=True)
        h, got = hashlib.sha256(), 0
        try:
            r = urllib.request.Request(url, headers={"User-Agent": "CopyHop"})
            with urllib.request.urlopen(r, timeout=30) as src, open(tmp, "wb") as out:
                total = int(src.headers.get("Content-Length") or 0)
                while chunk := src.read(1 << 18):
                    out.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if total:
                        progress(got * 100 // total)
            if h.hexdigest() != want:
                raise OSError("The download was damaged or changed, so it was not used.")
            work = dest.with_name(dest.name + ".new")
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir()
            if url.endswith(".zip"):
                with zipfile.ZipFile(tmp) as z:
                    for i in z.infolist():  # flat: every file sits next to the exe
                        if not i.is_dir():
                            with z.open(i) as a, open(work / os.path.basename(i.filename), "wb") as b:
                                shutil.copyfileobj(a, b)
            else:
                shutil.move(tmp, work / exe)
            os.replace(work, dest)
        finally:
            tmp.unlink(missing_ok=True)
        return path(name)
