# Registering the built-in Microsoft app (maintainers)

When a release carries a built-in Microsoft client ID, Microsoft setup in the wizard is one step for your users: they press **Get my sign-in code**, enter the code at microsoft.com/devicelogin with the mailbox they send from, and they are done — no app registration and no IDs to copy. This page is for you, the maintainer: you register that app once, and every user skips the six-step registration. The client ID is not a secret: a public client has no secret, and the ID ships in the source.

## Before you start

- **Register the app while signed in with a Microsoft Entra work or school account, not a personal Microsoft account** (Outlook.com, Hotmail, Live). An app registered from a personal account can never be publisher verified.
- **The client ID is permanent once a release ships it.** Every copy of that release signs in with it for as long as it is in use, so never delete the registration and never replace it with a new one; change the existing registration instead.

## Steps

Do these once, in the Microsoft Entra admin center (<https://entra.microsoft.com>):

1. Sign in with the work or school account that will own the app (ideally a dedicated tenant for the project).
2. Go to **App registrations** in the left menu (under **Entra ID**; older layouts have it under **Identity** > **Applications**) > **New registration**.
3. Name: **SlowBooks Pro**.
4. Supported account types: **Any Entra ID Tenant + Personal Microsoft accounts** (older layouts spell it out as any organizational directory, multitenant, and personal Microsoft accounts).
5. Redirect URI: platform **Public client/native (mobile & desktop)**, value `https://login.microsoftonline.com/common/oauth2/nativeclient`. Press **Register**.
6. **Authentication** > **Settings**: **Allow public client flows**: on. Save.
7. Add the permissions:
   - **API permissions** > **Add a permission** > Microsoft Graph > Delegated permissions > search for `SMTP` > **SMTP.Send** > **Add permissions**. (Microsoft Graph lists this permission in every directory; "Office 365 Exchange Online" only appears in a directory that has Exchange.)
   - Then **Add a permission** > Microsoft Graph > Delegated permissions > OpenId permissions > `offline_access`, `openid`, `email`, `profile` > **Add permissions**.
   - Leave **Grant admin consent** alone; it only affects your own tenant. Each customer's administrator consents in their tenant if their tenant requires it.
8. **Certificates & secrets**: create nothing. The app has no secret.
9. **Overview**: copy the **Application (client) ID**.
10. Put it in `app/services/email_oauth.py` as `BUILTIN_MS_CLIENT_ID = "<the ID>"` (the marked block near the top) and release.
11. Optional: **Branding & properties** > **Publisher verification** (needs a Microsoft Partner Network ID). A verified publisher shows the project's name instead of "unverified" on the consent screen, and some organizations only allow verified apps.

## What users see

- Microsoft setup is one step: **Get my sign-in code**, then the code is entered at microsoft.com/devicelogin with the mailbox you send from. The step asks what kind of account the mailbox is: **Work or school (Microsoft 365)** signs in through the `organizations` authority, **Personal (Outlook.com, Hotmail or Live)** through `consumers`.
- **Use my own Entra app** always leads to the bring-your-own steps (register an app, allow public client flows, SMTP.Send, Authenticated SMTP, paste the IDs, sign in).
- If the organization lets only administrators approve apps, the wizard says so: an administrator opens the Entra admin center, **Enterprise applications**, **SlowBooks Pro**, **Permissions**, **Grant admin consent**.

## Testing

Set the ID locally, answer **Microsoft (Outlook.com or Microsoft 365)** to "Who hosts your email?", and the wizard shows one step. Empty the ID and it shows the six-step path.