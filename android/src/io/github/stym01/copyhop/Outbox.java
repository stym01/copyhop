package io.github.stym01.copyhop;

import android.content.ClipData;
import android.content.ClipDescription;
import android.content.ClipboardManager;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.webkit.MimeTypeMap;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import org.json.JSONException;
import org.json.JSONObject;

/** Things waiting to go to the PC. On disk, so they survive the PC being off or the phone restarting. */
final class Outbox {
    private static final AtomicInteger n = new AtomicInteger();

    static File dir(Context c) { File d = new File(c.getFilesDir(), "outbox"); d.mkdirs(); return d; }
    private static String id() { return String.format("%014d-%04d", System.currentTimeMillis(), n.incrementAndGet() % 10000); }

    private static void write(File f, byte[] b) throws IOException {
        File t = new File(f.getPath() + ".tmp");
        try (FileOutputStream o = new FileOutputStream(t)) { o.write(b); }
        if (!t.renameTo(f)) throw new IOException("Could not save");
    }

    static void text(Context c, String s, boolean quiet) throws IOException {
        try {
            write(new File(dir(c), id() + ".json"), new JSONObject().put("text", s).put("quiet", quiet).toString().getBytes("UTF-8"));
        } catch (JSONException e) { throw new IOException(e); }
        LinkService.kick(c);
    }

    static void uri(Context c, Uri u, String batch, boolean shot) throws IOException {
        // A hostile app could share a file:// link into our own private folder.
        if (!"content".equals(u.getScheme())) throw new IOException("That app shared something CopyHop can't read");
        String id = id();
        File data = new File(dir(c), id + ".bin");
        try (InputStream in = c.getContentResolver().openInputStream(u); FileOutputStream out = new FileOutputStream(data)) {
            if (in == null) throw new IOException("Could not open that file");
            Net.copy(in, out);
        } catch (IOException | RuntimeException e) {
            data.delete();
            throw e instanceof IOException ? (IOException) e : new IOException("Could not open that file", e);
        }
        try {
            write(new File(dir(c), id + ".json"), new JSONObject().put("name", name(c, u)).put("batch", batch).put("shot", shot)
                    .put("quiet", shot).toString().getBytes("UTF-8"));
        } catch (JSONException e) { throw new IOException(e); }
        LinkService.kick(c);
    }

    private static String name(Context c, Uri u) {
        String s = null;
        try (Cursor q = c.getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (q != null && q.moveToFirst()) s = q.getString(0);
        } catch (RuntimeException ignored) { }
        if (s == null || s.isEmpty()) s = "From phone " + UUID.randomUUID().toString().substring(0, 6);
        if (!s.contains(".")) {
            String e = MimeTypeMap.getSingleton().getExtensionFromMimeType(c.getContentResolver().getType(u));
            if (e != null) s += "." + e;
        }
        return s;
    }

    static File[] pending(Context c) {
        File[] l = dir(c).listFiles((d, f) -> f.endsWith(".json"));
        if (l == null) return new File[0];
        Arrays.sort(l);
        return l;
    }

    /** Must run while one of our windows has focus. Returns a message for the user. */
    static String clipboard(Context c, boolean auto) throws IOException {
        ClipData d = c.getSystemService(ClipboardManager.class).getPrimaryClip();
        if (d == null || d.getItemCount() == 0) return "Nothing on the clipboard";
        ClipDescription desc = d.getDescription();
        if (auto && desc.getExtras() != null && desc.getExtras().getBoolean("android.content.extra.IS_SENSITIVE")) return null;
        Uri u = d.getItemAt(0).getUri();
        CharSequence t = d.getItemAt(0).getText();
        if (t != null && t.toString().trim().length() > 0) {
            if (auto && t.toString().equals(LinkService.lastText)) return null;
            LinkService.lastText = t.toString();
            text(c, t.toString(), auto);
        } else if (u != null) {
            if (BlobProvider.AUTHORITY.equals(u.getAuthority())) return auto ? null : "That came from your PC";
            uri(c, u, "", false);
        } else return "Nothing on the clipboard";
        return null;
    }
}
