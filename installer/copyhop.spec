# PyInstaller: one folder, no console. Run through scripts/build-windows.ps1
import os
root = os.path.abspath(os.path.join(SPECPATH, ".."))
pc = os.path.join(root, "pc")
a = Analysis([os.path.join(pc, "copyhop.pyw")], pathex=[pc],
             datas=[(os.path.join(pc, f), ".") for f in ("ui.html", "pair.html", "copyhop.ico")]
                   + [(os.path.join(root, "CopyHop.apk"), "."), (os.path.join(root, "LICENSE"), "."), (os.path.join(root, "THIRD_PARTY.md"), ".")],
             hiddenimports=["pystray._win32", "win32timezone"], excludes=["tkinter", "numpy", "unittest", "pydoc"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="CopyHop", console=False, upx=False,
          icon=os.path.join(pc, "copyhop.ico"), version=os.path.join(root, "build", "version.txt"))
COLLECT(exe, a.binaries, a.datas, upx=False, name="CopyHop")
