package io.github.stym01.copyhop;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import java.io.File;

/** Everything we remember about the paired PC, plus the user's options. */
final class Conf {
    static SharedPreferences p(Context c) { return c.getSharedPreferences("conf", Context.MODE_PRIVATE); }
    static boolean paired(Context c) { return !key(c).isEmpty(); }
    static String key(Context c) { return p(c).getString("key", ""); }
    static String fp(Context c) { return p(c).getString("fp", ""); }
    static String pc(Context c) { return p(c).getString("name", "PC"); }
    static int port(Context c) { return p(c).getInt("port", 8765); }
    static boolean on(Context c, String option) { return p(c).getBoolean("opt_" + option, true); }

    static String device(Context c) {
        String n = Settings.Global.getString(c.getContentResolver(), Settings.Global.DEVICE_NAME);
        if (n == null || n.trim().isEmpty()) n = Build.MODEL;
        return n.length() > 60 ? n.substring(0, 60) : n;
    }

    static boolean valid(Uri u) {
        return u != null && "copyhop".equals(u.getScheme()) && has(u, "h") && has(u, "k")
                && has(u, "id") && u.getQueryParameter("f") != null && u.getQueryParameter("f").matches("[0-9a-f]{64}");
    }
    private static boolean has(Uri u, String k) { String v = u.getQueryParameter(k); return v != null && !v.isEmpty(); }

    static void pair(Context c, Uri u) {
        int port = 8765;
        try { port = Integer.parseInt(u.getQueryParameter("p")); } catch (NumberFormatException ignored) { }
        String name = u.getQueryParameter("n");
        clearCaches(c);
        p(c).edit().putString("hosts", u.getQueryParameter("h")).putString("key", u.getQueryParameter("k"))
                .putString("fp", u.getQueryParameter("f")).putString("pcid", u.getQueryParameter("id"))
                .putString("name", name == null ? "PC" : name).putInt("port", port)
                .remove("host").remove("tunnel").putLong("last", -1).commit();
    }

    static void unpair(Context c) {
        clearCaches(c);
        p(c).edit().remove("key").remove("fp").remove("hosts").remove("host").remove("pcid").remove("tunnel").putLong("last", -1).commit();
    }

    /** Cached previews and the offline list belong to one PC. */
    private static void clearCaches(Context c) {
        wipe(new File(c.getCacheDir(), "thumbs"));
        wipe(new File(c.getCacheDir(), "clip"));
        new File(c.getFilesDir(), "items.json").delete();
        new File(c.getFilesDir(), "keys.json").delete();
    }
    private static void wipe(File d) { File[] l = d.listFiles(); if (l != null) for (File f : l) f.delete(); }
}
