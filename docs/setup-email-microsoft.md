# Sign in with Microsoft for Outgoing Email

Microsoft is turning SMTP basic authentication (a username and password) off by default for Exchange Online at the end of December 2026, with final removal announced for the second half of 2027 ([Exchange Team blog, January 27, 2026](https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835)), and Outlook.com stopped accepting passwords for SMTP on September 16, 2024 ([Outlook blog, June 11, 2024](https://techcommunity.microsoft.com/blog/outlook/keeping-our-outlook-personal-email-users-safe-reinforcing-our-commitment-to-secu/4164184)). Signing in with Microsoft avoids keeping a password at all. SlowBooks Pro uses OAuth 2.0 and sends with SMTP XOAUTH2 over STARTTLS on port 587 (`smtp.office365.com` for Microsoft 365; `smtp-mail.outlook.com` for Outlook.com accounts, i.e. tenant `consumers`); it fills in the host, port, Use TLS and username when you connect. This guide is for a Microsoft 365 work or school account, or an Outlook.com/Hotmail/Live account; for Google see [setup-email-google.md](setup-email-google.md).

---

## Prerequisites

- A Microsoft account: a Microsoft 365 work or school account, or an Outlook.com/Hotmail/Live account
- Access to Microsoft Entra (free — registering an app costs nothing; only needed for your own app, not the built-in one)
- For a Microsoft 365 mailbox: access to the Microsoft 365 admin center (to turn on Authenticated SMTP)
- SlowBooks Pro running and accessible, and you are signed in as an administrator
- The address you send from (the From address), e.g. `invoices@example.com`

---

## Step 1: Open the email settings and type your address

1. Open **Settings → Email (SMTP)** — an administrator's setting; other roles see only which method is in use (**Password** is the default and is unchanged)
2. The wizard first asks "What address do you send email from?" and suggests a method from the address's domain:
   - `outlook.com`, `hotmail.com`, a listed `hotmail.` country domain such as `hotmail.co.uk`, `live.com` or `msn.com` is Microsoft — a personal account, tenant `consumers`
   - any other domain: the server looks up the domain's MX records over DNS-over-HTTPS (Cloudflare's JSON API at <https://cloudflare-dns.com/dns-query>) with a 4-second timeout. An MX at `*.mail.protection.outlook.com` is Microsoft 365 and recommends **Sign in with Microsoft**; an MX at `google.com` or `googlemail.com` is Google Workspace and recommends **Sign in with Google**; anything else, or a failed lookup, recommends the password method, with Google and Microsoft still offered by hand
3. Only the domain (the part after `@`) leaves your browser; the SlowBooks Pro server sends only that domain to Cloudflare. The browser splits the typed address and sends the domain alone to the administrator-only route `GET /api/settings/email-oauth/detect?domain=…`, never the full address; the lookup runs on the SlowBooks Pro server, limited to 30 lookups a minute and cached for an hour per domain
4. The suggestion is always shown with a **Not right? Choose another** link, so you can pick the method yourself
5. The steps are numbered and link to the exact page, and every value has a **Copy** button so you can paste it there

## Step 2 (built-in app): Sign in with the code

When the release carries the project's built-in Microsoft app, setup is one step:

1. Press **Get my sign-in code**
2. Enter the code at <https://microsoft.com/devicelogin> with the mailbox you send from; the page updates by itself
3. The wizard finishes the sign-in and shows a **Connected** card with the account and **Disconnect**

The built-in app's client ID lives in `app/services/email_oauth.py` (`BUILTIN_MS_CLIENT_ID`); it is empty until the maintainer registers the app (see [maintainer-microsoft-app.md](maintainer-microsoft-app.md)), and when no built-in ID is set, the steps below are the only path. Microsoft 365 mailboxes still need Authenticated SMTP on for the mailbox (Step 3). If the organization lets only administrators approve apps, the wizard says so: an administrator opens the Entra admin center, **Enterprise applications**, **SlowBooks Pro**, **Permissions**, **Grant admin consent**. **Use my own Entra app** always leads to the bring-your-own steps below.

## Step 2 (your own app): Register an app in Microsoft Entra

**Use my own Entra app** always leads here, and when the release has no built-in app these steps are the only path:

1. Register an app in Microsoft Entra (free)
2. Turn on **Allow public client flows** — there is no client secret
3. Add the delegated permission **SMTP.Send** from Office 365 Exchange Online
4. Copy the **Application (client) ID** and the **Directory (tenant) ID** and paste them into the wizard — it checks them live as you type

## Step 3: Turn on Authenticated SMTP for the mailbox

Microsoft 365 admin center → **Users** → **Active users** → the user → **Mail** → **Manage email apps** → **Authenticated SMTP**. (Outlook.com accounts: skip this step.) If Authenticated SMTP is off, a send fails with a sentence telling you how to turn it on; it can take up to an hour to apply.

## Step 4: Sign in with the device code

This step is for your own app; with the built-in app you already signed in at Step 2.

1. Press the wizard's start button; SlowBooks Pro shows a code
2. Enter the code at <https://microsoft.com/devicelogin> and sign in; the page updates by itself
3. The tenant is the Directory (tenant) ID from Step 2, or `consumers` for Outlook.com/Hotmail/Live accounts
4. The wizard finishes the sign-in and shows a **Connected** card with the account and **Disconnect**

Outlook.com/Hotmail/Live accounts: the tenant is `consumers` and mail goes
through `smtp-mail.outlook.com`; there is no Authenticated SMTP setting for
them (Step 3 does not apply).

## Step 5: Send a test email

Press **Send test email** at the end of the wizard. It sends to the address you name (e.g. `you@example.com`) through `smtp.office365.com:587` (Microsoft 365) or `smtp-mail.outlook.com:587` (Outlook.com) with STARTTLS. If it fails, the wizard says why in a plain sentence.

## Still on a password with Microsoft?

When the sign-in method is **Password** and the mail server is `smtp.office365.com` or `smtp-mail.outlook.com` — or detection says Microsoft — Settings, Email shows: "Microsoft is turning off password sign-in for Office 365 mail. Switch to Sign in with Microsoft to keep email working." A **Switch** button opens the Microsoft wizard; **Dismiss** hides the warning until you reload the page. A send or test email that Microsoft refuses with a username/password error says the same thing in one sentence.

Existing password setups keep working unchanged: nothing is migrated, and Password stays the default. Nothing changes until you switch.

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

- "The sign-in with Microsoft has expired or was withdrawn, so nothing was sent. An administrator opens Settings, Email and presses Sign in again." — the sign-in ended (a Microsoft refresh token expires after 90 days unused; the weekly refresh prevents this while companies are open). Press **Sign in again**.
- "Microsoft did not accept the client ID or secret saved under Settings, Email. Check them against the setup steps, then sign in again." — check the Application (client) ID on the app's Overview page, and the tenant: the Directory (tenant) ID, or `consumers` for an Outlook.com/Hotmail/Live address; the live checks say which value does not fit.
- "SlowBooks Pro could not reach Microsoft's sign-in server. Check this computer's internet connection and try again; nothing was sent." — a network problem between this computer and Microsoft; check the connection and try again.
- "The sign-in was cancelled at Microsoft, so nothing changed. Start again when you are ready." — the sign-in was cancelled; nothing changed, so start again when you are ready.
- "The sign-in took longer than 10 minutes and its code expired. Press Start again for a new one." (the page also says "The code ran out. Get a new code.") — the device code ran out; press **Start** again for a new one.
- "Microsoft refused the send because Authenticated SMTP is turned off for this mailbox. In the Microsoft 365 admin center open Users, Active users, pick the mailbox, then Mail, Manage email apps, tick Authenticated SMTP and save. It can take up to an hour to apply." — turn it on as in Step 3 and wait up to an hour.
- "Need admin approval." — your organization only lets administrators approve apps: an administrator opens the Entra admin center, **Enterprise applications**, **SlowBooks Pro**, **Permissions**, and presses **Grant admin consent**.

## Security

The refresh token and a sign-in in progress are stored encrypted in the company file with the same Fernet encryption as the SMTP password (`ENCRYPTED_SETTINGS_KEYS`), shown as `********` to the API, and left out of an accountant's copy like the other secrets. Access tokens (one hour) are kept only in memory, never on disk or in logs. Error messages are SlowBooks Pro's own sentences and never show a token or the provider's raw reply.

All sign-in routes are under `/api/settings/email-oauth/` and are administrator-only; there is no new unauthenticated route and nothing listens on a port. A Save of the Settings page cannot write the token or switch the method to Google or Microsoft (only a finished sign-in can); it can switch back to Password.

Anyone who can read the company file AND its encryption key could send mail as the account — the same as the SMTP password today. Microsoft's `SMTP.Send` can only send. Revoke at any time in Entra (Enterprise applications).

The OAuth flows are written by hand with httpx (no new dependency); provider quirks were checked against simonrob/email-oauth2-proxy (Apache-2.0); no code was copied.

## Disconnecting

**Disconnect** on the Connected card forgets the token and keeps the client ID and tenant for next time. Backups and copies of the company file carry the encrypted sign-in like the SMTP password; each company on a server has its own sign-in.

Disconnect makes SlowBooks Pro forget the sign-in. Microsoft has no simple way for an app to withdraw a device-code sign-in, so to cut it off at Microsoft too, remove the app's access under My Apps (myapps.microsoft.com) or, as an administrator, in Microsoft Entra under Enterprise applications.
