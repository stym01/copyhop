package io.github.stym01.copyhop;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.StatusBarManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.drawable.Icon;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** The history screen. It shows the same page as the PC, bundled in the app, with data fetched natively. */
public class MainActivity extends Activity {
    private static final String ORIGIN = "https://copyhop.invalid/"; // never resolved; every request is answered here
    private static volatile MainActivity shown;
    private final ExecutorService io = Executors.newFixedThreadPool(3);
    private WebView web;
    private boolean guiding;

    static void event(String json) {
        MainActivity a = shown;
        if (a != null) a.runOnUiThread(() -> a.js("window.onNative&&onNative(" + json + ")"));
    }

    private void js(String s) { if (web != null) web.evaluateJavascript(s, null); }
    private void say(String s) { Toast.makeText(this, s, Toast.LENGTH_SHORT).show(); }

    @SuppressLint("SetJavaScriptEnabled")
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.bg));
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.addJavascriptInterface(new Bridge(), "Native");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return true; }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) { return answer(r.getUrl()); }
        });
        setContentView(web);
        web.loadUrl(ORIGIN);
        if (b == null) incoming(getIntent());
        LinkService.kick(this);
    }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); incoming(i); }

    private void incoming(Intent i) {
        Uri u = i.getData();
        if (u == null) return;
        if (!Conf.valid(u)) { say("That pairing link isn't valid. Scan the code again."); return; }
        String n = u.getQueryParameter("n");
        // Any web page can open this link, so always ask.
        new AlertDialog.Builder(this).setTitle("Connect to " + (n == null ? "this PC" : n) + "?")
                .setMessage("It will receive what you send from this phone. Only connect if you just scanned the code on your own PC.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Connect", (d, w) -> {
                    Conf.pair(this, u);
                    LinkService.reconnect(this);
                    event("{\"type\":\"setup\"}");
                    guiding = true;
                    nextStep();
                }).show();
    }

    @Override protected void onResume() {
        super.onResume();
        shown = this;
        LinkService.kick(this);
        event("{\"type\":\"setup\"}");
        event("{\"type\":\"item\"}");
        web.postDelayed(this::startAuto, 600);
    }

    /** Asks for log access if it is needed. Not during the setup steps: Android refuses while another prompt is up. */
    private void startAuto() {
        LinkService s = LinkService.me;
        if (s != null && shown == this && !guiding) s.startAuto();
    }

    @Override protected void onPause() { super.onPause(); if (shown == this) shown = null; }
    @Override protected void onDestroy() { io.shutdown(); web.destroy(); web = null; super.onDestroy(); }

    // ---- content for the page ---------------------------------------------
    private static WebResourceResponse reply(int code, String mime, java.io.InputStream in) {
        return new WebResourceResponse(mime, "utf-8", code, code == 200 ? "OK" : "Not Found",
                Collections.singletonMap("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                        + "style-src 'unsafe-inline'; img-src 'self' data:; form-action 'none'; base-uri 'none'"), in);
    }

    private WebResourceResponse answer(Uri u) {
        String path = String.valueOf(u.getPath());
        try {
            if (path.equals("/")) return reply(200, "text/html", getAssets().open("ui.html"));
            if (path.matches("/api/items/\\d+/thumb")) {
                File d = new File(getCacheDir(), "thumbs"), f = new File(d, path.replaceAll("\\D", ""));
                d.mkdirs();
                if (!f.exists()) {
                    byte[] b = Net.get(this, path);
                    File t = File.createTempFile("thumb", null, d);
                    try (FileOutputStream o = new FileOutputStream(t)) { o.write(b); }
                    t.renameTo(f);
                    return reply(200, "image/jpeg", new ByteArrayInputStream(b));
                }
                return reply(200, "image/jpeg", new FileInputStream(f));
            }
        } catch (IOException ignored) { }
        return reply(404, "text/plain", new ByteArrayInputStream(new byte[0]));
    }

    // ---- setup ---------------------------------------------------------------
    private boolean notesOk() {
        return Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED;
    }
    private boolean keysOk() {
        for (android.view.inputmethod.InputMethodInfo i : getSystemService(android.view.inputmethod.InputMethodManager.class).getEnabledInputMethodList())
            if (i.getPackageName().equals(getPackageName())) return true;
        return false;
    }
    private boolean batteryOk() { return getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(getPackageName()); }
    private static boolean xiaomi() { return (Build.MANUFACTURER + Build.BRAND).toLowerCase().matches(".*(xiaomi|redmi|poco).*"); }
    private static boolean oppo() { return (Build.MANUFACTURER + Build.BRAND).toLowerCase().matches(".*(realme|oppo|oneplus).*"); }
    private boolean seen(String k) { return Conf.p(this).getBoolean("seen_" + k, false); }

    private JSONArray setup() throws JSONException {
        JSONArray a = new JSONArray();
        a.put(step("notes", "Notifications", "Shows the Send clipboard button and received files", notesOk()));
        a.put(step("photos", "Photos: Allow all", "Sends new screenshots to your PC", LinkService.photosAllowed(this)));
        a.put(step("battery", "Run in the background", "Stops Android from closing the connection", batteryOk()));
        if (xiaomi()) a.put(step("autostart", "Autostart", "Xiaomi phones stop background apps without this", seen("autostart")));
        a.put(step("keys", "Clipboard keyboard", "Your full history in any app. Turn on CopyHop in the list.", keysOk()).put("extra", true));
        if (oppo()) a.put(step("autolaunch", "Auto launch", "Battery usage, then allow auto launch and background activity", seen("autolaunch")));
        if (Build.VERSION.SDK_INT >= 33) a.put(step("tile", "Quick Settings button", "Swipe down and tap to send your clipboard", seen("tile")));
        return a;
    }
    private static JSONObject step(String id, String title, String why, boolean ok) throws JSONException {
        return new JSONObject().put("id", id).put("title", title).put("why", why).put("ok", ok);
    }
    private JSONObject option(String id, String title, String why) throws JSONException {
        return new JSONObject().put("id", id).put("title", title).put("why", why).put("on", Conf.on(this, id));
    }

    /** Right after pairing, walk through the missing permissions one at a time. */
    private void nextStep() {
        if (!guiding) return;
        try {
            JSONArray a = setup();
            for (int i = 0; i < a.length(); i++) {
                JSONObject s = a.getJSONObject(i);
                if (!s.getBoolean("ok") && !s.optBoolean("extra") && !asked.contains(s.getString("id"))) { asked.add(s.getString("id")); fix(s.getString("id")); return; }
            }
        } catch (JSONException ignored) { }
        guiding = false;
        event("{\"type\":\"setup\"}");
        web.postDelayed(this::startAuto, 800);
    }
    private final List<String> asked = new ArrayList<>();

    @SuppressLint("BatteryLife")
    private void fix(String id) {
        try {
            switch (id) {
                case "notes": ask(Manifest.permission.POST_NOTIFICATIONS); break;
                case "photos": ask(Build.VERSION.SDK_INT >= 33 ? Manifest.permission.READ_MEDIA_IMAGES : Manifest.permission.READ_EXTERNAL_STORAGE); break;
                case "battery":
                    startActivityForResult(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())), 2);
                    break;
                case "autostart":
                    Conf.p(this).edit().putBoolean("seen_autostart", true).apply();
                    say("Turn on CopyHop in this list");
                    startActivityForResult(new Intent().setComponent(new ComponentName("com.miui.securitycenter",
                            "com.miui.permcenter.autostart.AutoStartManagementActivity")), 2);
                    break;
                case "keys": startActivityForResult(new Intent(Settings.ACTION_INPUT_METHOD_SETTINGS), 2); break;
                case "autolaunch":
                    Conf.p(this).edit().putBoolean("seen_autolaunch", true).apply();
                    say("Open Battery usage and turn on Allow auto launch");
                    appSettings();
                    break;
                case "tile":
                    if (Build.VERSION.SDK_INT >= 33) getSystemService(StatusBarManager.class).requestAddTileService(
                            new ComponentName(this, ClipTile.class), "Send clipboard", Icon.createWithResource(this, R.drawable.ic_note),
                            getMainExecutor(), r -> {
                                Conf.p(this).edit().putBoolean("seen_tile", true).apply();
                                event("{\"type\":\"setup\"}");
                                nextStep();
                            });
                    break;
                default: break;
            }
        } catch (RuntimeException e) { appSettings(); }
    }

    private void ask(String perm) {
        // Android stops showing the prompt after two refusals; only the settings page works then.
        if (Conf.p(this).getInt("asked_" + perm, 0) >= 2 && !shouldShowRequestPermissionRationale(perm)) { appSettings(); return; }
        Conf.p(this).edit().putInt("asked_" + perm, Conf.p(this).getInt("asked_" + perm, 0) + 1).apply();
        requestPermissions(new String[]{perm}, 1);
    }
    private void appSettings() {
        startActivityForResult(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())), 2);
    }

    @Override public void onRequestPermissionsResult(int c, String[] p, int[] g) {
        LinkService s = LinkService.me;
        if (s != null) s.rescan();
        event("{\"type\":\"setup\"}");
        nextStep();
    }

    @Override protected void onActivityResult(int req, int res, Intent d) {
        if (req == 2) { nextStep(); return; }
        if (req != 3 || res != RESULT_OK || d == null) return;
        List<Uri> l = new ArrayList<>();
        if (d.getClipData() != null) for (int i = 0; i < d.getClipData().getItemCount(); i++) l.add(d.getClipData().getItemAt(i).getUri());
        else if (d.getData() != null) l.add(d.getData());
        if (l.isEmpty()) return;
        say(l.size() == 1 ? "Sending…" : "Sending " + l.size() + " files…");
        String batch = l.size() > 1 ? UUID.randomUUID().toString() : "";
        io.execute(() -> {
            try { for (Uri u : l) Outbox.uri(this, u, batch, false); }
            catch (IOException e) { runOnUiThread(() -> say(e.getMessage())); }
        });
    }

    // ---- called from the page ------------------------------------------------
    private class Bridge {
        @JavascriptInterface public void call(int id, String method, String path, String body) {
            io.execute(() -> {
                File cache = new File(getFilesDir(), "items.json");
                boolean first = method.equals("GET") && path.matches("/api/items\\?limit=\\d+");
                String out;
                boolean ok = true;
                try {
                    byte[] b = Net.call(MainActivity.this, method, path, body);
                    out = new String(b, "UTF-8");
                    if (first) try (FileOutputStream o = new FileOutputStream(cache)) { o.write(b); }
                } catch (IOException e) {
                    ok = false;
                    out = e instanceof Net.Refused ? e.getMessage() : "Your PC isn't reachable right now";
                    if (first) try {
                        out = cache.exists() ? new String(Files.readAllBytes(cache.toPath()), "UTF-8") : "{\"items\":[]}";
                        ok = true;
                    } catch (IOException ignored) { }
                }
                String s = "__cb(" + id + "," + ok + "," + JSONObject.quote(out) + ")";
                runOnUiThread(() -> js(s));
            });
        }

        @JavascriptInterface public String settings() {
            Context c = MainActivity.this;
            try {
                JSONArray o = new JSONArray();
                o.put(option("clip", "Copy from PC automatically", "What you copy on the PC is ready to paste here"));
                o.put(option("images", "Save PC screenshots", "Images copied on the PC go to your gallery"));
                o.put(option("shots", "Send my screenshots", "New screenshots go to your PC"));
                if (LinkService.autoAllowed(c)) o.put(option("auto", "Send copies automatically",
                        LinkService.autoClip ? "Running" : LinkService.autoRefused ? "Not allowed. Turn this off and on to ask again." : "Waiting. Open the app again and allow log access."));
                if (Dial.available(c)) o.put(option("control", "Let my PC control this phone", "Shows this screen on your paired PC. Works from anywhere."));
                return new JSONObject().put("pc", Conf.paired(c) ? Conf.pc(c) : "").put("connected", LinkService.host != null).put("far", Far.is(LinkService.host))
                        .put("setup", setup()).put("options", o).toString();
            } catch (JSONException e) { return "{}"; }
        }

        @JavascriptInterface public void set(String id, boolean on) {
            Conf.p(MainActivity.this).edit().putBoolean("opt_" + id, on).apply();
            LinkService s = LinkService.me;
            if (id.equals("auto") && s != null) { if (on) s.startAuto(); else s.stopAuto(); }
        }
        @JavascriptInterface public void fix(String id) { runOnUiThread(() -> MainActivity.this.fix(id)); }
        @JavascriptInterface public void unpair() {
            Conf.unpair(MainActivity.this);
            LinkService.stop(MainActivity.this);
            runOnUiThread(() -> web.loadUrl(ORIGIN));
        }
        @JavascriptInterface public void sendClipboard() {
            runOnUiThread(() -> {
                try { String m = Outbox.clipboard(MainActivity.this, false); if (m != null) say(m); }
                catch (IOException e) { say(e.getMessage()); }
            });
        }
        @JavascriptInterface public void pickFiles() {
            runOnUiThread(() -> startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), 3));
        }
        @JavascriptInterface public void copyText(String t) {
            LinkService.lastText = t;
            runOnUiThread(() -> getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("CopyHop", t)));
        }
        @JavascriptInterface public void copyImage(int id, String name, String mime) { act(true, id, name, mime); }
        @JavascriptInterface public void save(int id, String name, String mime) { act(false, id, name, mime); }
        private void act(boolean copy, int id, String name, String mime) {
            LinkService s = LinkService.me;
            if (s != null) s.userAction(copy, id, name, mime);
            else runOnUiThread(() -> say("Your PC isn't reachable right now"));
        }
    }
}
