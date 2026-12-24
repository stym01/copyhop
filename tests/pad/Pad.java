package test.pad;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.EditText;

/** One empty text field, standing in for "any other app" in the emulator tests. */
public class Pad extends Activity {
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        EditText e = new EditText(this);
        e.setTextSize(22);
        e.setGravity(android.view.Gravity.TOP);
        e.setPadding(50, 60, 50, 50);
        e.setBackground(null);
        setContentView(e);
        e.requestFocus();
        // "--ez share true" acts like a gallery: it opens Android's share menu for a photo
        if (getIntent().getBooleanExtra("share", false)) {
            Uri u = Uri.parse("content://test.pad.photos/Mountains.png");
            Intent i = new Intent(Intent.ACTION_SEND).setType("image/png").putExtra(Intent.EXTRA_STREAM, u)
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            i.setClipData(android.content.ClipData.newRawUri("Mountains.png", u));
            startActivity(Intent.createChooser(i, null));
        }
    }

    /** One picture, readable only by the app it is shared with. */
    public static class Photos extends android.content.ContentProvider {
        @Override public boolean onCreate() { return true; }
        @Override public String getType(Uri u) { return "image/png"; }
        @Override public android.content.res.AssetFileDescriptor openAssetFile(Uri u, String mode) throws java.io.FileNotFoundException {
            try { return getContext().getAssets().openFd("photo.png"); } catch (java.io.IOException e) { throw new java.io.FileNotFoundException(); }
        }
        @Override public android.database.Cursor query(Uri u, String[] p, String s, String[] a, String o) {
            android.database.MatrixCursor c = new android.database.MatrixCursor(new String[]{"_display_name"});
            c.addRow(new Object[]{"Mountains.png"});
            return c;
        }
        @Override public Uri insert(Uri u, android.content.ContentValues v) { return null; }
        @Override public int delete(Uri u, String s, String[] a) { return 0; }
        @Override public int update(Uri u, android.content.ContentValues v, String s, String[] a) { return 0; }
    }
}
