package io.github.stym01.copyhop;

import android.content.Context;
import android.util.Base64;
import java.io.ByteArrayOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Reaches the PC over the internet. A small local port carries each connection through a WebSocket to the PC,
 * so the rest of the app talks to 127.0.0.1 with the same pinned encryption it uses on Wi-Fi.
 */
final class Far {
    private static final ExecutorService pool = Executors.newCachedThreadPool();
    private static final SecureRandom random = new SecureRandom();
    private static ServerSocket door;
    private static volatile String target, path;

    static String url(Context c) { return Conf.p(c).getString("tunnel", null); }
    static void remember(Context c, String url) { if (good(url)) Conf.p(c).edit().putString("tunnel", url).apply(); }
    private static boolean good(String u) { return u != null && u.matches("https://[a-z0-9-]+\\.trycloudflare\\.com"); }

    /** Returns the local "host:port" that leads to the PC through this tunnel address. */
    static synchronized String open(Context c, String url) throws IOException {
        if (!good(url)) throw new IOException("No internet address yet");
        target = url.substring(8);
        path = "/t/" + hex(derive(c, "path")).substring(0, 32);
        if (door == null || door.isClosed()) {
            ServerSocket s = door = new ServerSocket(0, 20, InetAddress.getByName("127.0.0.1"));
            Thread t = new Thread(() -> {
                while (!s.isClosed()) try {
                    Socket in = s.accept();
                    pool.execute(() -> carry(in));
                } catch (IOException e) { return; }
            }, "far");
            t.setDaemon(true);
            t.start();
        }
        return "127.0.0.1:" + door.getLocalPort();
    }

    static boolean is(String host) { return host != null && host.startsWith("127.0.0.1:"); }

    /** The PC posts its current address, encrypted with a key only paired phones have. */
    static String lookup(Context c) {
        HttpURLConnection u = null;
        try {
            String topic = "ch" + hex(derive(c, "topic")).substring(0, 40);
            u = (HttpURLConnection) new URL("https://ntfy.sh/" + topic + "/json?poll=1&since=12h").openConnection();
            u.setConnectTimeout(8000);
            u.setReadTimeout(8000);
            u.setRequestProperty("User-Agent", "CopyHop");
            String best = null;
            long newest = 0;
            SecretKeySpec k = new SecretKeySpec(derive(c, "seal"), "AES");
            for (String l : new String(Net.all(u.getInputStream()), "UTF-8").split("\n")) {
                try {
                    byte[] b = Base64.decode(new JSONObject(l).getString("message"), Base64.URL_SAFE);
                    Cipher x = Cipher.getInstance("AES/GCM/NoPadding");
                    x.init(Cipher.DECRYPT_MODE, k, new GCMParameterSpec(128, b, 0, 12));
                    JSONObject o = new JSONObject(new String(x.doFinal(b, 12, b.length - 12), "UTF-8"));
                    if (o.getLong("ts") >= newest && good(o.getString("url"))) { newest = o.getLong("ts"); best = o.getString("url"); }
                } catch (JSONException | GeneralSecurityException | RuntimeException ignored) { }
            }
            return best;
        } catch (IOException e) {
            return null;
        } finally { if (u != null) u.disconnect(); }
    }

