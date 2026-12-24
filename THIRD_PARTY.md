# Third-party software

Included in the Windows installer: [Python](https://www.python.org/) (PSF), [aiohttp](https://github.com/aio-libs/aiohttp) (Apache-2.0), [cryptography](https://github.com/pyca/cryptography) (Apache-2.0 or BSD), [Pillow](https://github.com/python-pillow/Pillow) (MIT-CMU), [pystray](https://github.com/moses-palmer/pystray) (LGPL-3.0), [pywin32](https://github.com/mhammond/pywin32) (PSF), [python-qrcode](https://github.com/lincolnloop/python-qrcode) (BSD). Packaged with [PyInstaller](https://pyinstaller.org/).

Downloaded from their official releases only when you turn on a feature that needs them, and checked against a fixed SHA-256: [cloudflared](https://github.com/cloudflare/cloudflared) (Apache-2.0) and [scrcpy](https://github.com/Genymobile/scrcpy) (Apache-2.0), whose release includes adb.

pystray is used unmodified. To use a different version, run CopyHop from source.
