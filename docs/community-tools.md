# Community tools

Scripts and small programs written and published by people who use SlowBooks
Pro. Each one lives in its author's own repository and is kept up by its
author.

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
to its repository, one line on what it does, who keeps it up, and the SlowBooks
Pro version it was last checked with. A tool is listed when:

- **It works from outside the app.** It signs in with an API token (Settings →
  Users and security → API Tokens, with only the access it needs) or reads the
  app's export files and writes its import files. It does not reach into the app's own code or
  its database.
- **Its README says what it does.** What it reads, what it writes, what it
  does not do, and how to run it.
- **Its examples use made-up data.** No one's real books, names or account
  numbers, in examples or in tests.
- **A company's own details are settings.** Account names, classes and the
  like go in a settings file the user writes, with a made-up example beside
  it, not in the code.

The license is the author's choice.

A tool that stops working with the current release and is not fixed is taken
off the list. Its author can put it back with a pull request once it works
again.

## When an idea belongs in SlowBooks Pro itself

Some tools turn out to be something every user would want. Open an issue or a
pull request for it: see [CONTRIBUTING.md](../CONTRIBUTING.md).
