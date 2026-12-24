package io.github.stym01.copyhop;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.database.ContentObserver;
import android.database.Cursor;
import android.graphics.PixelFormat;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.os.Environment;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.MediaStore;
import android.provider.Settings;
import android.util.Log;
import android.view.View;
import android.view.WindowManager;
import android.webkit.MimeTypeMap;
import android.widget.Toast;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.file.Files;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Keeps the link to the PC alive: receives copies, sends the outbox, watches for screenshots. */
public class LinkService extends Service {
    static final String TAG = "CopyHop";
    static volatile String host;       // where the PC is, or null while disconnected
    static volatile String lastText;   // last text that crossed the bridge, so it never bounces back
    static volatile boolean autoClip;  // is the automatic clipboard reader running
    static volatile boolean autoRefused; // asked enough times; don't nag on every visit
    private static int refusals;
    private volatile boolean asking;
    static volatile LinkService me;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Object wake = new Object(), mail = new Object();
    private final ExecutorService work = Executors.newSingleThreadExecutor();
    private volatile boolean alive = true;
    private volatile HttpsURLConnection stream;
    private boolean nudged;
    private NotificationManager notes;
    private ContentObserver photos;
    private ConnectivityManager.NetworkCallback net;
    private BroadcastReceiver screen;
    private Process logcat;
    private int noteId = 100;

    /** Start the service if needed; otherwise retry the connection and the outbox now. */
    static void kick(Context c) {
        if (!Conf.paired(c)) return;
        LinkService s = me;
        if (s != null) s.nudge();
        else try { c.startForegroundService(new Intent(c, LinkService.class)); }
        catch (RuntimeException e) { Log.w(TAG, "start", e); }
    }

    static void stop(Context c) { c.stopService(new Intent(c, LinkService.class)); }

    /** After pairing with another PC: drop the current connection and start again. */
    static void reconnect(Context c) {
        LinkService s = me;
        if (s != null) s.drop();
        kick(c);
    }

    private void nudge() {
        synchronized (wake) { nudged = true; wake.notifyAll(); }
        synchronized (mail) { mail.notifyAll(); }
    }

    private void drop() {
        HttpsURLConnection u = stream;
        if (u != null) new Thread(u::disconnect).start();
        nudge();
    }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public void onCreate() {
        me = this;
        notes = getSystemService(NotificationManager.class);
        NotificationChannel link = new NotificationChannel("link", "Connection", NotificationManager.IMPORTANCE_LOW);
        link.setShowBadge(false);
        notes.createNotificationChannel(link);
        notes.createNotificationChannel(new NotificationChannel("files", "Received files", NotificationManager.IMPORTANCE_DEFAULT));
        startForeground(1, note("Looking for " + Conf.pc(this) + "…"), ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);

        new Thread(this::receive, "receive").start();
        new Thread(this::send, "send").start();

        net = new ConnectivityManager.NetworkCallback() {
            private Network now;
            @Override public void onAvailable(Network n) {
                // Moving between Wi-Fi and mobile data: start over, so the best route is used.
                boolean moved = now != null && !now.equals(n);
                now = n;
                if (moved) drop(); else nudge();
            }
            @Override public void onLost(Network n) { now = null; drop(); }
        };
        getSystemService(ConnectivityManager.class).registerDefaultNetworkCallback(net);
        screen = new BroadcastReceiver() { @Override public void onReceive(Context c, Intent i) { nudge(); } };
        registerReceiver(screen, new IntentFilter(Intent.ACTION_SCREEN_ON));

        photos = new ContentObserver(ui) {
            @Override public void onChange(boolean self) { ui.removeCallbacks(scan); ui.postDelayed(scan, 700); }
        };
        getContentResolver().registerContentObserver(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, true, photos);
        ui.post(scan);
    }

    @Override public int onStartCommand(Intent i, int f, int id) {
        if (!Conf.paired(this)) { stopSelf(); return START_NOT_STICKY; }
        return START_STICKY;
    }

    @Override public void onDestroy() {
        alive = false;
        me = null;
        host = null;
        drop();
        if (logcat != null) logcat.destroy();
        getContentResolver().unregisterContentObserver(photos);
        getSystemService(ConnectivityManager.class).unregisterNetworkCallback(net);
        unregisterReceiver(screen);
        work.shutdown();
    }

