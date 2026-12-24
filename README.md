<div align="center">

<img src="docs/icon.png" width="88" alt="CopyHop icon">

# CopyHop

**Copy on your PC, paste on your Android phone. And the other way round.**

Shared clipboard, screenshots and files between Windows and Android, at home or away. Free, open source, no account.

[![Download for Windows](https://img.shields.io/badge/Download-Windows%20installer-0f766e?style=for-the-badge&logo=windows)](https://github.com/stym01/copyhop/releases/latest/download/CopyHop-Setup.exe)

[![Release](https://img.shields.io/github/v/release/stym01/copyhop?color=0f766e)](https://github.com/stym01/copyhop/releases) [![Tests](https://github.com/stym01/copyhop/actions/workflows/ci.yml/badge.svg)](https://github.com/stym01/copyhop/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-0f766e)](LICENSE)

**[Website](https://copyhop.vercel.app)** · **[USB guide](https://copyhop.vercel.app/usb-setup.html)** · **[Report a problem](https://github.com/stym01/copyhop/issues)**

<img src="docs/preview.png" width="820" alt="CopyHop on Windows and on an Android phone showing the same clipboard history">

</div>

## Set up in 2 steps

<img src="docs/setup.png" alt="Setup: open CopyHop on the PC, scan the code with the phone, tap Connect, done">

1. **Install it on your PC.** Download [CopyHop-Setup.exe](https://github.com/stym01/copyhop/releases/latest/download/CopyHop-Setup.exe) and open it.
2. **Scan the code it shows** with your phone's camera. The page that opens installs the phone app and connects it.

That's it. Copy something on your PC and paste it on your phone.

> **Windows says "Windows protected your PC"?** Choose **More info → Run anyway**. It appears because this is a new app without a paid certificate. The code is all here, and you can [build it yourself](CONTRIBUTING.md).

Needs Windows 10 (version 1809) or 11, and Android 10 or newer.

**This is a new, first release.** It is tested automatically on Windows and on emulated Android 10, 13 and 15 phones, but every phone brand behaves a little differently. If something is off on yours, [please tell me](https://github.com/stym01/copyhop/issues/new/choose).

## What it does

| | |
|---|---|
| **Copy on the PC, paste on the phone** | Text and images are ready to paste on the phone, automatically |
| **Copy on the phone, paste on the PC** | One tap on **Send clipboard**, or fully automatic with the [USB extras](#optional-usb-extras) |
| **Screenshots both ways** | Take one on either device and it appears on the other |
| **Send any file, any size** | PC: right-click → **Send to** → **Phone (CopyHop)**. Phone: **Share** → **Send to PC** |
| **Clipboard history that stays** | Every copy from both devices, searchable, until you clear it. Pin the ones you reuse |
| **Works away from home** | One switch. No account, VPN or router settings |
| **Clipboard keyboard** | Pick from your history inside any phone app, a bigger alternative to Gboard's clipboard |
| **Use your phone from your PC** | See its screen, tap and type, over the internet too (needs the USB extras) |
| **Nothing gets lost** | If the PC is off, the phone keeps what you sent and delivers it later |

Open it any time with **Ctrl+Alt+V** or from the tray icon.

## How to use it

<img src="docs/use-pc.png" alt="The PC window with arrows to: send files, search, copy again, settings, keep an entry, send it to the phone">

<img src="docs/use-phone.png" alt="On the phone: copy as usual, share anything with CopyHop, use the app, or type from your history">

<details><summary><b>See the two optional extras: away from home, and phone control</b></summary>
<img src="docs/extras.png" alt="Where to turn on working away from home and using the phone from the PC">
</details>


<details><summary><b>Send a file or photo from phone to PC</b></summary>

Open the photo or file, tap **Share**, then **CopyHop – Send to PC**. If you don't see it, scroll the list. To keep it at the top, hold its icon and choose **Pin**. It lands in `Downloads\CopyHop` and on the PC clipboard, so you can paste it straight away. Several at once works too.
</details>
<details><summary><b>Send a file from PC to phone</b></summary>

Right-click it → **Send to** → **Phone (CopyHop)** (on Windows 11, first choose **Show more options**). Or drag it into the CopyHop window. Images go to your phone's gallery, other files to `Download/CopyHop`.
</details>
<details><summary><b>Make it work away from home</b></summary>

On the PC, open CopyHop → gear → turn on **Also work away from home**. The first time, it downloads a 54 MB helper. Your phone then finds your PC on mobile data or any other Wi-Fi. The PC must be on and awake.
</details>
<details><summary><b>Use the clipboard keyboard</b></summary>

In the phone app, open the gear and allow **Clipboard keyboard**. While typing anywhere, tap the keyboard switch icon and choose **CopyHop clipboard**. Tap an entry to type it, and your normal keyboard comes back.
</details>

## Optional: USB extras

**You don't need this to get started.** It adds two things: phone copies that send themselves, and using your phone from your PC.

| What you do | USB setup needed? |
|---|---|
| Copy on the PC, paste on the phone | No |
| Phone: **Share** → **Send to PC**, for photos, files and text | No |
| Phone screenshots appearing on the PC | No |
| Copy on the phone, then one tap on **Send clipboard** | No |
| Copy on the phone and it's already on the PC, **with no tap** | **Yes, once** |
| See and use the phone from the PC | **Yes, once** |

<img src="docs/usb.png" alt="USB setup in pictures: click Set up on the PC, press Continue, then allow access on the phone">

1. **Unlock Developer options.** On the phone: Settings → About phone → tap **Build number** 7 times.
2. **Turn on USB debugging.** Search for it in Settings. Leave it on.
3. **Plug the phone into the PC.** In CopyHop on the PC: gear → **Use the phone from this PC** → **Set up** → **Continue**.
4. **Answer on the phone.** Tap **Allow**, **Connect**, then **Allow one-time access**. Unplug the cable.

After restarting the phone, open CopyHop once and allow log access again. To use phone control after a restart, press **Open** once while the phone is on Wi-Fi.

**Xiaomi, Redmi, POCO:** also turn on **Install via USB** and **USB debugging (Security settings)**, then restart the phone. **realme, OPPO, OnePlus:** if a permission is refused, turn on **Disable permission monitoring**. More help is in the [full USB guide](https://copyhop.vercel.app/usb-setup.html).

## How it compares

All of these are good projects or products; pick what fits you.

| | CopyHop | Microsoft Phone Link | KDE Connect |
|---|---|---|---|
| Copy and paste both ways | Any phone with Android 10+ | [Selected phone models](https://support.microsoft.com/en-us/help/4551890/supported-devices-for-your-phone-experiences) | Yes |
| Phone → PC copy without a tap | With the USB extras | On supported phones | [Needs a tap on Android 10+](https://userbase.kde.org/KDEConnect) |
| Searchable history on both devices | Yes | No | No |
| Away from home, without a VPN | Yes | Varies by feature | No |
| Calls, texts, notifications | No | Yes | Yes (no calls) |
| Works with | Windows, Android | Windows, Android, iPhone | Windows, Mac, Linux, Android, iPhone |

## Is it private?

- **Your data stays on your devices.** There is no CopyHop server, account, ads or tracking.
- **Everything between the PC and phone is encrypted** (TLS). The phone accepts only the PC whose code you scanned.
- **Away from home**, traffic passes through a free [Cloudflare tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/), encrypted end to end inside it. The PC's current address is shared, also encrypted, through [ntfy.sh](https://ntfy.sh). Both are off until you turn them on.
- **Password managers are skipped** when they mark a copy as private, which most do.
- **Your history is stored unencrypted on your PC**, in `%LOCALAPPDATA%\CopyHop`. Anyone who can use your Windows account can read it. You can pause recording from the tray icon.
- **The USB extras are powerful.** They keep a debugging port open on the phone that only computers you approved can use. Never accept a debugging prompt you didn't expect.

More detail in [SECURITY.md](SECURITY.md).

## If something doesn't work

| Problem | Try this |
|---|---|
| The phone can't open the scanned page | Put both devices on the same Wi-Fi. Guest, college and office networks often block devices from seeing each other |
| It disconnects when the screen is off | In the phone app: gear → allow **Run in the background**. On Xiaomi, realme, OPPO and OnePlus also allow **auto launch** |
| Phone copies don't send themselves | Do the [USB extras](#optional-usb-extras), then open the app once after each phone restart |
| Screenshots don't arrive | Give the phone app access to **all** photos, not selected ones |
| Something arrives twice | Turn off clipboard sharing in Phone Link: Settings → Features → Cross-device copy and paste |

Still stuck? [Open an issue](https://github.com/stym01/copyhop/issues/new/choose).

## Help make it better

Found a bug, or have an idea? [Tell me](https://github.com/stym01/copyhop/issues). Code is welcome too: see [CONTRIBUTING.md](CONTRIBUTING.md). If CopyHop saves you time, a ⭐ helps other people find it.

[MIT License](LICENSE) · Built on [scrcpy](https://github.com/Genymobile/scrcpy), [cloudflared](https://github.com/cloudflare/cloudflared) and [others](THIRD_PARTY.md) · Not affiliated with Microsoft, Google, KDE or Cloudflare
