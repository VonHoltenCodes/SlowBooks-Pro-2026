package org.slowbooks.mobile;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONObject;

/** The biometric prompt authorizes the actual Keystore cipher, not just the UI. */
final class CredentialVault {
    private static final String ALIAS = "slowbooks.mobile.connection.biometric.v2";
    private static final String OLD_ALIAS = "slowbooks.mobile.connection.v1";
    private static final String ENTRY = "connection";
    private static final byte[] AAD = "slowbooks-mobile-connection-v2".getBytes(StandardCharsets.UTF_8);
    private final SharedPreferences prefs;

    CredentialVault(Context context) {
        prefs = context.getSharedPreferences("device_connection", Context.MODE_PRIVATE);
    }

    boolean hasConnection() { return prefs.contains(ENTRY); }

    boolean isLegacy() {
        String record = prefs.getString(ENTRY, "");
        return hasConnection() && !record.startsWith("v2:");
    }

    private KeyStore keyStore() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        return store;
    }

    private SecretKey key(boolean create) throws Exception {
        KeyStore store = keyStore();
        if (store.containsAlias(ALIAS)) return (SecretKey) store.getKey(ALIAS, null);
        if (!create) throw new IllegalStateException("Connection key unavailable");
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        KeyGenParameterSpec.Builder builder = new KeyGenParameterSpec.Builder(ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(256)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .setUserAuthenticationRequired(true)
                .setInvalidatedByBiometricEnrollment(true);
        if (Build.VERSION.SDK_INT >= 30) {
            builder.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG);
        } else {
            builder.setUserAuthenticationValidityDurationSeconds(-1);
        }
        generator.init(builder.build());
        return generator.generateKey();
    }

    Cipher prepareEncrypt() throws Exception {
        if (hasConnection()) throw new IllegalStateException("Forget the existing connection first");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key(true));
        return cipher;
    }

    void save(Cipher authorizedCipher, String server, String company, String token) throws Exception {
        if (hasConnection()) throw new IllegalStateException("Forget the existing connection first");
        Connection.origin(server);
        Connection.validateCompany(company);
        Connection.validateToken(token);
        JSONObject data = new JSONObject().put("server", server).put("company", company).put("token", token);
        authorizedCipher.updateAAD(AAD);
        byte[] ciphertext = authorizedCipher.doFinal(data.toString().getBytes(StandardCharsets.UTF_8));
        String record = "v2:" + Base64.encodeToString(authorizedCipher.getIV(), Base64.NO_WRAP) + ":"
                + Base64.encodeToString(ciphertext, Base64.NO_WRAP);
        if (!prefs.edit().putString(ENTRY, record).commit()) {
            forget();
            throw new IllegalStateException("Encrypted storage could not be saved");
        }
    }

    private String[] record() {
        String raw = prefs.getString(ENTRY, "");
        String[] parts = raw.split(":", -1);
        if (parts.length != 3 || !parts[0].equals("v2")) {
            throw new IllegalStateException("Re-pair the device to enable biometric protection");
        }
        return parts;
    }

    Cipher prepareDecrypt() throws Exception {
        String[] parts = record();
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(false),
                new GCMParameterSpec(128, Base64.decode(parts[1], Base64.NO_WRAP)));
        return cipher;
    }

    JSONObject load(Cipher authorizedCipher) throws Exception {
        authorizedCipher.updateAAD(AAD);
        return new JSONObject(new String(authorizedCipher.doFinal(Base64.decode(record()[2], Base64.NO_WRAP)),
                StandardCharsets.UTF_8));
    }

    void forget() throws Exception {
        KeyStore store = keyStore();
        store.deleteEntry(ALIAS);
        store.deleteEntry(OLD_ALIAS);
        if (!prefs.edit().remove(ENTRY).commit()) {
            throw new IllegalStateException("Could not remove encrypted record");
        }
    }
}
