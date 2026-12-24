"""Serves sample data on test ports for screenshots; stops by itself after a minute."""
import io, json, math, os, sys, tempfile, time
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix="copyhop-demo-"))
os.environ["COPYHOP_DATA"], os.environ["COPYHOP_RECEIVED"] = str(tmp / "data"), str(tmp / "r")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pc"))
(tmp / "data").mkdir(); (tmp / "data/config.json").write_text(json.dumps({"port": 28775, "pair_port": 28776, "ui_port": 28774, "relay_port": 28777, "control_port": 28778, "paired_once": False, "local_key": "demo"}))
import store as st; from server import Server; from PIL import Image, ImageDraw
class C: paused = False; __getattr__ = lambda s, n: (lambda *a: None); hotkey_ok = True; hotkey_name = "Ctrl+Alt+V"
s = Server(st.Config(), st.Store(), C(), None); s.start(); s.pair_url = lambda: "https://github.com/stym01/copyhop"  # never a real code in screenshots
import demo_content; demo_content.fill(s, tmp)
print("ready", flush=True); time.sleep(25); os._exit(0)
