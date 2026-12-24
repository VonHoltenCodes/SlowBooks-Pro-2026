package org.slowbooks.mobile;

import android.os.Bundle;
import android.view.WindowManager;
import com.journeyapps.barcodescanner.CaptureActivity;

/** Avoid screenshots of a live pairing QR. No barcode images are retained. */
public final class SecureCaptureActivity extends CaptureActivity {
    @Override protected void onCreate(Bundle state) {
        getWindow().setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE);
        super.onCreate(state);
    }
}
