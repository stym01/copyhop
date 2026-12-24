package io.github.stym01.copyhop;

import android.content.Context;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.URL;
import java.net.URLEncoder;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.Set;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** HTTPS to the PC. We trust exactly one certificate: the one whose fingerprint was in the QR code. */
final class Net {
    static final class Refused extends IOException {
        final int code;
        Refused(int code, String m) { super(m); this.code = code; }
    }

    private static SSLSocketFactory factory;
    private static String factoryFp;

    private static synchronized SSLSocketFactory factory(final String fp) throws IOException {
        if (factory != null && fp.equals(factoryFp)) return factory;
        try {
            SSLContext s = SSLContext.getInstance("TLS");
            s.init(null, new TrustManager[]{new X509TrustManager() {
                public void checkClientTrusted(X509Certificate[] c, String a) throws CertificateException { throw new CertificateException(); }
                public void checkServerTrusted(X509Certificate[] c, String a) throws CertificateException {
                    try {
                        byte[] d = MessageDigest.getInstance("SHA-256").digest(c[0].getEncoded());
                        StringBuilder b = new StringBuilder();
                        for (byte x : d) b.append(String.format("%02x", x));
                        if (!b.toString().equals(fp)) throw new CertificateException("Not the paired PC");
                    } catch (java.security.NoSuchAlgorithmException e) { throw new CertificateException(e); }
                }
                public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            }}, null);
            factory = s.getSocketFactory();
            factoryFp = fp;
            return factory;
        } catch (java.security.GeneralSecurityException e) { throw new IOException(e); }
    }

    static HttpsURLConnection open(Context c, String host, String method, String path, int readMs) throws IOException {
        if (host == null) throw new IOException("Your PC isn't reachable right now");
        HttpsURLConnection u = (HttpsURLConnection) new URL("https://" + (Far.is(host) ? host : host + ":" + Conf.port(c)) + path).openConnection();
        u.setSSLSocketFactory(factory(Conf.fp(c)));
        u.setHostnameVerifier((h, s) -> true); // identity is the pinned certificate, not the changing IP
        u.setConnectTimeout(2500);
        u.setReadTimeout(readMs);
        u.setRequestMethod(method);
        u.setUseCaches(false);
        u.setRequestProperty("X-Key", Conf.key(c));
        u.setRequestProperty("X-Device", enc(Conf.device(c)));
        return u;
    }

    /** A two-way channel to the PC, for screen control. */
    static SSLSocket socket(Context c, String host, String path) throws IOException {
        if (host == null) throw new IOException("Your PC isn't reachable right now");
        int at = host.indexOf(':');
        java.net.Socket raw = new java.net.Socket();
        try {
            raw.connect(new java.net.InetSocketAddress(at < 0 ? host : host.substring(0, at),
                    at < 0 ? Conf.port(c) : Integer.parseInt(host.substring(at + 1))), 8000);
            raw.setTcpNoDelay(true);
            SSLSocket s = (SSLSocket) factory(Conf.fp(c)).createSocket(raw, "copyhop", Conf.port(c), true);
            s.startHandshake(); // the pinned certificate check happens here
            Far.upgrade(s, "copyhop", path, "X-Key: " + Conf.key(c) + "\r\n");
            return s;
        } catch (IOException e) { raw.close(); throw e; }
    }

    static InputStream check(HttpsURLConnection u) throws IOException {
        int code = u.getResponseCode();
        if (code < 400) return u.getInputStream();
        InputStream e = u.getErrorStream();
        throw new Refused(code, e == null ? "Error " + code : new String(all(e), "UTF-8"));
    }

    static byte[] get(Context c, String path) throws IOException { return call(c, "GET", path, null); }

    static byte[] call(Context c, String method, String path, String body) throws IOException {
        HttpsURLConnection u = open(c, LinkService.host, method, path, 20000);
        if (body != null && !body.isEmpty()) {
            byte[] b = body.getBytes("UTF-8");
            u.setDoOutput(true);
            u.setFixedLengthStreamingMode(b.length);
            try (OutputStream o = u.getOutputStream()) { o.write(b); }
        }
        return all(check(u));
    }

    static byte[] all(InputStream in) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        copy(in, o);
        return o.toByteArray();
    }

    static void copy(InputStream in, OutputStream out) throws IOException {
        try (InputStream i = in) {
            byte[] b = new byte[65536];
            for (int n; (n = i.read(b)) > 0; ) out.write(b, 0, n);
        }
    }

    static String enc(String s) {
        try { return URLEncoder.encode(s, "UTF-8").replace("+", "%20"); } catch (java.io.UnsupportedEncodingException e) { return ""; }
    }

    /** Ask the local network where the PC is now; its address may have changed. */
    static String discover(Context c) {
        String id = Conf.p(c).getString("pcid", "");
        int port = Conf.port(c);
        try (DatagramSocket s = new DatagramSocket()) {
            s.setBroadcast(true);
            s.setSoTimeout(700);
            byte[] q = ("COPYHOP?" + id).getBytes("UTF-8");
            Set<InetAddress> to = new LinkedHashSet<>();
            to.add(InetAddress.getByName("255.255.255.255"));
            for (NetworkInterface n : Collections.list(NetworkInterface.getNetworkInterfaces()))
                if (n.isUp() && !n.isLoopback())
                    for (InterfaceAddress a : n.getInterfaceAddresses())
                        if (a.getBroadcast() != null) to.add(a.getBroadcast());
            for (int i = 0; i < 2; i++) {
                for (InetAddress a : to) try { s.send(new DatagramPacket(q, q.length, a, port)); } catch (IOException ignored) { }
                try {
                    DatagramPacket r = new DatagramPacket(new byte[200], 200);
                    s.receive(r);
                    if (new String(r.getData(), 0, r.getLength(), "UTF-8").startsWith("COPYHOP!" + id + ":"))
                        return r.getAddress().getHostAddress();
                } catch (java.net.SocketTimeoutException ignored) { }
            }
        } catch (IOException ignored) { }
        return null;
    }
}
