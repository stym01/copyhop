# Security

**Report a vulnerability privately** through [GitHub security advisories](https://github.com/stym01/copyhop/security/advisories/new), not a public issue.

## How it protects you

- **Pairing:** the QR code holds a random 256-bit key and the fingerprint of the PC's own certificate. The key sits in the part of the link after `#`, which browsers never send over the network. The pairing page is served for 10 minutes at a time.
- **Transport:** every request is TLS and must carry the key. The phone trusts only that one certificate, so another machine can't pose as your PC.
- **Local page:** the PC window is served on `127.0.0.1` with its own key, a strict cookie, and a host check against DNS rebinding.
- **Away from home (off by default):** Cloudflare relays the same TLS connection inside a WebSocket and can't read it. It can see connection times, sizes and IP addresses. The tunnel exposes one unguessable path and a health check, nothing else. The tunnel address is posted to a random-looking ntfy.sh topic, encrypted with AES-256-GCM.
- **Downloads:** optional tools are pinned to one version and SHA-256.
- **Firewall:** the installer lets devices on your local network reach CopyHop, on both private and public network types, because Windows 11 marks many home networks as public. Every request still needs the pairing key.

## Limits to know about

- History, keys and settings are stored unencrypted in `%LOCALAPPDATA%\CopyHop`. Other programs in your Windows account can read them.
- Anyone who photographs the QR code can pair. **Disconnect all phones** in the tray menu makes a new key.
- The USB extras grant the phone app log access, overlay, and secure settings permissions, and turn on network debugging (port 5555). Only computers approved on the phone can use it. To undo it, turn off USB debugging in Developer options.
- The installer is not code-signed.
