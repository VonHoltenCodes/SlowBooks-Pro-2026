# Give your accountant remote access

Your books are on a computer in your office. Your accountant is somewhere
else and wants to open them in a browser, with a sign-in of their own. This
page sets that up two ways, step by step:

- **Tailscale**, a private connection between their computer and yours;
- **a Cloudflare Tunnel with Cloudflare Access**, a web address that asks
  for their email before it shows anything.

Either way your books stay on your computer, your accountant works in the
live company (nothing to send back and forth), and you can end the access
in a minute.

**What you never do: forward a port on your router to SlowBooks Pro.** The
server speaks plain HTTP. A forwarded port puts its sign-in screen, and
every password typed into it, on the open internet.

## Before you start

Both routes need the same three things on your side.

1. **Server Edition, installed to start with Windows.** Your accountant can
   only reach the books while the server is running, so use the permanent
   install in [server-edition.md](server-edition.md), not the quick trial.
   On the server computer itself, `http://localhost:3001` should show the
   sign-in screen. If it does not, fix that first.
2. **A sign-in for your accountant.** As the administrator, open
   **Settings → Users and security → Users** and choose **Invite your
   accountant**. It makes a sign-in with the **Accountant** role and a
   one-time password, and takes an end date if the work has one. What that
   role can and cannot do is in
   [working-with-your-accountant.md](working-with-your-accountant.md).
   The invitation shows the address *you* are using. Your accountant needs
   the address from this page instead, so send them the username and the
   one-time password from the invitation, and the address from the route
   you choose below.
3. **The server computer left on** while they work, and not asleep.

## Which route

| | Tailscale | Cloudflare Tunnel with Access |
|---|---|---|
| Your accountant needs | The Tailscale app on their computer and a Tailscale account | A browser and their email |
| You need | The Tailscale app on the server computer and a Tailscale account | A Cloudflare account and a domain name whose DNS is at Cloudflare |
| The address they open | `http://` and the server's Tailscale name, port 3001 | `https://` and a name on your domain |
| Who can reach the sign-in screen | Only the person you shared the computer with | Only the email addresses you allow |
| Setup | About ten steps, most of them a click | More steps, in two Cloudflare dashboards |

If you do not own a domain name, use Tailscale. If your accountant cannot
install software on their computer, use Cloudflare.

Both companies have a free plan and paid ones, and their terms are their
own. Tailscale describes its free Personal plan as for non-commercial use.
Cloudflare asks for a payment method when you choose its free Zero Trust
plan and says you are not charged. Read each one's pricing page before you
choose.

## Route 1: Tailscale

Tailscale connects two computers directly and encrypts everything between
them, so the server's plain HTTP never crosses the internet in the clear.
You share one computer, the server, with one person. They can reach that
computer and nothing else on your network.

**On the server computer**

1. Download Tailscale for Windows from `tailscale.com/download/windows` and
   run the installer. A Tailscale icon appears by the clock (it may be in
   the overflow area).
2. Right-click the icon and choose **Log in**. A browser opens. Sign in with
   a Google, Microsoft, Apple or GitHub account; Tailscale has no sign-up by
   email address alone. This account is yours, and it is the one that
   controls who gets in.
3. If the server computer usually sits at the Windows sign-in screen with
   nobody signed in, right-click the icon and turn on **Preferences → Run
   Unattended**, so Tailscale stays connected.

**In Tailscale's admin console, on the web** (`console.tailscale.com/admin/machines`)

4. On the **Machines** page, find the server computer. Open its menu and
   choose **Share**.
5. On the **Share by email** tab, type your accountant's email address and
   choose **Share**. They are sent an invitation link that works once and
   expires after 30 days if it is not used.
6. Click the server computer's name to open its page, and copy its full
   name. It has the form `computer-name.your-tailnet-name.ts.net`. The
   address your accountant opens is that name with `http://` in front and
   `:3001` after:

   ```
   http://computer-name.your-tailnet-name.ts.net:3001
   ```

   The short computer name alone does not work for a shared computer. Its
   Tailscale address, the one that begins with `100.`, works in place of
   the name: `http://100.x.y.z:3001`.

**What your accountant does**

7. Opens the invitation link, signs in to Tailscale with an account of
   their own (any of the same four kinds), and accepts the share. If their
   Tailscale account belongs to their firm, an administrator of that
   account has to accept it.
8. Installs Tailscale on their computer and logs in with that same
   account.
