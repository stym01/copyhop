"""Configuration, TLS identity and the history database."""
import datetime
import hashlib
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import sqlite3
import threading
import time
from pathlib import Path

VERSION = "0.9.0"
HERE = Path(__file__).resolve().parent                       # code and pages, also inside the packaged app
DATA = Path(os.environ.get("COPYHOP_DATA") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CopyHop")
IMAGES = DATA / "images"
THUMBS = DATA / "thumbs"
RECEIVED = Path(os.environ.get("COPYHOP_RECEIVED") or Path.home() / "Downloads" / "CopyHop")

SAFE_IMAGE_MIMES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp"}


class Config:
    def __init__(self):
        for d in (DATA, IMAGES, THUMBS, RECEIVED):
            d.mkdir(parents=True, exist_ok=True)
        self.path = DATA / "config.json"
        self.d = json.loads(self.path.read_text("utf8")) if self.path.exists() else {}
        self.d.setdefault("id", secrets.token_hex(4))
        self.d.setdefault("key", secrets.token_urlsafe(32))
        self.d.setdefault("local_key", secrets.token_urlsafe(32))
        self.d.setdefault("name", socket.gethostname())
        names = ("ui_port", "port", "pair_port", "relay_port", "control_port")
        if not all(n in self.d for n in names):
            for n, p in zip(names, free_ports(len(names))):
                self.d.setdefault(n, p)
        self.d.setdefault("internet", False)  # uses outside services, so it is the user's choice
        self.d.setdefault("paired_once", False)
        self.save()
        self.cert, self.cert_key = DATA / "cert.pem", DATA / "cert.key"
        if not (self.cert.exists() and self.cert_key.exists()):
            self._make_cert()
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        c = x509.load_pem_x509_certificate(self.cert.read_bytes())
        self.fingerprint = c.fingerprint(hashes.SHA256()).hex()

    def __getattr__(self, k):
        try:
            return self.__dict__["d"][k]
        except KeyError:
            raise AttributeError(k)

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.d, indent=1), "utf8")
        os.replace(tmp, self.path)

    def reset_pairing(self):
        self.d["key"] = secrets.token_urlsafe(32)
        self.save()

    def _make_cert(self):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
        k = ec.generate_private_key(ec.SECP256R1())
        n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CopyHop")])
        now = datetime.datetime.now(datetime.timezone.utc)
        c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key())
             .serial_number(x509.random_serial_number())
             .not_valid_before(now - datetime.timedelta(days=2))
             .not_valid_after(now + datetime.timedelta(days=7300))
             .sign(k, hashes.SHA256()))
        self.cert_key.write_bytes(k.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self.cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))


def free_ports(n):
    """A run of n free ports, so another program using one never stops the app from starting."""
    for base in (8784, *range(18784, 48000, 1000)):
        socks = []
        try:
            for i in range(n):
                s = socket.socket()
                socks.append(s)
                s.bind(("0.0.0.0", base + i))
            return [base + i for i in range(n)]
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    raise OSError("No free network ports")


def lan_ips():
    """Addresses a phone could reach, the default route's first."""
    out = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 53))  # UDP connect: picks a route, sends nothing
        out.append(s.getsockname()[0])
    except OSError:
        pass
    finally:
        s.close()
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in out and not ip.startswith(("127.", "169.254.", "192.168.56.")):
                out.append(ip)
    except OSError:
        pass
    return out


_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def safe_name(name):
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", name or "").strip(" .")
    stem, ext = os.path.splitext(name)
    if stem.split(".")[0].lower() in _RESERVED:
        stem = "_" + stem
    return (stem[:120] or "file") + ext[:20]


