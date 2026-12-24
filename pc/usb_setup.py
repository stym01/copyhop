"""Optional one-time setup over USB. It unlocks two things Android only allows this way:
copies on the phone that send themselves, and controlling the phone from the PC."""
import subprocess
import urllib.parse

import store as st
import tools

PKG = "io.github.stym01.copyhop"


class Problem(Exception):
    pass


def _adb(*a):
    r = subprocess.run([tools.adb(), *a], capture_output=True, text=True, encoding="utf8", errors="replace",
                       timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = (r.stdout + r.stderr).strip()
    if r.returncode or "Failure" in out or "Exception" in out:
        raise Problem(out)
    return out


def run(cfg, apk):
    """Returns a list of things that could not be turned on; raises Problem with advice for the user."""
    tools.fetch("scrcpy")
    phones = [l.split() for l in _adb("devices").splitlines() if "\t" in l and ":" not in l.split("\t")[0]]
    if not phones:
        raise Problem("No phone found. Check the cable, and that USB debugging is on in Developer options.")
    if any(p[1] == "unauthorized" for p in phones):
        raise Problem("Unlock the phone, tap Allow on the USB debugging question, then press Continue again.")
    if len(phones) > 1:
        raise Problem("More than one phone is plugged in. Leave only yours connected.")
    s = phones[0][0]

    def adb(*a):
        return _adb("-s", s, *a)

    sdk = int(adb("shell", "getprop", "ro.build.version.sdk"))
    if sdk < 29:
        raise Problem("CopyHop needs Android 10 or newer.")
    if apk.exists():
        try:
            adb("install", "-r", str(apk))
        except Problem as e:
            if "DOWNGRADE" not in str(e):  # a newer version is already there, which is fine
                raise Problem("The phone refused the install. On Xiaomi phones, also turn on Install via USB. "
                              f"({str(e).splitlines()[-1][:120]})")
    missing = []

    def grant(label, *cmd):
        try:
            adb("shell", *cmd)
        except Problem:
            missing.append(label)

    if sdk >= 33:
        grant("notifications", "pm", "grant", PKG, "android.permission.POST_NOTIFICATIONS")
        grant("screenshots", "pm", "grant", PKG, "android.permission.READ_MEDIA_IMAGES")
    else:
        grant("screenshots", "pm", "grant", PKG, "android.permission.READ_EXTERNAL_STORAGE")
    grant("running in the background", "dumpsys", "deviceidle", "whitelist", "+" + PKG)
    grant("automatic copying", "pm", "grant", PKG, "android.permission.READ_LOGS")
    grant("automatic copying", "appops", "set", PKG, "SYSTEM_ALERT_WINDOW", "allow")
    grant("phone control", "pm", "grant", PKG, "android.permission.WRITE_SECURE_SETTINGS")
    adb("shell", "am", "force-stop", PKG)  # log access only reaches a fresh process
    q = urllib.parse.urlencode({"h": ",".join(st.lan_ips()), "p": cfg.port, "k": cfg.key, "f": cfg.fingerprint,
                                "id": cfg.id, "n": cfg.name}, quote_via=urllib.parse.quote)
    adb("shell", f"am start -a android.intent.action.VIEW -n {PKG}/.MainActivity -d 'copyhop://pair?{q}'")
    adb("tcpip", "5555")
    return sorted(set(missing))
