# Accessibility

SlowBooks Pro is built to be usable by everyone, including people who rely
on screen readers, keyboards, or high-contrast displays. We **strive to
conform to WCAG 2.1 Level AA**. We do not claim compliance — no certifying
body issues one — but we test against it, fix what we find, and treat a
barrier as a bug.

![The Company Snapshot split down the middle: the light theme on the left, the dark theme on the right, with the same figures and the same A/R aging color key in both](../screenshots/a11y-split.png)

*The same screen in both themes. Switch with the theme button in the toolbar,
or Alt+D.*

## What is in place (v2.31)

### Contrast, in both themes

- Text meets **WCAG AA contrast** (4.5:1, or 3:1 for large text: 24px, or
  18.66px bold) in the light and the dark theme everywhere it is drawn: every
  page and dialog, the sign-in and setup screens, pop-up messages and the
  PDF window. Semi-transparent text is measured as it is painted. (v2.18.0)
- Chart lines, bars and color keys meet **3:1** (WCAG 1.4.11), so the A/R
  aging colors can be told apart in both themes. (v2.18.0)
- **How it's checked:** `tests/test_theme_contrast.py`,
  `tests/test_dialog_contrast.py` and `tests/test_css_hidden_and_contrast.py`
  open every page, notice and dialog in Chromium in both themes and measure
  the colors actually painted. They run with the suite before each release
  (they skip where playwright's Chromium isn't installed), and the macOS
  release gate carries its own contrast rules.

### Screen readers and keyboards

- **The pickers search as you type** (v2.19.0): each is a WAI-ARIA 1.2
  combobox, so a screen reader hears its name, how many names match as you
  type, and the highlighted one. The arrow keys move through the list, Enter
  or Tab takes a name, and Escape backs out.
- **Every form field has a name a screen reader can say** (v2.18.2, #198):
  a form's label is tied to its field (clicking the label puts the cursor in
  the field), a required field is read as required rather than as "star",
  a field in a grid of inputs is named from its column and row ("Jan, 6500
  Rent or Lease"), a checkbox that starts a row says what ticking it
  does ("Pay invoice 1001"), and a field with only a placeholder, like a
  search box, takes it as its name (VoiceOver reads it that way too). Fields with the same label in different parts
  of a screen sit in groups named after their headings (Billing Address,
  Shipping Address). `tests/test_field_names.py` sweeps every page and
  dialog, a nonprofit's included, for a field without a name (2.18.1 had
  about 1,100) and for two fields a screen reader couldn't tell apart.
- **Every PDF the app generates is tagged (PDF/UA-1)** and declares its
  language and title — invoices, statements, estimates, pay stubs, W-2s,
  1099s, Forms 940/941, checks, reports — so screen readers receive
  headings, tables and reading order rather than a flat image of text.
- **Dialogs are real dialogs:** focus moves into them, Tab and Shift+Tab stay
  inside, Escape closes them, and focus returns to the control that opened
  them. Tab reaches every control, buttons and links included, on every
  browser and whatever the Mac's "keyboard navigation" setting: the dialog
  moves focus itself, in the order the browser would (v2.22.0). On a page,
  outside a dialog, the Mac's setting applies: with Keyboard navigation off,
  as macOS ships, plain Tab moves between text fields and lists only, and
  Option+Tab — or Keyboard navigation turned on in System Settings →
  Keyboard — reaches links and buttons too. Escape in
  a date field leaves the field (after closing its calendar); the next
  Escape closes the dialog, so an unsaved form is not lost to one key
  (v2.22.0). No dialog opens with focus on Void or Delete: one whose first
  control is destructive takes focus itself, and reads its title (v2.22.0).
