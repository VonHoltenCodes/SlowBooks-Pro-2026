package org.slowbooks.mobile;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import javax.net.ssl.HttpsURLConnection;

/** Minimal transport and identity policy shared by the Android app and JVM tests. */
final class Connection {
    static final String COMPANY = "X-SlowBooks-Company";
    static final String SERVED = "X-SlowBooks-Company-Served";
    private static final int MAX_BODY = 64 * 1024;

    // Deliberately support only a dedicated origin, never a user-info, URL
    // credential, arbitrary path, query, or fragment.
    static URI origin(String text) {
        try {
            URI uri = new URI(text);
            if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null
                    || uri.getRawUserInfo() != null || uri.getRawQuery() != null
                    || uri.getRawFragment() != null
                    || !(uri.getRawPath().isEmpty() || uri.getRawPath().equals("/"))
                    || uri.getPort() == 0 || uri.getPort() > 65535
                    || uri.getRawAuthority().endsWith(":")) {
                throw new IllegalArgumentException("Enter a valid HTTPS server origin.");
            }
            return new URI("https", null, uri.getHost(), uri.getPort(), null, null, null);
        } catch (java.net.URISyntaxException | NullPointerException e) {
            throw new IllegalArgumentException("Enter a valid HTTPS server origin.");
        }
    }

    // Current SlowBooks generates 32 random bytes with token_urlsafe(32).
    static void validateToken(String token) {
        if (token == null || !token.matches("sbp_[A-Za-z0-9_-]{43}")) {
            throw new IllegalArgumentException("Enter the complete sbp_ API token.");
        }
    }

    // HTTP header values must be printable single-line characters. Never
    // silently trim, alter or replace the company ID returned by the server.
    static void validateCompany(String company) {
        if (company == null || company.length() > 512
                || !company.matches("[\\x20-\\x7E]*")
                || !company.equals(company.trim())
                || company.contains("/") || company.contains("\\")
                || (!company.isEmpty() && !company.toLowerCase(Locale.ROOT).endsWith(".db"))) {
            throw new IllegalArgumentException("Enter the exact company .db filename or leave it blank.");
        }
    }

    interface Opener {
        HttpsURLConnection open(URI endpoint) throws IOException;
    }

    static final class Reply {
        final String companyHeader;
        final String json;
        Reply(String companyHeader, String json) {
            this.companyHeader = companyHeader;
            this.json = json;
        }
    }

    static final class Failure extends IOException {
        final int status;
        Failure(int status, String message) {
            super(message);
            this.status = status;
        }
    }

    static Reply whoami(URI server, String token, String company) throws IOException {
        return whoami(server, token, company,
                endpoint -> (HttpsURLConnection) endpoint.toURL().openConnection());
    }

    static Reply whoami(URI server, String token, String company, Opener opener) throws IOException {
        validateToken(token);
        return request(server, company, "/api/whoami", token, null, 200, opener);
    }

    static void validatePairingCode(String code) {
        if (code == null || !code.matches("sbpair_[A-Za-z0-9_-]{43}")) {
            throw new IllegalArgumentException("Invalid pairing code.");
        }
    }

    static Reply exchange(URI server, String company, String code) throws IOException {
        return exchange(server, company, code,
                endpoint -> (HttpsURLConnection) endpoint.toURL().openConnection());
    }

    static Reply exchange(URI server, String company, String code, Opener opener) throws IOException {
        validatePairingCode(code);
        validateCompany(company);
        // Company is restricted to printable ASCII without backslashes.
        String json = "{\"company_file\":\"" + company.replace("\"", "\\\"")
                + "\",\"pairing_code\":\"" + code + "\"}";
        Reply reply = request(server, company, "/api/mobile-pairing/exchange", null,
                json.getBytes(StandardCharsets.UTF_8), 201, opener);
        if (!company.equals(reply.companyHeader)) throw new IOException("Company mismatch.");
        return reply;
    }

    private static Reply request(URI server, String company, String path, String token,
            byte[] payload, int expectedStatus, Opener opener) throws IOException {
        server = origin(server.toString());
        validateCompany(company);
        HttpsURLConnection c = opener.open(server.resolve(path));
        try {
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(10_000);
            c.setReadTimeout(10_000);
            c.setUseCaches(false);
            c.setRequestMethod(payload == null ? "GET" : "POST");
            c.setRequestProperty("Accept", "application/json");
            c.setRequestProperty("Cache-Control", "no-store");
            if (token != null) c.setRequestProperty("Authorization", "Bearer " + token);
            if (!company.isEmpty()) c.setRequestProperty(COMPANY, company);
            if (payload != null) {
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json");
                c.setFixedLengthStreamingMode(payload.length);
                try (java.io.OutputStream out = c.getOutputStream()) {
                    out.write(payload);
                }
            }
            int status = c.getResponseCode();
            if (status != expectedStatus) {
                String message;
                if (status == 401 || status == 403) {
                    message = "Token refused. Check its company, role or revocation with an administrator.";
                } else if (status == 421) {
                    message = "Server does not serve the requested company.";
                } else if (status >= 300 && status < 400) {
                    message = "Redirect refused. Use the final HTTPS server address.";
                } else {
                    message = "Server did not verify the connection.";
                }
                // Never display a remote error body that might echo the secret.
                throw new Failure(status, message);
            }
            String type = c.getContentType();
            if (type == null || !"application/json".equalsIgnoreCase(type.split(";", 2)[0].trim())) {
                throw new IOException("Expected a JSON identity response.");
            }
            String served = singleHeader(c.getHeaderFields(), SERVED);
            ByteArrayOutputStream body = new ByteArrayOutputStream();
            try (InputStream in = c.getInputStream()) {
                byte[] buffer = new byte[4096];
                int n;
                while ((n = in.read(buffer)) != -1) {
                    if (body.size() + n > MAX_BODY) throw new IOException("Identity response too large.");
                    body.write(buffer, 0, n);
                }
            }
            String json = StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(body.toByteArray())).toString();
            return new Reply(served, json);
        } finally {
            c.disconnect();
        }
    }

    static String singleHeader(Map<String, List<String>> headers, String name) throws IOException {
        String result = null;
        boolean found = false;
        for (Map.Entry<String, List<String>> entry : headers.entrySet()) {
            if (!name.equalsIgnoreCase(entry.getKey())) continue;
            if (found || entry.getValue() == null || entry.getValue().size() != 1
                    || entry.getValue().get(0) == null) {
                throw new IOException("Ambiguous company response header.");
            }
            found = true;
            result = entry.getValue().get(0);
        }
        if (!found) throw new IOException("Missing company response header.");
        return result;
    }

    // A blank company can discover the server's default only at enrollment,
    // and that resolved company must be shown before the user saves it.
    static void verifyIdentity(String requested, boolean enrollment, String header,
            String companyFile, String role, String label, boolean endsWithMaker) throws IOException {
        validateCompany(requested);
        validateCompany(companyFile);
        if (!companyFile.equals(header)
                || ((!enrollment || !requested.isEmpty()) && !requested.equals(companyFile))) {
            throw new IOException("Company identity mismatch. Connection was not saved.");
        }
        if (!"readonly".equals(role) || label == null || label.trim().isEmpty()
                || label.trim().toLowerCase(Locale.ROOT).startsWith("ai assistant")
                || endsWithMaker) {
            throw new IOException("Use a dedicated ordinary read-only API token.");
        }
    }
}
