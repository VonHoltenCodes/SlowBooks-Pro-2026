# SlowBooks Mobile — secure device pairing (Phase 2)

A native Android **read-only connection and identity prototype**, under the
repository LICENSE. The authoritative books remain on the SlowBooks server.
No relay, cloud sign-in, analytics, WebView, or local books.

## Setup

1. Install the matching SlowBooks server build on a test computer. Serve it
   with a TLS certificate trusted by Android, at a dedicated origin such as
   `https://books.example.com`. On local Wi-Fi or a self-hosted VPN, use
   that same trusted HTTPS name; never expose the plain HTTP development port.
   If using a reverse proxy, configure the server to trust forwarded headers
   only from that proxy, as in [TLS setup](../../docs/server-edition.md).
2. Sign in as the company administrator in the HTTPS browser. Open
   **Settings → Users and security → API Tokens → Manage Android mobile
   devices**. Enter a recognizable device name and create a QR.
3. On Android, open SlowBooks Mobile, scan the QR or paste its JSON payload,
   and check the displayed origin and company. Authorize with a strong
   fingerprint/face biometric. The one-time grant expires after five minutes.
4. Android exchanges it for a new individual read-only API token, verifies
   `/api/whoami`, and encrypts the credential and exact server/company tuple.
5. In **Manage Android mobile devices**, refresh to see pending, expired, active
   and revoked devices. Revoke lost devices there; the existing API Tokens
   page can also revoke the issued token. Forgetting locally is not server
   revocation. If enrollment fails after exchange, revoke the device and make
   another QR; the app never retries a consumed code automatically.

Phase 1 manually entered tokens are not accepted for new enrollment in Phase 2:
revoke the old token and forget the old connection before re-pairing. This avoids
silently retaining a key that was not biometric-bound. Devices without a strong
enrolled biometric cannot pair. A changed biometric enrollment may invalidate the
key, in which case revoke and re-pair.

## Security contract

- Admin grant creation, listing and revoke are behind existing authenticated
  admin-session, role and company checks. The single public exchange endpoint
  accepts only a high-entropy, SHA-256-hashed, five-minute capability, via HTTPS
  and JSON body (never a URL query). It refuses cookies and bearer credentials,
  is rate-limited, and binds the grant to company filename, HTTPS origin,
  creator's active administrator role and restore mark. SQLite write locking
  and PostgreSQL row locking cover consumption and token issuance in one
  transaction. Cancel/revoke is irreversible. Restoration invalidates prior
  mobile grants and tokens using the existing restore mark.
- New tokens are read-only, all optional grants off, and ordinary token lookup
  additionally checks the linked mobile registry. The API token management
  route refuses additional grants for a paired device. Existing unrelated
  API tokens retain their previous rules.
- Android uses platform TLS and hostname verification, never follows redirects
  or uses cleartext. It checks exact company response headers and JSON, never
  saves an unverified token, and has no cookie/session login or URL credentials.
- AES-256-GCM key in Android Keystore requires strong biometric authentication
  of the actual cipher for every encrypt/decrypt. Key hardware backing depends
  on the device; enrollment change invalidation and no plaintext fallback.
  Backup disabled; credential inputs disable state saving/autofill; the main
  and QR capture activities suppress screenshots. Camera scans locally.
- Never share screenshots or copied QR payloads: the code is a bearer secret
  until consumed. The QR and full API token are returned once; the server never
  stores raw secrets or includes them in audit snapshots. Use shared rate-limit
  storage for a multi-worker server as documented upstream.
- This does not protect a rooted/compromised device, grant captured before
  redemption, or a compromised HTTPS server. Supported company identifiers
  remain printable ASCII filenames, or empty for a non-file database.

Endpoints: `POST/GET /api/tokens/mobile-pairings`,
`POST /api/tokens/mobile-pairings/{id}/revoke` (admin),
`POST /api/mobile-pairing/exchange` (one-time capability),
`GET /api/whoami` (token). No transaction writes, dashboards, receipt
capture, background sync or automatic server discovery in this phase.

## Build and test

JDK 17, Gradle 8.9, Android SDK platform/build tools 35. From this directory:

```sh
sh tests/run.sh
gradle --no-daemon :app:assembleDebug :app:lintDebug
```

The debug APK is at `app/build/outputs/apk/debug/app-debug.apk`.
The Android Mobile GitHub Actions workflow builds, lints and publishes a
debug APK artifact; never use the debug APK for production distribution.
Libraries: AndroidX Biometric/Fragment (Apache-2.0), ZXing Android Embedded
(Apache-2.0), and server-side python-qrcode (BSD-3-Clause). No external
scanning or biometric service.

Server tests from repository root:

```sh
pytest -q tests/test_mobile_pairing.py tests/test_api_tokens.py
```

Device acceptance checklist (requires emulator/device and disposable server
credentials): scan and paste, cancel biometric, succeed, relaunch and unlock,
change biometric enrollment, wrong company, expired and reused QR, TLS
certificate mismatch, redirect refusal, lost response, revoke and reverify,
forgotten credential, no screenshot/backup leakage. Run on both LAN/VPN and
IPv4/IPv6 HTTPS configurations. Test PostgreSQL separately. These are not
claims of device or production readiness.
