# Sign in with Google for Outgoing Email

Microsoft is turning SMTP basic authentication (a username and password) off by default for Exchange Online at the end of December 2026, with final removal announced for the second half of 2027 ([Exchange Team blog, January 27, 2026](https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835)), and Outlook.com stopped accepting passwords for SMTP on September 16, 2024 ([Outlook blog, June 11, 2024](https://techcommunity.microsoft.com/blog/outlook/keeping-our-outlook-personal-email-users-safe-reinforcing-our-commitment-to-secu/4164184)). Google Workspace and Gmail accept app passwords today, but signing in with Google avoids keeping a password at all. SlowBooks Pro uses OAuth 2.0 and sends with SMTP XOAUTH2 over STARTTLS on port 587 (`smtp.gmail.com` for Google); it fills in the host, port, Use TLS and username when you connect. This guide is for a personal Gmail or a Google Workspace account; for Microsoft 365 or Outlook.com see [setup-email-microsoft.md](setup-email-microsoft.md).

---

## Prerequisites

- A Google account: personal Gmail, or a Google Workspace account (your own domain)
- Access to Google Cloud Console (free — you make your own OAuth client; no review is needed for a Workspace Internal app)
- SlowBooks Pro running and accessible, and you are signed in as an administrator
- The address you send from (the From address), e.g. `invoices@example.com`

---

## Step 1: Open the email settings and type your address

1. Open **Settings → Email (SMTP)** — an administrator's setting; other roles see only which method is in use (**Password** is the default and is unchanged)
2. The wizard first asks "What address do you send email from?" and suggests a method from the address's domain:
   - `gmail.com` or `googlemail.com` is a personal Gmail: it recommends the password method with an app password (the next section)
   - `outlook.com`, `hotmail.com`, a listed `hotmail.` country domain such as `hotmail.co.uk`, `live.com` or `msn.com` is Microsoft: it points you at [setup-email-microsoft.md](setup-email-microsoft.md)
   - any other domain: the server looks up the domain's MX records over DNS-over-HTTPS (Cloudflare's JSON API at <https://cloudflare-dns.com/dns-query>) with a 4-second timeout. An MX at `google.com` or `googlemail.com` is Google Workspace and recommends **Sign in with Google**; an MX at `*.mail.protection.outlook.com` is Microsoft 365 and recommends **Sign in with Microsoft**; anything else, or a failed lookup, recommends the password method, with Google and Microsoft still offered by hand
3. Only the domain (the part after `@`) leaves your browser; the SlowBooks Pro server sends only that domain to Cloudflare. The browser splits the typed address and sends the domain alone to the administrator-only route `GET /api/settings/email-oauth/detect?domain=…`, never the full address; the lookup runs on the SlowBooks Pro server, limited to 30 lookups a minute and cached for an hour per domain
4. The suggestion is always shown with a **Not right? Choose another** link, so you can pick the method yourself
5. The steps are numbered and link to the exact Google Cloud page, and every value has a **Copy** button so you can paste it there

## Personal Gmail: use an app password

If your address is a personal Gmail, the wizard recommends the password method with an app password:

1. The wizard fills in `smtp.gmail.com`, port 587, **Use TLS** Yes (STARTTLS) and the username
2. Turn on 2-Step Verification for the Google account, then create an app password at <https://myaccount.google.com/apppasswords> (the wizard has a button for it)
3. Paste the app password into **Password** and press **Save Settings**

"Sign in with Google instead" is offered as a link if you would rather not use a password. Google Workspace domains still default to **Sign in with Google**.

## Step 2: Create the project and its sign-in screen

1. In Google Cloud Console, create the project and its sign-in screen (free): project name **SlowBooks Mail**, app name **SlowBooks Pro**
2. Choose the audience: **Internal** for a Google Workspace account — no review, and tokens don't expire on a schedule; **External** for a personal Gmail, then **Publish app** — you will see Google's "unverified app" notice because it is your own app; choose **Advanced**, then **Continue**

If you leave a personal app in Testing, Google ends the sign-in after 7 days. Changing your Google password, or 6 months without use, also ends it (the weekly refresh below prevents the 6-month case).

## Step 3: Allow Gmail and create the key

1. Allow the scope `https://mail.google.com/` — the only Google scope that allows SMTP — and the flow uses PKCE
2. Create a **Desktop app** client named **SlowBooks Pro**, then download its JSON file (`client_secret_....json`)
3. Drop the file on the wizard, or press **Choose the file**: the browser reads `installed.client_id` and `installed.client_secret` from it, and only those two values are sent to SlowBooks Pro's own settings API — the file itself is never uploaded
4. A **Web application** key is refused with a plain message ("That key is for a Web application."). You can still paste the ID and secret by hand ("Or paste them by hand") — the wizard checks them live as you type (a Google client ID ends in `.apps.googleusercontent.com`; the secret usually starts with `GOCSPX-`)

## Step 4: Sign in and paste the address

1. Press the wizard's start button; Google asks you to allow access
2. After you allow access, Google sends your browser to `http://127.0.0.1:53682/` — nothing runs there, and the page shows "This site can't be reached". That is expected
3. Copy that whole address from the browser's address bar and paste it into SlowBooks Pro. SlowBooks Pro never opens or fetches that address
4. The wizard finishes the sign-in and shows a **Connected** card with the account and **Disconnect**

## Step 5: Send a test email

Press **Send test email** at the end of the wizard. It sends to the address you name (e.g. `you@example.com`) through `smtp.gmail.com:587` with STARTTLS. If it fails, the wizard says why in a plain sentence.

## The weekly refresh

Once a day the server checks companies already open and refreshes a sign-in that hasn't been refreshed in 7 days, so it doesn't expire while no mail is sent (Microsoft refresh tokens expire after 90 days unused; Google's after 6 months). It never opens or unlocks a company file. `SLOWBOOKS_EMAIL_KEEPALIVE=0` turns it off.

## The API

The wizard uses eight administrator-only operations under
`/api/settings/email-oauth/`: `GET …/status` and `GET …/detect`, and `POST`
to `…/check`, `…/start`, `…/finish`, `…/poll`, `…/cancel` and `…/disconnect`
(8 operations on 8 paths). There is no new unauthenticated route, and nothing
listens on a port.

## Troubleshooting

Each message below is SlowBooks Pro's own sentence; none shows a token or the
provider's raw reply.

- "The sign-in with Google has expired or was withdrawn, so nothing was sent. An administrator opens Settings, Email and presses Sign in again." — the sign-in ended: you changed your Google password, 6 months passed without use, or a personal app left in Testing ends after 7 days. Press **Sign in again**.
- "Google did not accept the client ID or secret saved under Settings, Email. Check them against the setup steps, then sign in again." — re-copy the client ID and secret from the Google Cloud client's page; the live checks say which value does not fit.
- "SlowBooks Pro could not reach Google's sign-in server. Check this computer's internet connection and try again; nothing was sent." — a network problem between this computer and Google; check the connection and try again.
- "The sign-in was cancelled at Google, so nothing changed. Start again when you are ready." — the sign-in was cancelled; nothing changed, so start again when you are ready.
- "That is not the address Google showed. After you press Continue at Google, copy the whole address from the browser's address bar (it starts with http://127.0.0.1) and paste it here." — paste the whole address from the address bar, not part of it.
- "That address is from an earlier sign-in. Press Start again and paste the new address." — the address is from a sign-in you did not finish; press **Start** again and paste the new address.
- Google shows an "unverified app" notice at sign-in — it is your own app: choose **Advanced**, then **Continue**.
- The sign-in ends after 7 days — the personal app is still in Testing: choose **Publish app** (Step 2).
- "That key is for a Web application." — you dropped a Web application key file; the wizard needs a **Desktop app** client (Step 3). Create one, or paste the ID and secret by hand ("Or paste them by hand").

## Security

The refresh token, the Google client secret, and a sign-in in progress are stored encrypted in the company file with the same Fernet encryption as the SMTP password (`ENCRYPTED_SETTINGS_KEYS`), shown as `********` to the API, and left out of an accountant's copy like the other secrets. Access tokens (one hour) are kept only in memory, never on disk or in logs. Error messages are SlowBooks Pro's own sentences and never show a token or the provider's raw reply.

All sign-in routes are under `/api/settings/email-oauth/` and are administrator-only; there is no new unauthenticated route and nothing listens on a port. A Save of the Settings page cannot write the token or switch the method to Google or Microsoft (only a finished sign-in can); it can switch back to Password.

Anyone who can read the company file AND its encryption key could send mail as the account — the same as the SMTP password today. The scope `https://mail.google.com/` also allows reading Gmail, which SlowBooks Pro never does, so a Google Workspace admin may prefer a dedicated sending account. Revoke at any time at <https://myaccount.google.com/permissions>.

The OAuth flows are written by hand with httpx (no new dependency); provider quirks were checked against simonrob/email-oauth2-proxy (Apache-2.0); no code was copied.

## Disconnecting

**Disconnect** on the Connected card forgets the token (and asks Google to revoke it) and keeps the client ID, tenant and secret for next time. Backups and copies of the company file carry the encrypted sign-in like the SMTP password; each company on a server has its own sign-in.