    private Notification note(String text) {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent clip = PendingIntent.getActivity(this, 1,
                new Intent(this, ClipActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "link").setSmallIcon(R.drawable.ic_note).setContentTitle(text)
                .setContentIntent(open).setOngoing(true).setShowWhen(false)
                .addAction(new Notification.Action.Builder(null, "Send clipboard", clip).build()).build();
    }

    private void state(boolean ok, String text) {
        if (!alive) return;
        notes.notify(1, note(text));
        MainActivity.event("{\"type\":\"state\",\"ok\":" + ok + ",\"text\":" + JSONObject.quote(text) + "}");
    }

    private void toast(String s) { ui.post(() -> Toast.makeText(this, s, Toast.LENGTH_SHORT).show()); }

    // ---- receiving -------------------------------------------------------
    private void receive() {
        long pause = 2000;
        while (alive) {
            boolean had = false;
            String why = "Looking for " + Conf.pc(this) + "…";
            Set<String> tries = new LinkedHashSet<>();
            try {
                // Same network first: it is faster and uses no data. On mobile data only the quick
                // broadcast is worth trying (the PC may be on this phone's hotspot).
                if (onWifi()) {
                    String good = Conf.p(this).getString("host", null);
                    if (good != null) tries.add(good);
                    for (String h : Conf.p(this).getString("hosts", "").split(",")) if (!h.isEmpty()) tries.add(h);
                    for (String h : tries) if (alive && !had) had = listen(h);
                }
                if (alive && !had) {
                    String found = Net.discover(this);
                    if (found != null && !tries.contains(found)) had = listen(found);
                }
                String known = Far.url(this);
                if (alive && !had && known != null) had = listen(Far.open(this, known));
                if (alive && !had) {
                    String fresh = Far.lookup(this);
                    if (fresh != null && !fresh.equals(known)) {
                        Far.remember(this, fresh);
                        had = listen(Far.open(this, fresh));
                    }
                }
            } catch (Net.Refused e) {
                why = e.code == 401 ? "Pair again: this phone was disconnected on the PC" : why;
            } catch (IOException e) { Log.i(TAG, "far: " + e); }
            host = null;
            state(false, why);
            pause = had ? 1000 : Math.min(pause * 2, 60000);
            synchronized (wake) {
                if (!nudged && alive) try { wake.wait(pause); } catch (InterruptedException ignored) { }
                if (nudged) pause = 2000;
                nudged = false;
            }
        }
    }

    private boolean onWifi() {
        ConnectivityManager m = getSystemService(ConnectivityManager.class);
        android.net.NetworkCapabilities n = m.getNetworkCapabilities(m.getActiveNetwork());
        return n == null || !n.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR);
    }

    /** Returns true if we were connected for a while, false if this address is no good. */
    private boolean listen(String h) throws Net.Refused {
        boolean connected = false;
        try {
            HttpsURLConnection u = Net.open(this, h, "GET", "/api/events", 40000); // the PC pings every 15 s
            stream = u;
            BufferedReader r = new BufferedReader(new InputStreamReader(Net.check(u), "UTF-8"));
            for (String line; alive && (line = r.readLine()) != null; ) {
                if (!line.startsWith("data: ")) continue;
                JSONObject e = new JSONObject(line.substring(6));
                switch (e.getString("type")) {
                    case "hello":
                        connected = true;
                        host = h;
                        hello(e, h);
                        break;
                    case "item":
                        JSONObject it = e.getJSONObject("item");
                        item(it, true);
                        String t = it.optString("text");
                        if (t.length() > 4000) it.put("text", t.substring(0, 4000)).put("cut", true);
                        MainActivity.event(e.toString());
                        break;
                    case "dial":
                        String id = e.getString("id");
                        new Thread(() -> Dial.answer(this, h, id), "dial").start();
                        break;
                    case "tunnel": Far.remember(this, e.optString("url")); break;
                    case "changed": MainActivity.event("{\"type\":\"changed\"}"); break;
                    default: break;
                }
            }
        } catch (Net.Refused e) {
            throw e;
        } catch (IOException | JSONException | RuntimeException e) {
            Log.i(TAG, "link " + h + ": " + e);
        } finally {
            HttpsURLConnection u = stream;
            stream = null;
            if (u != null) u.disconnect();
        }
        return connected;
    }

