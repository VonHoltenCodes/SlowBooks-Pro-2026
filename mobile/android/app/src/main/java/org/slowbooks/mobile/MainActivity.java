package org.slowbooks.mobile;

import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.FragmentActivity;
import com.google.zxing.integration.android.IntentIntegrator;
import com.google.zxing.integration.android.IntentResult;
import java.net.URI;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.crypto.Cipher;
import org.json.JSONObject;

/** Pairing and identity screen; no accounting records are cached. */
public final class MainActivity extends FragmentActivity {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private CredentialVault vault;
    private LinearLayout body;
    private TextView status;
    private Button action, scan, forget;
    private EditText pairingText;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE);
        vault = new CredentialVault(this);
        render();
    }

    private void render() {
        scan = forget = null;
        pairingText = null;
        ScrollView scroll = new ScrollView(this);
        body = new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (24 * getResources().getDisplayMetrics().density);
        body.setPadding(pad, pad, pad, pad);
        scroll.addView(body);
        setContentView(scroll);

        TextView heading = text("SlowBooks Mobile");
        heading.setTextSize(26);
        if (vault.hasConnection()) {
            text(vault.isLegacy()
                    ? "This connection predates biometric protection. Revoke its old token on your server and forget it here before pairing again."
                    : "Saved device connection. Unlock with a strong biometric to verify it with your server.");
            action = button("Unlock and verify connection");
            action.setOnClickListener(v -> verifySaved());
            action.setEnabled(!vault.isLegacy());
            forget = button("Forget this device connection");
            forget.setOnClickListener(v -> confirmForget());
        } else {
            text("On your SlowBooks computer, sign in as administrator over HTTPS. Create a mobile pairing QR under Settings → API Tokens → Manage Android mobile devices.");
            scan = button("Scan pairing QR");
            scan.setOnClickListener(v -> new IntentIntegrator(this)
                    .setDesiredBarcodeFormats(IntentIntegrator.QR_CODE)
                    .setCaptureActivity(SecureCaptureActivity.class)
                    .setPrompt("Scan the SlowBooks device pairing QR")
                    .setBeepEnabled(false).setBarcodeImageEnabled(false).initiateScan());
            text("Or paste the pairing payload:");
            pairingText = new EditText(this);
            pairingText.setSingleLine(true);
            pairingText.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
            pairingText.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
            pairingText.setSaveEnabled(false);
            pairingText.setImeOptions(android.view.inputmethod.EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
            body.addView(pairingText, new LinearLayout.LayoutParams(-1, -2));
            action = button("Pair device");
            action.setOnClickListener(v -> {
                String payload = pairingText.getText().toString();
                pairingText.setText("");
                confirmPairing(payload);
            });
        }
        status = text("");
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        IntentResult result = IntentIntegrator.parseActivityResult(requestCode, resultCode, data);
        if (result != null) {
            if (result.getContents() != null && !vault.hasConnection()) confirmPairing(result.getContents());
        } else {
            super.onActivityResult(requestCode, resultCode, data);
        }
    }

    private TextView text(String value) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(16);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = (int) (12 * getResources().getDisplayMetrics().density);
        body.addView(view, params);
        return view;
    }

    private Button button(String title) {
        Button b = new Button(this);
        b.setText(title);
        body.addView(b, new LinearLayout.LayoutParams(-1, -2));
        return b;
    }

    private void busy(boolean value) {
        action.setEnabled(!value && !vault.isLegacy());
        if (scan != null) scan.setEnabled(!value);
        if (forget != null) forget.setEnabled(!value);
        if (pairingText != null) pairingText.setEnabled(!value);
    }

    private void onUi(Runnable job) {
        runOnUiThread(() -> {
            if (!isDestroyed() && !isFinishing()) job.run();
        });
    }

    private interface CipherAction { void run(Cipher cipher); }

    private void authenticate(Cipher cipher, CipherAction next) {
        if (BiometricManager.from(this).canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG)
                != BiometricManager.BIOMETRIC_SUCCESS) {
            failure("Enroll a strong biometric in Android settings first. Pairing does not fall back to unprotected credentials.");
            return;
        }
        BiometricPrompt prompt = new BiometricPrompt(this, ContextCompat.getMainExecutor(this),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                        BiometricPrompt.CryptoObject authenticated = result.getCryptoObject();
                        if (authenticated == null || authenticated.getCipher() == null) {
                            failure("Biometric cipher authorization failed.");
                            return;
                        }
                        next.run(authenticated.getCipher());
                    }

                    @Override public void onAuthenticationError(int errorCode, CharSequence errString) {
                        failure("Biometric authorization cancelled or unavailable.");
                    }
                });
        prompt.authenticate(new BiometricPrompt.PromptInfo.Builder()
                .setTitle("Authorize SlowBooks credential")
                .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG)
                .setNegativeButtonText("Cancel").build(), new BiometricPrompt.CryptoObject(cipher));
    }

    private void confirmPairing(String payload) {
        final URI server;
        final String company;
        final String code;
        try {
            if (payload == null || payload.length() > 4096) throw new IllegalArgumentException();
            JSONObject qr = new JSONObject(payload);
            if (qr.length() != 4 || !(qr.get("version") instanceof Integer) || qr.getInt("version") != 1)
                throw new IllegalArgumentException();
            server = Connection.origin(requiredString(qr, "origin"));
            company = requiredString(qr, "company_file");
            code = requiredString(qr, "pairing_code");
            Connection.validateCompany(company);
            Connection.validatePairingCode(code);
        } catch (Exception e) {
            failure("Invalid SlowBooks pairing QR. Generate a new one on your server.");
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("Trust this server?")
                .setMessage("Pair only with your own trusted SlowBooks server:\n" + server
                        + "\nCompany: " + (company.isEmpty() ? "(database without a file name)" : company)
                        + "\nRead-only access. The pairing code is sent only to this HTTPS origin.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Pair", (d, which) -> {
                    busy(true);
                    try {
                        authenticate(vault.prepareEncrypt(), cipher -> pair(server, company, code, cipher));
                    } catch (Exception e) {
                        failure("Biometric credential storage unavailable. No pairing code was sent.");
                    }
                }).show();
    }

    private void pair(URI server, String company, String code, Cipher cipher) {
        status.setText("Pairing and verifying company…");
        worker.execute(() -> {
            try {
                Connection.Reply reply = Connection.exchange(server, company, code);
                JSONObject issued = new JSONObject(reply.json);
                String secret = requiredString(issued, "token");
                String id = requiredString(issued, "device_id");
                if (!id.matches("[a-f0-9]{32}") || !company.equals(requiredString(issued, "company_file"))
                        || !"readonly".equals(requiredString(issued, "role"))) throw new IllegalArgumentException();
                Connection.validateToken(secret);
                // A successful exchange is not enough; check the ordinary auth gate.
                String summary = verify(server, company, secret);
                vault.save(cipher, server.toString(), company, secret);
                onUi(() -> {
                    render();
                    status.setText("Paired and biometrically protected\n" + summary);
                });
            } catch (Exception e) {
                // The server may already have consumed the grant. Never retry automatically.
                failure("Pairing did not finish. Revoke any device created on the server and generate a new QR.");
            }
        });
    }

    private void verifySaved() {
        busy(true);
        try {
            authenticate(vault.prepareDecrypt(), cipher -> {
                status.setText("Verifying server and company…");
                worker.execute(() -> {
                    try {
                        JSONObject data = vault.load(cipher);
                        String summary = verify(Connection.origin(requiredString(data, "server")),
                                requiredString(data, "company"), requiredString(data, "token"));
                        onUi(() -> {
                            status.setText("Verified\n" + summary);
                            busy(false);
                        });
                    } catch (Connection.Failure e) {
                        failure(e.getMessage());
                    } catch (Exception e) {
                        failure("Unable to unlock or verify the connection. Check the server or revoke and re-pair.");
                    }
                });
            });
        } catch (Exception e) {
            failure("Credential key unavailable (possibly changed biometrics). Revoke and re-pair.");
        }
    }

    private String verify(URI server, String company, String secret) throws Exception {
        Connection.Reply reply = Connection.whoami(server, secret, company);
        JSONObject identity = new JSONObject(reply.json);
        Object endsWithMaker = identity.get("ends_with_maker");
        if (!(endsWithMaker instanceof Boolean)) throw new IllegalArgumentException();
        Connection.verifyIdentity(company, false, reply.companyHeader,
                requiredString(identity, "company_file"), requiredString(identity, "role"),
                requiredString(identity, "label"), (Boolean) endsWithMaker);
        return "Company: " + requiredString(identity, "company_name")
                + "\nRole: read-only\nServer: " + server;
    }

    private static String requiredString(JSONObject object, String key) throws Exception {
        Object value = object.get(key);
        if (!(value instanceof String)) throw new IllegalArgumentException();
        return (String) value;
    }

    private void failure(String message) {
        onUi(() -> {
            status.setText(message);
            busy(false);
        });
    }

    private void confirmForget() {
        new AlertDialog.Builder(this).setTitle("Forget this device?")
                .setMessage("This destroys local credentials, not the server token. Revoke the device under Manage Android mobile devices (or API Tokens for legacy connections).")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Forget locally", (d, which) -> {
                    busy(true);
                    worker.execute(() -> {
                        try {
                            vault.forget();
                            onUi(() -> {
                                render();
                                status.setText("Forgotten locally. Revoke the device on the server.");
                            });
                        } catch (Exception e) {
                            failure("Local removal failed; revoke the token on the server.");
                        }
                    });
                }).show();
    }

    @Override protected void onDestroy() {
        worker.shutdownNow();
        super.onDestroy();
    }
}
