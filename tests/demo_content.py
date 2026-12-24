"""Sample history for screenshots and tests."""
import io
import math

from PIL import Image, ImageDraw


def picture():
    im = Image.new("RGB", (1280, 720)); dr = ImageDraw.Draw(im)
    for y in range(720): t = y / 720; dr.line((0, y, 1280, y), fill=(int(38 + 215 * t), int(84 + 96 * t), int(124 + 10 * t)))
    dr.ellipse((820, 300, 980, 460), fill="#fff1c9")
    for base, amp, col in ((470, 90, "#3f6f7a"), (550, 70, "#23525a"), (630, 50, "#12363b")):
        dr.polygon([(0, 720)] + [(x, base - amp * math.sin(x / (110 + base / 8) + base)) for x in range(0, 1290, 10)] + [(1280, 720)], fill=col)
    return im


def fill(s, tmp):
    s.db.add_text("https://example.com/a/fairly/long/link/that/should/wrap?with=some&query=parameters&that=go&on=forever", "Pixel 8")
    (tmp / "Assignment 3 final.pdf").write_bytes(b"0" * 2_400_000); s.db.add_file(tmp / "Assignment 3 final.pdf", "pc")
    b = io.BytesIO(); picture().save(b, "PNG")
    s.on_pc_copy(("image", b.getvalue(), "x")); r = s.db.add_text("ssh -p 2222 user@host\ncd project && ls -la", "pc"); s.db.set_pinned(r["id"], True)
    s.db.add_text("Meeting moved to 4:30, room 12", "Pixel 8")