9. Opens the address from step 6 in a browser, picks their username on the
   SlowBooks Pro sign-in screen, types the one-time password you sent, and
   chooses a password of their own.

**Check it yourself first.** Before you send anything, open the address
from step 6 in a browser on the server computer. It should show the same
sign-in screen as `http://localhost:3001`.

**To end the access:** on the **Machines** page, open the server
computer's **Share** dialog, open the menu beside your accountant and
choose **Revoke invite**. They can no longer reach the computer. Letting
them back in takes a new invitation.

## Route 2: a Cloudflare Tunnel with Cloudflare Access

A small Cloudflare program on the server computer connects out to
Cloudflare. Cloudflare gives the server a web address on your domain, with
a real certificate, and Cloudflare Access stands in front of that address:
a visitor types their email, and only an address you allowed is sent a
code. Everyone else sees Cloudflare's page and never reaches SlowBooks Pro.

**Do the steps in this order.** The access rules come first and the tunnel
last. Cloudflare's own guide says why: an address published before Access
covers it is "available to anyone on the Internet".

You need a Cloudflare account, with two-step sign-in turned on, and a
domain name whose DNS is at Cloudflare. In the steps below the domain is
`example.com` and the address you are making is `books.example.com`. Use
your own domain and any first part you like.

**Turn on Zero Trust** (once per Cloudflare account)

1. In the Cloudflare dashboard choose **Zero Trust**. Choose a team name,
   then a plan, and enter the payment details it asks for.

**Add the sign-in by emailed code**

2. Go to **Zero Trust → Integrations → Identity providers**. Under **Your
   identity providers** choose **Add new identity provider**, then
   **One-time PIN**. It is not there until you add it.

**Say who is allowed**

3. Go to **Zero Trust → Access controls → Policies** and choose **Add a
   policy**.
4. Give it a **Policy name**, such as `Accountant`. Set **Action** to
   **Allow**.
5. Under **Rules**, add an **Include** rule with the selector **Emails**
   and your accountant's email address as the value. Add your own address
   as well if you want to test it. Choose **Save**.

   Be exact here. An Include rule of **Everyone**, or of **Login Methods**
   set to One-time PIN, lets in anyone at all with an email address. The
   selector you want is **Emails**, with the addresses typed out.

**Put Access in front of the address**

6. Go to **Zero Trust → Access controls → Applications** and choose
   **Create new application**, then **Self-hosted and private**.
7. Choose **Add public hostname**. Pick your domain in the **Domain** list
   and type `books` as the first part, so the address reads
   `books.example.com`.
8. Under **Access policies**, add the policy from step 5. For the identity
   providers, leave only **One-time PIN** turned on. Set **Session
   Duration** to how long a sign-in at Cloudflare should last before it
   asks again (24 hours unless you change it). Choose **Create**.

**Make the tunnel**

9. Back in the main Cloudflare dashboard, go to **Networking → Tunnels**
   and choose **Create a tunnel**. Type a name, such as `books`, and choose
   **Create Tunnel**.
10. Choose **Windows**. The dashboard shows a command. Copy it, and on the
    server computer run it in a terminal opened with **Run as
    administrator**. It installs Cloudflare's program, `cloudflared`, as a
    Windows service, so it starts with the computer. Treat the command like
    a password: it holds the key to this tunnel.
11. When the dashboard shows the tunnel has connected, choose **Continue**.
    Under **Networking → Tunnels** it is listed with the status
    **Healthy**.

**Point the address at SlowBooks Pro**

12. Select the tunnel. On its **Routes** tab choose **Add route**, then
    **Published application**.
13. Type `books` as the subdomain and pick the same domain as in step 7.
    In **Service URL** type:

    ```
    http://localhost:3001
    ```

    Choose **Add route**.
14. On the **Routes** tab choose **Edit route**, open **Additional
    application settings**, and under **Access settings** turn on
    **Protect with Access**. With it on, the tunnel itself turns away any
    request that did not come through your Access application. Cloudflare's
    page for that setting says what it asks you to fill in. Choose **Save
    changes**.

**Check it before you send it**

15. Open a private browser window and go to `https://books.example.com`.
    You should see Cloudflare's page asking for an email, not SlowBooks
    Pro. Type an address you did not allow: Cloudflare says a code was
    sent, and none arrives. Type one you did allow: the code arrives from
    `noreply@notify.cloudflare.com`, is good for 10 minutes and works once.
    After the code you are at the SlowBooks Pro sign-in screen.

    If SlowBooks Pro's sign-in screen appears with no question from
    Cloudflare first, stop. Delete the route from step 13, and go back over
    steps 6 to 8: the application's address must match the route's address
    exactly.

