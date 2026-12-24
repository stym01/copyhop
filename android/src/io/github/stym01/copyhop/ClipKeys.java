package io.github.stym01.copyhop;

import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.inputmethodservice.InputMethodService;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputMethodManager;
import android.widget.BaseAdapter;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** A keyboard that is only a clipboard: the whole history, one tap to type it, then back to your normal keyboard. */
public class ClipKeys extends InputMethodService {
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final List<JSONObject> all = new ArrayList<>(), rows = new ArrayList<>();
    private boolean pinned;
    private TextView empty, tabAll, tabPinned;
    private BaseAdapter list;

    private int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }
    private boolean light() { return getResources().getBoolean(R.bool.light); }
    private int text() { return light() ? 0xFF13201E : 0xFFE7EFED; }
    private int card() { return light() ? 0xFFFFFFFF : 0xFF17201E; }
    private int accent() { return light() ? 0xFF0F766E : 0xFF2DD4BF; }

    private GradientDrawable box(int color) { GradientDrawable d = new GradientDrawable(); d.setColor(color); d.setCornerRadius(dp(10)); return d; }

    private TextView key(LinearLayout bar, String label, String spoken, float weight, View.OnClickListener l) {
        TextView t = new TextView(this);
        t.setText(label);
        t.setContentDescription(spoken);
        t.setTextColor(text());
        t.setTextSize(15);
        t.setGravity(Gravity.CENTER);
        t.setSingleLine(true);
        t.setBackground(box(card()));
        t.setOnClickListener(l);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, dp(44), weight);
        p.setMargins(dp(3), 0, dp(3), 0);
        bar.addView(t, p);
        return t;
    }

    @Override public View onCreateInputView() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(getColor(R.color.bg));
        root.setPadding(dp(5), dp(8), dp(5), dp(8));

        LinearLayout top = new LinearLayout(this);
        key(top, "Keyboard", "Back to your keyboard", 1.4f, v -> back());
        tabAll = key(top, "All", "All copies", 1, v -> tab(false));
        tabPinned = key(top, "Pinned", "Pinned copies", 1, v -> tab(true));
        key(top, "⌫", "Delete", .8f, v -> sendDownUpKeyEvents(KeyEvent.KEYCODE_DEL));
        key(top, "⏎", "Enter", .8f, v -> sendKeyChar('\n'));
        root.addView(top);

        empty = new TextView(this);
        empty.setTextColor(text());
        empty.setAlpha(.7f);
        empty.setGravity(Gravity.CENTER);
        empty.setPadding(dp(20), dp(24), dp(20), dp(24));
        root.addView(empty);

        ListView l = new ListView(this);
        l.setDivider(null);
        l.setAdapter(list = new BaseAdapter() {
            @Override public int getCount() { return rows.size(); }
            @Override public Object getItem(int i) { return rows.get(i); }
            @Override public long getItemId(int i) { return i; }
            @Override public View getView(int i, View old, ViewGroup parent) {
                LinearLayout w = (LinearLayout) old;
                if (w == null) {
                    w = new LinearLayout(ClipKeys.this);
                    w.setPadding(dp(3), dp(6), dp(3), 0);
                    TextView t = new TextView(ClipKeys.this);
                    t.setTextColor(text());
                    t.setTextSize(15);
                    t.setMaxLines(3);
                    t.setEllipsize(TextUtils.TruncateAt.END);
                    t.setPadding(dp(12), dp(10), dp(12), dp(10));
                    t.setBackground(box(card()));
                    w.addView(t, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
                }
                String s = rows.get(i).optString("text").trim();
                ((TextView) w.getChildAt(0)).setText(s.length() > 300 ? s.substring(0, 300) : s);
                return w;
            }
        });
        l.setOnItemClickListener((p, v, i, id) -> insert(rows.get(i)));
        root.addView(l, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(250)));
        tab(false);
        return root;
    }

    @Override public boolean onEvaluateFullscreenMode() { return false; }

    @Override public void onStartInputView(EditorInfo info, boolean again) {
        super.onStartInputView(info, again);
        LinkService.kick(this);
        io.execute(() -> {
            File cache = new File(getFilesDir(), "keys.json");
            try { if (cache.exists()) show(new String(Files.readAllBytes(cache.toPath()), "UTF-8")); } catch (IOException ignored) { }
            try {
                byte[] b = Net.get(this, "/api/items?kind=text&limit=200");
                try (FileOutputStream o = new FileOutputStream(cache)) { o.write(b); }
                show(new String(b, "UTF-8"));
            } catch (IOException e) { ui.post(this::filter); }
        });
    }

    private void show(String json) {
        List<JSONObject> l = new ArrayList<>();
        try {
            JSONArray a = new JSONObject(json).getJSONArray("items");
            for (int i = 0; i < a.length(); i++) l.add(a.getJSONObject(i));
        } catch (JSONException e) { return; }
        ui.post(() -> { all.clear(); all.addAll(l); filter(); });
    }

    private void tab(boolean p) {
        pinned = p;
        tabAll.setTypeface(null, p ? Typeface.NORMAL : Typeface.BOLD);
        tabPinned.setTypeface(null, p ? Typeface.BOLD : Typeface.NORMAL);
        tabAll.setTextColor(p ? text() : accent());
        tabPinned.setTextColor(p ? accent() : text());
        filter();
    }

    private void filter() {
        if (list == null) return;
        rows.clear();
        for (JSONObject o : all) if (!pinned || o.optBoolean("pinned")) rows.add(o);
        list.notifyDataSetChanged();
        empty.setVisibility(rows.isEmpty() ? View.VISIBLE : View.GONE);
        empty.setText(pinned ? "Tap the star on a copy in CopyHop to keep it here." : "What you copy on your phone or PC will show up here.");
    }

    private void insert(JSONObject o) {
        InputConnection target = getCurrentInputConnection();
        if (!o.optBoolean("cut")) { type(target, o.optString("text")); return; }
        io.execute(() -> { // long texts are shortened in the list, so fetch the rest first
            try {
                String s = new JSONObject(new String(Net.get(this, "/api/items/" + o.getLong("id")), "UTF-8")).getString("text");
                ui.post(() -> { if (target == getCurrentInputConnection()) type(target, s); });
            } catch (IOException | JSONException e) {
                ui.post(() -> android.widget.Toast.makeText(this, "Your PC isn't reachable, so only part of this text is here", android.widget.Toast.LENGTH_SHORT).show());
            }
        });
    }

    private void type(InputConnection c, String s) {
        if (c == null) return;
        c.commitText(s, 1);
        // Sending text doesn't wait for the app, and switching keyboards cuts the connection. Asking a
        // question does wait, so once it is answered the text has arrived.
        c.getTextBeforeCursor(1, 0);
        ui.postDelayed(this::back, 80);
    }

    private void back() {
        if (!switchToPreviousInputMethod() && !switchToNextInputMethod(false))
            getSystemService(InputMethodManager.class).showInputMethodPicker();
    }

    @Override public void onDestroy() { io.shutdown(); super.onDestroy(); }
}
