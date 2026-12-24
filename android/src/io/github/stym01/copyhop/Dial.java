package io.github.stym01.copyhop;

import android.Manifest;
import android.content.Context;
import android.content.pm.PackageManager;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.provider.Settings;
import android.util.Log;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import javax.net.ssl.SSLSocket;

/** "Let my PC control this phone": joins the paired PC to this phone's own debugging service, which checks the PC's key itself. */
final class Dial {
    static boolean available(Context c) { return c.checkSelfPermission(Manifest.permission.WRITE_SECURE_SETTINGS) == PackageManager.PERMISSION_GRANTED; }
    static boolean on(Context c) { return available(c) && Conf.paired(c) && Conf.on(c, "control"); }

    static void answer(Context c, String host, String id) {
        if (!on(c) || !id.matches("[0-9a-f]{32}")) return;
        try {
            Socket adb = adb(c);
            SSLSocket pc;
            try { pc = Net.socket(c, host, "/api/dial/" + id); } catch (IOException e) { adb.close(); throw e; }
            Far.join(adb, pc);
        } catch (IOException e) { Log.i(LinkService.TAG, "control: " + e); }
    }

    private static Socket local(int port) throws IOException {
        Socket s = new Socket();
        try { s.connect(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), port), 2000); return s; }
        catch (IOException e) { s.close(); throw e; }
    }

    /** Port 5555 once it has been set up; after a restart, wireless debugging gets us back in (needs Wi-Fi). */
    private static synchronized Socket adb(Context c) throws IOException {
        try { return local(5555); } catch (IOException ignored) { }
        Settings.Global.putInt(c.getContentResolver(), "adb_wifi_enabled", 1);
        int port = find(c);
        if (port == 0) throw new IOException("wireless debugging did not start");
        return local(port);
    }

    private static int find(Context c) {
        NsdManager m = c.getSystemService(NsdManager.class);
        AtomicInteger port = new AtomicInteger();
        CountDownLatch done = new CountDownLatch(1);
        NsdManager.DiscoveryListener l = new NsdManager.DiscoveryListener() {
            public void onStartDiscoveryFailed(String t, int e) { done.countDown(); }
            public void onStopDiscoveryFailed(String t, int e) { }
            public void onDiscoveryStarted(String t) { }
            public void onDiscoveryStopped(String t) { }
            public void onServiceLost(NsdServiceInfo s) { }
            @SuppressWarnings("deprecation")
            public void onServiceFound(NsdServiceInfo s) {
                m.resolveService(s, new NsdManager.ResolveListener() {
                    public void onResolveFailed(NsdServiceInfo i, int e) { }
                    public void onServiceResolved(NsdServiceInfo i) {
                        try { // another phone on this Wi-Fi may be offering the same thing
                            if (NetworkInterface.getByInetAddress(i.getHost()) != null) { port.set(i.getPort()); done.countDown(); }
                        } catch (java.net.SocketException ignored) { }
                    }
                });
            }
        };
        m.discoverServices("_adb-tls-connect._tcp", NsdManager.PROTOCOL_DNS_SD, l);
        try { done.await(25, TimeUnit.SECONDS); } catch (InterruptedException ignored) { }
        try { m.stopServiceDiscovery(l); } catch (RuntimeException ignored) { }
        return port.get();
    }
}