**What your accountant does**

16. Opens `https://books.example.com`, types their email, chooses **Send
    login code**, and types the code from the email.
17. On the SlowBooks Pro sign-in screen, picks their username, types the
    one-time password you sent, and chooses a password of their own.

So they sign in twice: once to Cloudflare with a code, to be let through,
and once to SlowBooks Pro, where the Accountant role sets what they can do.

**To end the access:** edit the policy from step 5 and take their address
out of it (**Zero Trust → Access controls → Policies → Edit**). To end a
sign-in they already have, go to **Zero Trust → Team & Resources → Users**,
tick their name, and choose **Action → Revoke**.

**What this address is not for.** With Access in front, the address lets
through only the people in your policy. Customer pay links, the employee
portal and a payment provider's webhooks are turned away with everyone
else. This page is about letting one accountant in. A server your
customers must reach belongs on a cloud server behind HTTPS
([cloud-hosting.md](cloud-hosting.md)). A program or an AI assistant that
works the books with an API token is also turned away at this address: it
connects on your own network, as [server-edition.md](server-edition.md)
describes.

## When the work is done

Whichever route you used, end the access in SlowBooks Pro as well. Under
**Settings → Users and security → Users**, an end date on the accountant's
sign-in refuses it from the next day, and you can deactivate the sign-in at
any time. The Users list shows when they last signed in, and the **Audit
Log** shows every entry they posted.

If nobody will need remote access again, remove the door too: revoke the
share in Tailscale, or delete the route and the tunnel in Cloudflare.

## If it does not work

- **Nothing answers on the server computer itself.** Open
  `http://localhost:3001` there. If that fails, the server is not running:
  see "Troubleshooting" in [server-edition.md](server-edition.md). Neither
  route can reach a server that is off.
- **Tailscale: the address works on the server computer and times out for
  your accountant.** Check that Tailscale shows as connected on both
  computers and that they accepted the share with the same account they
  are logged in to Tailscale with. Then check Windows Firewall on the
  server computer. The Server Edition install opens port 3001 only on
  networks Windows marks Private or Domain. In a PowerShell opened as
  administrator:

  ```powershell
  Get-NetConnectionProfile
  ```

  If the entry for Tailscale reads `NetworkCategory : Public`, add a rule
  for that one connection, with the `InterfaceAlias` that the list shows
  for it:

  ```powershell
  New-NetFirewallRule -DisplayName "SlowBooks Pro over Tailscale" -Direction Inbound -Protocol TCP -LocalPort 3001 -InterfaceAlias "Tailscale" -Action Allow
  ```

- **Tailscale: the name is not found.** Use the full name ending in
  `.ts.net`, or the address beginning with `100.`. The short computer name
  does not work for a shared computer.
- **Tailscale: you changed its access controls.** A share follows your own
  access rules. If you have edited them from the default, they must let
  shared users (`autogroup:shared`) reach port 3001 on the server computer.
- **Cloudflare: the tunnel is not Healthy.** Cloudflare's program is not
  running on the server computer, or cannot get out. Check that the service
  it installed is started, and that the network lets the computer reach
  Cloudflare on port 7844.
- **Cloudflare: the code never arrives.** The address typed is not in the
  policy, letter for letter. Cloudflare shows the same "A code has been
  emailed to you" either way. Check the junk folder too.
- **Cloudflare: the page after the code is an error, not the sign-in
  screen.** The route's **Service URL** is wrong, or the server is off. It
  is `http://localhost:3001`, with `http`, not `https`.
- **Cloudflare: after a day, the page stops loading its lists or saving.**
  Cloudflare's own sign-in lasts as long as the Session Duration from
  step 8. When it runs out in the middle of work, reload the page:
  Cloudflare asks for a new code, and SlowBooks Pro carries on.
- **They reach the sign-in screen and their password is refused.** That is
  SlowBooks Pro, not the connection. The one-time password works once; an
  administrator can reset it under **Settings → Users and security →
  Users**. A sign-in past its end date says so, with the date.

## About the labels on this page

The steps in Tailscale's and Cloudflare's own screens were written from
their documentation as it read in December 2026, with the labels printed
there. Both companies rename things. If a label here is not on your
screen, their own guides are the authority: Tailscale's "Share your
machines with other users", and Cloudflare's "Create a tunnel (dashboard)"
and "Publish a self-hosted application to the Internet".