    private void hello(JSONObject e, String h) throws JSONException, IOException {
        JSONArray ips = e.getJSONArray("ips");
        StringBuilder l = new StringBuilder();
        for (int i = 0; i < ips.length(); i++) l.append(i == 0 ? "" : ",").append(ips.getString(i));
        boolean far = Far.is(h);
        android.content.SharedPreferences.Editor p = Conf.p(this).edit().putString("name", e.getString("name"));
        if (!far) p.putString("host", h);
        if (l.length() > 0) p.putString("hosts", l.toString());
        p.apply();
        Far.remember(this, e.optString("tunnel"));
        Log.i(TAG, far ? "connected over the internet" : "connected on the local network");
        state(true, "Connected to " + e.getString("name") + (far ? " over the internet" : ""));
        synchronized (mail) { mail.notifyAll(); }
        long last = Conf.p(this).getLong("last", -1), now = e.getLong("seq");
        if (last < 0 || last > now) { // new pairing, or the PC's history was recreated
            Conf.p(this).edit().putLong("last", now).apply();
            return;
        }
        if (last == now) return;
        // Catch up on what we missed; only the newest one belongs on the clipboard.
        JSONArray missed = new JSONObject(new String(Net.get(this, "/api/items?limit=200&since=" + last), "UTF-8")).getJSONArray("items");
        for (int i = missed.length() - 1; i >= 0; i--) item(missed.getJSONObject(i), i == 0);
    }

    private void item(JSONObject it, boolean clip) throws JSONException {
        long seq = it.getLong("seq");
        if (seq <= Conf.p(this).getLong("last", -1)) return;
        Conf.p(this).edit().putLong("last", seq).apply();
        if (it.getString("source").equals(Conf.device(this))) return;
        boolean push = it.optBoolean("push");
        String kind = it.getString("kind");
        boolean toClip = clip && (push || Conf.on(this, "clip"));
        if (kind.equals("text")) {
            if (toClip && !it.optBoolean("cut")) setText(it.getString("text"));
            return;
        }
        boolean image = kind.equals("image"), small = it.getLong("size") < 25 << 20;
        boolean keep = push || (image && small && Conf.on(this, "images"));
        if (keep || (image && small && toClip)) {
            long id = it.getLong("id");
            String name = it.getString("name"), mime = it.getString("mime");
            work.execute(() -> {
                try {
                    if (image && toClip) copyImage(id, name, mime);
                    if (keep) save(id, name, mime, push);
                } catch (IOException e) { Log.w(TAG, "download", e); if (push) toast("Couldn't download " + name); }
            });
        }
    }