    private static byte[] derive(Context c, String what) throws IOException {
        try {
            Mac m = Mac.getInstance("HmacSHA256");
            m.init(new SecretKeySpec(Conf.key(c).getBytes("UTF-8"), "HmacSHA256"));
            return m.doFinal(("copyhop-" + what).getBytes("UTF-8"));
        } catch (GeneralSecurityException e) { throw new IOException(e); }
    }
    private static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format("%02x", x));
        return s.toString();
    }

    // ---- one connection: local socket <-> WebSocket -------------------------
    private static void carry(Socket local) {
        try { join(local, connect()); } catch (IOException e) { shut(local); }
    }

    /** Copies both ways between a plain socket and a WebSocket until either side ends. */
    static void join(Socket local, SSLSocket ws) {
        try (Socket l = local; SSLSocket far = ws) {
            l.setTcpNoDelay(true);
            OutputStream out = far.getOutputStream();
            pool.execute(() -> {
                byte[] b = new byte[16384];
                try {
                    InputStream in = l.getInputStream();
                    for (int n; (n = in.read(b)) > 0; ) frame(out, 2, b, n);
                    frame(out, 8, new byte[0], 0);
                } catch (IOException ignored) { }
                shut(far);
            });
            receive(far.getInputStream(), l.getOutputStream(), out);
        } catch (IOException ignored) { }
    }

    private static void shut(Socket s) { try { s.close(); } catch (IOException ignored) { } }

    private static SSLSocket connect() throws IOException {
        String host = target;
        Socket raw = new Socket();
        try {
            InetAddress at;
            try { at = InetAddress.getByName(host); }
            // A brand new name may not have spread yet. Every Cloudflare edge address serves it, so use the parent's.
            catch (java.net.UnknownHostException e) { at = InetAddress.getByName("trycloudflare.com"); }
            raw.connect(new InetSocketAddress(at, 443), 8000);
            raw.setTcpNoDelay(true);
            raw.setSoTimeout(60000);
            SSLSocket s = (SSLSocket) ((SSLSocketFactory) SSLSocketFactory.getDefault()).createSocket(raw, host, 443, true);
            s.startHandshake();
            if (!HttpsURLConnection.getDefaultHostnameVerifier().verify(host, s.getSession())) throw new IOException("Wrong server");
            upgrade(s, host, path, "");
            return s;
        } catch (IOException e) { shut(raw); throw e; }
    }

    static void upgrade(SSLSocket s, String host, String path, String headers) throws IOException {
            byte[] k = new byte[16];
            random.nextBytes(k);
            s.getOutputStream().write(("GET " + path + " HTTP/1.1\r\nHost: " + host + "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                    + "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + Base64.encodeToString(k, Base64.NO_WRAP)
                    + "\r\nUser-Agent: CopyHop\r\n" + headers + "\r\n").getBytes("UTF-8"));
            ByteArrayOutputStream head = new ByteArrayOutputStream();
            InputStream in = s.getInputStream();
            int last4 = 0;
            while (last4 != 0x0d0a0d0a) {
                int x = in.read();
                if (x < 0 || head.size() > 16384) throw new IOException("Tunnel closed");
                head.write(x);
                last4 = last4 << 8 | x;
            }
            if (!head.toString("UTF-8").startsWith("HTTP/1.1 101")) throw new IOException("Tunnel is not answering");
    }

    private static void frame(OutputStream out, int op, byte[] b, int n) throws IOException {
        byte[] mask = new byte[4];
        random.nextBytes(mask);
        int h = n < 126 ? 6 : n < 65536 ? 8 : 14;
        byte[] f = new byte[h + n];
        f[0] = (byte) (0x80 | op);
        if (n < 126) f[1] = (byte) (0x80 | n);
        else { f[1] = (byte) (0x80 | 126); f[2] = (byte) (n >> 8); f[3] = (byte) n; }
        System.arraycopy(mask, 0, f, h - 4, 4);
        for (int i = 0; i < n; i++) f[h + i] = (byte) (b[i] ^ mask[i & 3]);
        synchronized (out) { out.write(f); out.flush(); }
    }

    private static void receive(InputStream raw, OutputStream local, OutputStream back) throws IOException {
        InputStream in = new java.io.BufferedInputStream(raw, 65536);
        byte[] b = new byte[65536];
        while (true) {
            int op = need(in) & 15, l = need(in) & 127;
            long n = l;
            if (l >= 126) { n = 0; for (int i = 0; i < (l == 126 ? 2 : 8); i++) n = n << 8 | need(in); }
            if (op == 8) return;
            if (op >= 8) { // ping or pong, at most 125 bytes
                byte[] p = new byte[(int) Math.min(n, 125)];
                for (int i = 0; i < p.length; i++) p[i] = (byte) need(in);
                if (op == 9) frame(back, 10, p, p.length);
                continue;
            }
            while (n > 0) {
                int r = in.read(b, 0, (int) Math.min(n, b.length));
                if (r < 0) throw new EOFException();
                local.write(b, 0, r);
                n -= r;
            }
            local.flush();
        }
    }
    private static int need(InputStream in) throws IOException { int x = in.read(); if (x < 0) throw new EOFException(); return x; }
}