- **A dialog moves without a mouse** (v2.34.0, #1835): its title bar can be
  dragged and its edges pulled, and the move button in the title bar does the
  same with the arrow keys. **Fill window** beside it makes the dialog as
  large as the window, and puts it back. Focus stays on the button.
- **The keyboard's place is visible** (v2.22.0): every link, button,
  checkbox and radio, and whatever else the keyboard reaches, draws a gold
  ring when it takes focus from the keyboard, in both themes, so Tab can be
  followed through a report's rows as well as its buttons. The gold has a
  halo of the theme's own ground on both its sides (white in the light
  theme, the page's dark in the dark), so it stands 3:1 against what it
  meets wherever it is — the toolbar's gray, a dialog's blue title bar, the
  lines and the table header around a link in running text — measured as
  the browser paints it (`tests/test_browser_keyboard.py`); on
  the toolbar the light theme's gold is a deeper one, which clears the
  bar's gray by itself too.
  A mouse click on a button or a link draws none.
  A field keeps its own focus style (the blue border and pale ground), and
  a dialog that takes focus itself is not outlined. The skip link, Tab's
  first stop, moves focus to the page's content and leaves the page where
  it is. Since v2.31.8 it is a small arrow button at the start of the top
  bar, named "Skip to main content" with a tooltip saying so, and it draws
  the same ring as the bar's other buttons; it no longer shows as a large
  box over the menu button, the wordmark and Back.
- **Back, within the app** (v2.22.0): the toolbar's bordered gold
  **← Back** button goes back through the app's history, and is lit only
  while an app page is behind (muted and borderless otherwise, so the two
  states cannot be mistaken). The desktop app's window has no Back of its
  own, and some hops (a report's row to a customer's page, a class's page
  to its P&L) have no "Back to …" button; this covers them all. The
  Report Center's cards are links: Tab reaches each, Enter (or Space)
  opens its report, and Back returns to the Report Center with focus on
  the card.

- **A list row is selected and opened from the keyboard** (v2.33.0,
  #1317): a double-click on a row opens it, and the keyboard has its own
  way to the same place. Each list that selects rows has one Tab stop among
  them (a roving tabindex): its selected row, or its first row while none
  is. Tab reaches it, and it draws the keyboard's gold ring; the Up and Down
  arrows move the selection and the stop to the row above or below, Home
  and End to the first and the last, and Enter opens the row, as its View
  or Edit button does. Tab from the row goes on into that row's own buttons
  and then on through the list as before, so the rows add one stop to a
  list, not one a row. A screen reader names the row by its cells. Every
  row that opens also has a View or Edit button (Vendor Credits' and Credit
  Card Charges' rows had neither, and have View now; a Collections row opens
  by its invoice number's link), which Enter or Space presses. A click on a
  row selects it and leaves the focus where the click put it, so Tab after
  the click goes on from the point clicked (2.22.0); Enter then opens the
  row clicked, and an arrow, Home or End gives the row it chooses the focus.
  A list's selected row keeps a gold line over and under it while the focus
  is elsewhere, apart from the row under the pointer. In Windows High
  Contrast (forced colors, which WebView2 honors) no shadow is drawn: the
  selected row's cells are outlined dashed and the focused row's solid, in
  the system's highlight color. Lists whose rows open on one click (Customers, Vendors, Jobs,
  Job Costs, In-Kind gifts, Classes) are as they were.

- **Notifications** ("Invoice saved") announce through a polite live region.
- **Sortable lists say how they are sorted** (v2.31.1): a column heading that
  sorts a list (the Invoices list, among others) is a button, and the sort is
  announced (`aria-sort`).
- **Text size** (v2.31.8): Settings → Preferences → My Preferences → Text size
  makes the
  text 100%, 115%, 125% or 150% of its usual size, in a browser and in the
  desktop app alike. It is kept on that computer, for every company and
  sign-in, and is there from the first moment a page shows, the sign-in
  screen included. At every size the sidebar scrolls inside itself, the
  bottom bar stays in the window, a dialog keeps its title and its buttons
  in view while the form scrolls between them, and wide tables scroll
  sideways in their own box; printing and PDFs are never enlarged. The top
  bar fits the window at every size, down to the desktop app's smallest
  window (900 x 600) and a 700-pixel browser window: as room runs out it
  puts away the clock, then the quick-entry buttons, then moves the
  signed-in name, About, Contact support, Home and Reports into a More
  button that lists them, so Sign Out is always in view and the page never
  scrolls sideways. A long signed-in name ends in "…", and its whole self
  is in its tooltip. Settings puts its list of groups above the form on a
  narrow page, measured at the text size, so the list, the fields and Save
  Settings share the window. In the
  desktop app Ctrl and + or −, Ctrl+0 to go back to 100%, and Ctrl and the
  mouse wheel (⌘ on a Mac) step through the same four sizes. A window zoom
  set in an earlier version was carried over to the nearest size, and to
  the larger of two when it sat exactly between them, so nobody's text got
  smaller with the update.
- **A sound when a transaction posts**, optional and per sign-in (v2.29.1):
  Settings → Preferences → Sounds. Off by default.
- **Enter moves between fields** on request (v2.29.1): Settings → Preferences → My
  Preferences, for people used to the way desktop bookkeeping software has
  always done it.
- **The top bar names its shortcuts** (v2.31.1): Home (Alt+H) and the rest
  read their keys to a screen reader and on hover.
- **A long problem list is one Tab stop** (v2.31.2): the QuickBooks import's
  list of problems to tick is walked with the arrow keys, and the keyboard's
  ring follows, on Windows and on a Mac.
- **Company Settings is a list of groups** (v2.31.8): the list down the left
  is a tab list, one Tab stop. The arrow keys move along it, Enter or Space
  opens a group and puts the focus on its first heading, and the panel is
  named by the group showing. A group with unsaved changes says so after its
  name. *Find a setting*, above the list, finds a setting by its heading or
  its field's name in every group, since one group at a time leaves the
  browser's own Find nothing to search.
- **Every data table declares its column headers** (`scope="col"`).
- **Icon-only buttons** (remove a line, delete an attachment, close a dialog)
  carry accessible names.
- **State is never conveyed by color alone:** an invoice reads Paid, Draft or
  Sent; a reconciliation reads "Balanced" or "Out of balance".
- **Landmarks and skip links where the forms are long** (v2.22.2): the
  invoice, bill and journal-entry forms are form landmarks named by the
  dialog's title, and each opens with "Skip to the line items" ("Skip to
  the lines" on the journal form) as its first stop — a screen reader hears it first, Shift+Tab from the first
  field reaches it, and it lands the keyboard on the first line's first
  box with the ring showing — so the lines are one press away, not forty
  tabs past the address block. The dialog still opens on its first
  field, never on Void or Delete. The chart of accounts is a navigation
  landmark (its names open the registers) with "Skip to the account
  filter" as its first stop.
- **Every bar, slice and point carries its figure** (v2.22.2): on the
  dashboard's and Analytics' charts the amount is written on or beside the
  mark — past a bar's end (inside it when the chart has no room), in a
  slice (one under 4% is too thin to hold it), above a line's point — so
  the color is not the only way from a mark to its amount. A label that
  would land on another is left off; the table under each chart has every
  figure. The dashboard's aging bar and monthly revenue bars say theirs too.

![The New Invoice dialog with keyboard focus in the Date field](../screenshots/a11y-dialog.png)

*New Invoice: focus is inside the dialog and moves from field to field with
Tab.*

### Keyboard shortcuts

| Keys | Does |
|---|---|
| Alt+← (⌘[ on a Mac) | Back, within the app |
| Alt+N | New invoice |
| Alt+P | Receive payment |
| Alt+B | Enter a bill (v2.22.2) |
| Alt+E | Enter an expense (v2.22.2) |
| Alt+Q | Quick Entry |
| Alt+H | Dashboard |
| Alt+D | Toggle dark mode |
| `[` outside a field | Hide or show the sidebar (v2.31.5) |
| Ctrl+K (⌘K on a Mac), or `/` outside a field | Search |
| Ctrl+F (⌘F on a Mac), in the desktop app (in a browser Ctrl+F stays the browser's find in page) | Find on this screen (#1092) |
| Enter / Shift+Enter, Ctrl+G (⌘G) or F3 / Shift+F3, with Find open | Next / previous match |
| Enter, on a selected list row (v2.33.0) | Open the row, as its View or Edit button does |
| ↑ / ↓, on a selected list row (v2.33.0) | Select the row above / below |
| Home / End, on a selected list row (v2.33.0) | Select the list's first / last row |
| Ctrl+S (⌘S on a Mac) | Save the open form |
| Ctrl+Enter (⌘Return on a Mac) | Save the form you are in, from any field, through its main button (v2.33.0, #1316), on Record Payment and Enter Credit Card Charge too (it was their Save & New until v2.33.0). In a type-ahead picker with its list open it takes the highlighted name first; words that match no name save nothing |
| Ctrl+Enter (⌘Return on a Mac), on a Quick Entry screen | Save & Next |
| Enter, in a form field | Never saves a record: on a form whose main button reads Save and its thing it stays in the field, or moves to the next one with *Enter key moves between fields* on, and from the last field to the Save button, where Enter presses it. A notes box takes a new line, so on a form that ends in one (New Invoice, Enter Bill, Enter Credit Card Charge, New Customer) Tab goes on to Save; a focused button is pressed. A form whose main button says something else (Pay Selected Bills, Generate PDF, Begin Reconciliation, a password or passphrase prompt) is sent by Enter |
| Alt+Enter (⌥Return on a Mac), on a document's line | Insert a blank line below that line, the keyboard on its first field (v2.33.0, #1411) |
| Alt+Shift+Enter (⌥⇧Return on a Mac), on a document's line | Insert a blank line above that line (v2.33.0, #1411) |
| Alt+Shift+↓ (⌥⇧↓ on a Mac), on a document's line | Move that line down one place, the keyboard staying on the field it was on (#1458) |
| Alt+Shift+↑ (⌥⇧↑ on a Mac), on a document's line | Move that line up one place (#1458) |
| ← ↑ → ↓, on the move button in a dialog's title bar | Move the dialog (v2.34.0, #1835) |
| Shift+← ↑ → ↓, on the same button | Make the dialog narrower, shorter, wider or taller |
| Home, on the same button | Put the dialog back to its usual size and place |
| Escape | Close the dialog (in a date field: leave the field first) |

The insert keys work from any field or button on a line of a document's
line grid (invoices, estimates, sales receipts, credit memos, recurring
invoices, bills, memorized bills, Bill Quick Entry, purchase orders and
vendor credits), and only where that line's insert button could be
pressed: a read-only sign-in has none, and a locked line does nothing. An
open picker list and the amount calculator keep Alt+Enter for themselves.
The move keys (#1458) work on the same lines, only where that line's Move
line up or Move line down button could be pressed (nothing at the top or
the bottom); an open picker list closes first. They take Shift so that
Alt+↓ and Alt+↑ stay the type-ahead picker's own keys, which open and
close its list on a line's Item or Account box. The keyboard stays on the
field it was on, which moves with its line and is named by its new place
("Description, line 2"), so a screen reader reads the new place as the
keyboard lands on it, as it reads an inserted line's first field. The move
buttons name their keys in their tooltip and `aria-keyshortcuts`. A bill
carried over from QuickBooks Online as an open balance keeps its lines as
they came, so its Edit form shows them locked, with no insert, move or
remove controls, and says why.
A long line description is shown whole under its box while the box has
the keyboard; that copy is hidden from a screen reader, which reads the
box's whole value already (v2.33.0, #1411).

On a Mac the Alt key is Option; the letter shortcuts go by the key, not
the character Option types, so Option-D toggles the theme even though it
types "∂" (v2.22.0). While you are typing in a field — a box, a notes
area, a list — no Alt letter is a shortcut, on any computer; and over a
form you are filling in, Alt+N, P, Q, B, E and H do nothing from any of its
controls (Save, the ×, a button, a link), so a half-typed bill stays
until you save or close it — Alt+D, the theme, still works there
(v2.22.0). Over a report or a customer's page, and from any page, the
six work as the table says. Ctrl+K (⌘K) finds from anywhere, the search
box included. The toolbar button each one stands for carries the
shortcut: the hover reads "Enter Bill (Alt+B)" — "(⌥B)" on a Mac — and
a screen reader hears it (v2.22.2).

Find on this screen (#1092) is a labelled search region. Its box names
its key (`aria-keyshortcuts`), the "3 of 17" count is a polite status a
screen reader reads as it changes, Tab stays among the bar's controls,
and Escape closes the bar alone, focus going back where it was. A match
is marked by a tinted box over its text and a field that matches by an
outline, the current one stronger in both themes; the page's own text
and colors are left as they are.

## What we know is still open

- Keyboard ordering is offered everywhere a mouse drag exists: document
  lines have **Move line up**, **Move line down**, **Insert line above**
  and **Insert line below** beside the drag handle (v2.31.0; above, and
  the Alt+Enter and Alt+Shift+Enter keys, since v2.33.0, #1411; the
  Alt+Shift+↑ and Alt+Shift+↓ move keys since #1458), and the
  dashboard's cards use arrow buttons. The insert buttons are named by
  their line ("Insert line above, line 3") and their glyphs (a plus and
  an arrow) are hidden from a screen reader, which reads the name.

## Tell us

If something in SlowBooks Pro is hard or impossible for you to use, open
an issue at https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/issues or
email support@slowbookspro.com and say which screen and which assistive
technology. Barriers are triaged as bugs.

The same statement, with more screenshots, is on the website:
https://www.slowbookspro.com/accessibility/
