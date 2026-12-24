package test.pad;

import android.app.Activity;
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
    }
}