def unique_path(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / safe_name(name)
    stem, ext, i = p.stem, p.suffix, 1
    while p.exists() or p.with_name(p.name + ".part").exists():
        p = folder / f"{stem} ({i}){ext}"
        i += 1
    return p


def guess_mime(name):
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(DATA / "history.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS items(
              id INTEGER PRIMARY KEY AUTOINCREMENT, seq INTEGER NOT NULL, kind TEXT NOT NULL,
              text TEXT, path TEXT, name TEXT, mime TEXT, size INTEGER, source TEXT NOT NULL,
              ts REAL NOT NULL, pinned INTEGER NOT NULL DEFAULT 0, hash TEXT, owned INTEGER NOT NULL DEFAULT 0,
              push INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS items_seq ON items(seq);
            CREATE INDEX IF NOT EXISTS items_hash ON items(hash);
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v INTEGER);
            INSERT OR IGNORE INTO meta VALUES('seq', 0);
        """)

    def _next_seq(self):
        self.db.execute("UPDATE meta SET v=v+1 WHERE k='seq'")
        return self.last_seq()

    def last_seq(self):
        with self.lock:
            return self.db.execute("SELECT v FROM meta WHERE k='seq'").fetchone()[0]

    @staticmethod
    def public(r, limit=4000):
        d = {k: r[k] for k in ("id", "seq", "kind", "name", "mime", "size", "source", "ts")}
        d["pinned"] = bool(r["pinned"])
        d["push"] = r["push"] == r["seq"]  # explicitly sent, so the phone should download it
        t = r["text"]
        if t is not None:
            d["text"], d["cut"] = t[:limit], len(t) > limit
        return d

    def add(self, kind, source, digest, text=None, path=None, name=None, mime=None, size=0, owned=0):
        """Insert, or move an identical earlier item back to the top."""
        with self.lock, self.db:
            old = self.db.execute("SELECT * FROM items WHERE hash=? AND kind=?", (digest, kind)).fetchone()
            seq = self._next_seq()
            if old and (kind == "text" or (old["path"] and os.path.exists(old["path"]))):
                self.db.execute("UPDATE items SET seq=?, ts=?, source=? WHERE id=?",
                                (seq, time.time(), source, old["id"]))
                return self.get(old["id"]), False
            cur = self.db.execute(
                "INSERT INTO items(seq,kind,text,path,name,mime,size,source,ts,hash,owned) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (seq, kind, text, str(path) if path else None, name, mime, size, source, time.time(), digest, owned))
            return self.get(cur.lastrowid), True

    def add_text(self, text, source):
        h = hashlib.sha256(text.encode("utf8", "surrogatepass")).hexdigest()
        text = text.encode("utf8", "replace").decode("utf8")
        return self.add("text", source, h, text=text, size=len(text))[0]

    def add_file(self, path, source, owned=0, digest=None):
        p = Path(path)
        st = p.stat()
        mime = guess_mime(p.name)
        kind = "image" if mime in SAFE_IMAGE_MIMES else "file"
        digest = digest or hashlib.sha256(f"{p}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()
        return self.add(kind, source, digest, path=p, name=p.name, mime=mime, size=st.st_size, owned=owned)

    def same_picture(self, path, source):
        """Some phones also copy each screenshot to the clipboard, re-encoded, so it arrives twice."""
        from PIL import Image, ImageChops, ImageStat
        with self.lock:
            r = self.db.execute("SELECT * FROM items WHERE kind='image' AND source=? AND ts>? ORDER BY seq DESC LIMIT 1",
                                (source, time.time() - 60)).fetchone()
        if not r or not os.path.isfile(r["path"]) or os.path.samefile(r["path"], path):
            return None
        try:
            with Image.open(path) as a, Image.open(r["path"]) as b:
                if a.size != b.size:
                    return None
                diff = ImageStat.Stat(ImageChops.difference(a.convert("RGB"), b.convert("RGB")))
                return r if max(diff.mean) < 0.5 and max(hi for _, hi in diff.extrema) < 48 else None
        except Exception:
            return None

    def get(self, item_id):
        with self.lock:
            return self.db.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()

    def list(self, before=None, q="", kind="", limit=60, since=None):
        sql, args = "SELECT * FROM items WHERE 1=1", []
        if before:
            sql += " AND seq<?"; args.append(before)
        if since is not None:
            sql += " AND seq>?"; args.append(since)
        if kind == "pinned":
            sql += " AND pinned=1"
        elif kind:
            sql += " AND kind=?"; args.append(kind)
        if q:
            esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            sql += " AND (text LIKE ? ESCAPE '\\' OR name LIKE ? ESCAPE '\\')"
            args += [f"%{esc}%"] * 2
        with self.lock:
            return self.db.execute(sql + " ORDER BY seq DESC LIMIT ?", (*args, limit)).fetchall()

    def set_pinned(self, item_id, on):
        with self.lock, self.db:
            self.db.execute("UPDATE items SET pinned=? WHERE id=?", (int(on), item_id))

    def bump(self, item_id, source):
        with self.lock, self.db:
            self.db.execute("UPDATE items SET seq=?, ts=?, source=? WHERE id=?",
                            (self._next_seq(), time.time(), source, item_id))
            return self.get(item_id)

    def mark_push(self, item_id):
        with self.lock, self.db:
            self.db.execute("UPDATE items SET push=seq WHERE id=?", (item_id,))
            return self.get(item_id)

    def _forget(self, r):
        # Only clipboard images live inside our data folder. Received files are the
        # user's own copies in Downloads, and PC files are originals: never delete those.
        if r["path"] and r["owned"] and Path(r["path"]).parent == IMAGES:
            Path(r["path"]).unlink(missing_ok=True)
        (THUMBS / f"{r['id']}.jpg").unlink(missing_ok=True)

    def delete(self, item_id):
        with self.lock, self.db:
            r = self.get(item_id)
            if r:
                self._forget(r)
                self.db.execute("DELETE FROM items WHERE id=?", (item_id,))

    def clear(self):
        with self.lock, self.db:
            for r in self.db.execute("SELECT * FROM items WHERE pinned=0").fetchall():
                self._forget(r)
            self.db.execute("DELETE FROM items WHERE pinned=0")

    def thumb(self, r):
        out = THUMBS / f"{r['id']}.jpg"
        if not out.exists():
            from PIL import Image, ImageOps
            with Image.open(r["path"]) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail((640, 640))
                if im.mode != "RGB":
                    im = im.convert("RGBA")
                    bg = Image.new("RGB", im.size, "white")
                    bg.paste(im, mask=im.split()[3])
                    im = bg
                im.save(out, quality=82)
        return out

    def stats(self):
        with self.lock:
            n, s = self.db.execute("SELECT COUNT(*), COALESCE(SUM(CASE WHEN owned=1 THEN size END),0) FROM items").fetchone()
        return {"count": n, "bytes": s, "free": shutil.disk_usage(DATA).free}
