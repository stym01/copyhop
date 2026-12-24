package io.github.stym01.copyhop;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Toast;
import java.util.ArrayList;
import java.util.UUID;

/** Share sheet and text selection menu: "Send to PC". */
public class SendActivity extends Activity {
    @SuppressWarnings("deprecation")
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (b != null) { finish(); return; }
        if (!Conf.paired(this)) { say("Pair CopyHop with your PC first"); finish(); return; }
        Intent i = getIntent();
        ArrayList<Uri> uris = new ArrayList<>();
        CharSequence text = null;
        try {
            if (Intent.ACTION_PROCESS_TEXT.equals(i.getAction())) text = i.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT);
            else if (Intent.ACTION_SEND_MULTIPLE.equals(i.getAction())) {
                ArrayList<Uri> l = i.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
                if (l != null) uris.addAll(l);
            } else {
                Uri u = i.getParcelableExtra(Intent.EXTRA_STREAM);
                if (u != null) uris.add(u); else text = i.getCharSequenceExtra(Intent.EXTRA_TEXT);
            }
        } catch (RuntimeException ignored) { }
        if (uris.isEmpty() && (text == null || text.toString().trim().isEmpty())) { say("Nothing to send"); finish(); return; }
        if (!uris.isEmpty()) say(uris.size() == 1 ? "Sending…" : "Sending " + uris.size() + " files…");
        final String t = text == null ? null : text.toString();
        // Our permission to read shared files ends with this activity, so copy before finishing.
        new Thread(() -> {
            String err = null, batch = uris.size() > 1 ? UUID.randomUUID().toString() : "";
            try {
                if (uris.isEmpty()) Outbox.text(this, t, false);
                for (Uri u : uris) Outbox.uri(this, u, batch, false);
            } catch (Exception e) { err = String.valueOf(e.getMessage()); }
            final String m = err;
            runOnUiThread(() -> { if (m != null) say(m); finish(); });
        }).start();
    }
    private void say(String s) { Toast.makeText(this, s, Toast.LENGTH_SHORT).show(); }
}
