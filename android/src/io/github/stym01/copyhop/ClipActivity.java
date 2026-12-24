package io.github.stym01.copyhop;

import android.app.Activity;
import android.widget.Toast;

/** Invisible. Android only lets an app read the clipboard while it has focus, so we take it for an instant. */
public class ClipActivity extends Activity {
    private boolean done;
    @Override public void onWindowFocusChanged(boolean focus) {
        if (!focus || done) return;
        done = true;
        if (!Conf.paired(this)) { Toast.makeText(this, "Pair CopyHop with your PC first", Toast.LENGTH_LONG).show(); finish(); return; }
        new Thread(() -> {
            String m;
            try { m = Outbox.clipboard(this, false); } catch (Exception e) { m = e.getMessage(); }
            final String s = m;
            runOnUiThread(() -> { if (s != null) Toast.makeText(this, s, Toast.LENGTH_SHORT).show(); finish(); });
        }).start();
    }
}
