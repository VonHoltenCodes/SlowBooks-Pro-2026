# Community tools

Scripts, programs and apps written and published by people who use SlowBooks
Pro. Each one lives with its author, in the author's own repository or on a
store page, and is kept up by its author.

**These are not part of SlowBooks Pro.** They are not written, tested or
supported by the project, and a listing here is not an endorsement. Read what
a tool does before you run it, try it on a copy of your books first, and take
questions about it to its author.

## The list

| Tool | What it does | By | Last checked with |
|---|---|---|---|
| [slowbooks-tax-forms](https://github.com/BonPetiteApps/slowbooks-tax-forms) | Transfers SlowBooks Pro's figures onto the IRS's own forms, for you to check, sign and file: 941, 940 and 8825. Also fills-in W-2s and 1099s (NEC and MISC): the file to upload to the SSA or the IRS, and Employee or Vendor copies. Takes a **Read-only tax preparation** token | Bon Petite Apps ([@mseanbonner](https://github.com/mseanbonner)) | 2.34.0 |

Building one? [API packs](api-packs.md) lists the operations a tax preparer's
program, a payroll service's program, a receipt-capture program, a job cost
reporting program, a certified payroll filing program, an estimating program, a
progress billing program, a field time program, a subcontractor compliance
program or a route sales app needs, and the token each takes. An administrator can limit a token to one pack. A tool
that fills in tax forms and posts nothing takes **Read-only tax preparation**.
A [developer sandbox](sandbox.md) is a made-up company to build and test
against, with the figures your tool should arrive at.

## Getting a tool listed

Open a pull request that adds a row to the list above: the tool's name linked
to its repository, its home page or its store page, one line on what it does,
who keeps it up, and the SlowBooks Pro version it was last checked with. An
author who does not use GitHub can send the same four things by email to
support@slowbookspro.com. A tool is listed when:

- **It works from outside the app.** It signs in with an API token (Settings →
  Users and security → API Tokens, with only the access it needs) or reads the
  app's export files and writes its import files. It does not reach into the app's own code or
  its database.
- **Its README or public support page says what it does.** What it reads,
  what it writes, what it does not do, and how to run it or set it up.
- **Its examples use made-up data.** No one's real books, names or account
  numbers, in examples or in tests.
- **A company's own details are settings.** Account names, classes, discounts
  and the like go in a settings file the user writes, with a made-up example
  beside it, or in a settings screen the user fills in. They are not fixed in
  the code, so another business can use the tool as it comes.

The license is the author's choice, and a tool's source need not be public:
an app sold or given away in an app store can be listed on the same four rules.

A tool that stops working with the current release and is not fixed is taken
off the list. Its author can put it back with a pull request once it works
again.

## Saying a tool works with SlowBooks Pro

A tool that works with SlowBooks Pro is welcome to say so, in its README, on
its store page or on its website, listed here or not. Three rules:

- **Use the full name.** "Works with SlowBooks Pro" or "SlowBooks Pro
  compatible". Not "SlowBooks" alone, and not a name for the tool that could
  be taken for the product's own.
- **Say what is true and no more.** Not "official", "certified", "approved" or
  "partner", and not the turtle logo in the tool's own name, icon or
  branding. The name says which program the tool works with; it does not say
  the project made it or stands behind it.
- **Say whose it is.** One line where a user will see it: who makes the tool,
  and that it is not part of SlowBooks Pro.

A tool that stops working with the current release should stop saying it
works.

## When an idea belongs in SlowBooks Pro itself

Some tools turn out to be something every user would want. Open an issue or a
pull request for it: see [CONTRIBUTING.md](../CONTRIBUTING.md).