    void setText(String t) {
        lastText = t;
        ui.post(() -> {
            try { getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("From PC", t)); }
            catch (RuntimeException e) { Log.w(TAG, "clipboard", e); }
        });
    }

    void copyImage(long id, String name, String mime) throws IOException {
        String ext = MimeTypeMap.getSingleton().getExtensionFromMimeType(mime);
        File dir = BlobProvider.dir(this), f = new File(dir, id + "." + (ext == null ? "png" : ext));
        if (!f.exists()) {
            File[] old = dir.listFiles();
            if (old != null && old.length > 10) for (File o : old) o.delete();
            File t = new File(dir, id + ".tmp");
            try (FileOutputStream o = new FileOutputStream(t)) { Net.copy(blob(id), o); }
            if (!t.renameTo(f)) throw new IOException("Could not save");
        }
        ui.post(() -> {
            try { getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newUri(getContentResolver(), name, BlobProvider.uri(f))); }
            catch (RuntimeException e) { Log.w(TAG, "clipboard", e); }
        });
    }

    private InputStream blob(long id) throws IOException {
        return Net.check(Net.open(this, host, "GET", "/api/items/" + id + "/blob?dl=1", 30000));
    }

    /** Images go to Pictures/CopyHop (your gallery), anything else to Download/CopyHop. */
    void save(long id, String name, String mime, boolean tell) throws IOException {
        boolean image = mime.startsWith("image/");
        ContentResolver r = getContentResolver();
        ContentValues v = new ContentValues();
        v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        v.put(MediaStore.MediaColumns.MIME_TYPE, mime);
        v.put(MediaStore.MediaColumns.RELATIVE_PATH, (image ? Environment.DIRECTORY_PICTURES : Environment.DIRECTORY_DOWNLOADS) + "/CopyHop");
        v.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Uri u;
        try {
            u = r.insert(image ? MediaStore.Images.Media.EXTERNAL_CONTENT_URI : MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
        } catch (RuntimeException e) { throw new IOException(e); }
        if (u == null) throw new IOException("Storage isn't available");
        try (InputStream in = blob(id); OutputStream out = r.openOutputStream(u)) {
            Net.copy(in, out);
        } catch (IOException | RuntimeException e) {
            r.delete(u, null, null);
            throw e instanceof IOException ? (IOException) e : new IOException(e);
        }
        v.clear();
        v.put(MediaStore.MediaColumns.IS_PENDING, 0);
        r.update(u, v, null, null);
        if (tell) {
            Intent open = new Intent(Intent.ACTION_VIEW).setDataAndType(u, mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            int n = noteId++;
            notes.notify(n, new Notification.Builder(this, "files").setSmallIcon(R.drawable.ic_note).setContentTitle(name)
                    .setContentText(image ? "Saved to your gallery" : "Saved to Download/CopyHop").setAutoCancel(true)
                    .setContentIntent(PendingIntent.getActivity(this, n, open, PendingIntent.FLAG_IMMUTABLE)).build());
        }
    }

    /** From the app's list: runs in the background and reports back with a toast. */
    void userAction(boolean copy, long id, String name, String mime) {
        toast(copy ? "Copying…" : "Saving…");
        work.execute(() -> {
            try {
                if (copy) copyImage(id, name, mime); else save(id, name, mime, true);
                toast(copy ? "Copied" : "Saved");
            } catch (Net.Refused e) { toast(e.getMessage()); }
            catch (IOException e) { toast("Your PC isn't reachable right now"); }
        });
    }

    // ---- sending ---------------------------------------------------------
    private void send() {
        String told = null; // so a queued item says "will send later" only once
        while (alive) {
            File[] q = Outbox.pending(this);
            if (q.length > 0 && host != null) {
                File meta = q[0], data = new File(meta.getPath().replace(".json", ".bin"));
                try {
                    JSONObject m = new JSONObject(new String(Files.readAllBytes(meta.toPath()), "UTF-8"));
                    post(m, data);
                    if (!m.optBoolean("quiet") && q.length == 1) toast("Sent to " + Conf.pc(this));
                    meta.delete();
                    data.delete();
                    continue;
                } catch (Net.Refused e) {
                    if (e.code < 500 && e.code != 401) { // the PC will never accept this one
                        toast("Not sent: " + e.getMessage());
                        meta.delete();
                        data.delete();
                        continue;
                    }
                    if (e.code == 507) toast(e.getMessage());
                } catch (JSONException e) {
                    meta.delete();
                    data.delete();
                    continue;
                } catch (IOException e) { Log.i(TAG, "send: " + e); }
            } else if (q.length > 0 && !q[q.length - 1].getName().equals(told)) {
                told = q[q.length - 1].getName();
                toast("Your PC is offline. This will send when it's back.");
            }
            synchronized (mail) {
                try { mail.wait(q.length > 0 ? 10000 : 600000); } catch (InterruptedException ignored) { }
            }
        }
    }

    private void post(JSONObject m, File data) throws IOException, JSONException {
        if (m.has("text")) {
            Net.call(this, "POST", "/api/text", new JSONObject().put("text", m.getString("text")).toString());
            return;
        }
        HttpsURLConnection u = Net.open(this, host, "POST", "/api/upload?name=" + Net.enc(m.getString("name"))
                + "&batch=" + Net.enc(m.optString("batch")) + (m.optBoolean("shot") ? "&shot=1" : ""), 60000);
        u.setRequestProperty("Content-Type", "application/octet-stream");
        u.setDoOutput(true);
        u.setFixedLengthStreamingMode(data.length());
        try (FileInputStream in = new FileInputStream(data); OutputStream out = u.getOutputStream()) { Net.copy(in, out); }
        Net.all(Net.check(u));
    }

    // ---- screenshots -----------------------------------------------------
    private final Runnable scan = () -> { if (alive) work.execute(this::findShots); };

    private void findShots() {
        long last = Conf.p(this).getLong("shot", -1);
        boolean first = last < 0 || !Conf.on(this, "shots");
        try (Cursor c = getContentResolver().query(MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
                new String[]{MediaStore.Images.Media._ID, MediaStore.Images.Media.RELATIVE_PATH},
                MediaStore.Images.Media._ID + ">?", new String[]{String.valueOf(last)}, MediaStore.Images.Media._ID)) {
            if (c == null) return;
            long max = last;
            while (c.moveToNext()) {
                max = Math.max(max, c.getLong(0));
                String p = c.getString(1);
                if (first || p == null || !p.toLowerCase().contains("screenshot")) continue;
                try { Outbox.uri(this, Uri.withAppendedPath(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, "" + c.getLong(0)), "", true); }
                catch (IOException e) { Log.w(TAG, "screenshot", e); }
            }
            // Without photo access we only see our own images, so don't treat that as a starting point.
            if (last >= 0 || photosAllowed(this)) Conf.p(this).edit().putLong("shot", Math.max(max, 0)).apply();
        } catch (RuntimeException e) { Log.w(TAG, "screenshots", e); }
    }

    static boolean photosAllowed(Context c) {
        return c.checkSelfPermission(android.os.Build.VERSION.SDK_INT >= 33 ? Manifest.permission.READ_MEDIA_IMAGES
                : Manifest.permission.READ_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED;
    }

    void rescan() { ui.post(scan); }

    // ---- automatic clipboard (optional, granted over USB) ------------------
    static boolean autoAllowed(Context c) {
        return c.checkSelfPermission(Manifest.permission.READ_LOGS) == PackageManager.PERMISSION_GRANTED && Settings.canDrawOverlays(c);
    }

    /**
     * Android doesn't tell background apps about copies, but it logs that it refused to. We watch for that line,
     * then take focus for an instant to read. Call while our app is on screen: Android 13+ asks for log access then.
     */
    synchronized void startAuto() {
        if (autoClip || asking || autoRefused || !autoAllowed(this) || !Conf.on(this, "auto")) return;
        asking = true;
        new Thread(() -> {
            // Android 13+ asks the user here. It can also refuse by itself, without showing anything.
            long t = System.currentTimeMillis();
            boolean ok = logsReadable();
            // An instant no is Android's own, and a slow one may be too, so ask again next time the app opens.
            if (ok) refusals = 0; else if (System.currentTimeMillis() - t > 1500) refusals++;
            autoRefused = refusals >= 3;
            Log.i(TAG, "log access: " + ok);
            autoClip = ok && alive;
            asking = false;
            MainActivity.event("{\"type\":\"setup\"}");
            if (!autoClip) return;
            ui.post(() -> getSystemService(ClipboardManager.class).addPrimaryClipChangedListener(changed));
            try {
                Process p = logcat = Runtime.getRuntime().exec(new String[]{"logcat", "-T", "1", "-v", "raw", "ClipboardService:E", "*:S"});
                BufferedReader r = new BufferedReader(new InputStreamReader(p.getInputStream()));
                for (String l; alive && (l = r.readLine()) != null; )
                    if (l.contains(getPackageName()) && l.contains("Denying clipboard access")) {
                        ui.removeCallbacks(peek);
                        ui.postDelayed(peek, 250);
                    }
            } catch (IOException e) { Log.w(TAG, "auto", e); }
            autoClip = false;
            ui.post(() -> getSystemService(ClipboardManager.class).removePrimaryClipChangedListener(changed));
        }, "auto-clip").start();
    }

    synchronized void stopAuto() { autoRefused = false; refusals = 0; if (logcat != null) logcat.destroy(); }

    /** Without permission, logcat still runs but shows only our own lines. */
    private boolean logsReadable() {
        String me = String.valueOf(android.os.Process.myPid());
        Process p = null;
        try {
            p = Runtime.getRuntime().exec(new String[]{"logcat", "-d", "-t", "400", "-v", "process"});
            BufferedReader r = new BufferedReader(new InputStreamReader(p.getInputStream()));
            for (String l; (l = r.readLine()) != null; ) { // such as "I( 1692) text"
                int a = l.indexOf('('), b = l.indexOf(')');
                if (a == 1 && b > a && !l.substring(a + 1, b).trim().equals(me)) return true;
            }
        } catch (IOException e) { Log.w(TAG, "log access", e); }
        finally { if (p != null) p.destroy(); }
        return false;
    }

    private final ClipboardManager.OnPrimaryClipChangedListener changed = () -> { };
    private boolean peeking;
    private long lastPeek;
    private final Runnable peek = this::peek;

    private void peek() {
        if (peeking || !alive || System.currentTimeMillis() - lastPeek < 800) return;
        peeking = true;
        WindowManager wm = getSystemService(WindowManager.class);
        boolean[] gone = {false};
        View v = new View(this) {
            @Override public void onWindowFocusChanged(boolean f) {
                if (!f || gone[0]) return;
                // Reading a shared image may be slow, but the focus is needed only for getPrimaryClip.
                try { Outbox.clipboard(LinkService.this, true); } catch (Exception e) { Log.w(TAG, "auto read", e); }
                close(wm, this, gone);
            }
        };
        WindowManager.LayoutParams p = new WindowManager.LayoutParams(1, 1, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL | WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM
                        | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS, PixelFormat.TRANSLUCENT);
        try { wm.addView(v, p); } catch (RuntimeException e) { peeking = false; return; }
        ui.postDelayed(() -> close(wm, v, gone), 1200);
    }

    private void close(WindowManager wm, View v, boolean[] gone) {
        if (gone[0]) return;
        gone[0] = true;
        peeking = false;
        lastPeek = System.currentTimeMillis();
        try { wm.removeView(v); } catch (RuntimeException ignored) { }
    }
}
