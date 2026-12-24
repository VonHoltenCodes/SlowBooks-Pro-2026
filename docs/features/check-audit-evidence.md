# Photographed checks and retained audit evidence

This branch is based on release-candidate. It does not require the unmerged
camera-entry work or native-agent PR #1766, and uses their existing attachment
entity types when they are available.

## Reconcile a photographed check

1. Record the outgoing check with its actual bank account, amount, reference,
   date and payee. Attach the photograph to the expense, bank entry or vendor
   payment. The photo-capture branch supplies the mobile camera controls;
   the ordinary attachment picker also works.
2. Import a statement into the same linked bank account. The existing bank
   matcher finds exact, same-side ledger amounts, excluding voids, already
   matched lines and completed reconciliations.
3. For photographed records, an exact nonempty check reference, issue date
   not later than clearance (up to 90 days), and no conflicting named payee
   are required. A generic bank description such as CHECK is treated as unknown.
   A single eligible exact-reference posting can be linked automatically.
   No journal is created. Missing/conflicting details or multiple exact
   references remain in To Review. The default 30-day candidate lookup also
   surfaces photographed outgoing records up to 90 days old, including
   for the native agent. The Match dialog shows candidate photos
   and an evidence score (40 account/amount, 30 reference, 10 elapsed window,
   20 exact payee). This is an explainable heuristic, not a probability.
4. A human can select an existing candidate after inspecting it. The Add
   and bulk Add paths refuse a photographed exact-reference candidate or
   a previously cleared photographed check with the same reference and
   amount in the 90-day window. Review or exclude duplicate statement rows.
5. The register's Evidence button displays original record photos alongside
   additional check photos, including cleared bank images. The PR also accepts manually
   uploaded check photos with the same entity type, so the UI does not assert
   that every additional image came from the bank. When PR #1766 is installed, its `check_image`
   attachments already live on the posted transaction; no second posting
   or copying of photos is needed. APIs:
   - GET /api/banking/transactions/{statement_id}/check-evidence
   - GET /api/banking/entries/{transaction_id}/check-evidence

Bank matching uses trusted *record fields*, not image recognition. An original
record photo could be a receipt rather than a check; no signature, MICR,
check image similarity or handwritten amount is authenticated. The original
photo must already be attached to the correct posting. Grouped deposits,
incoming checks and check OCR are out of scope. #1766's agent approval
policy remains separate; its proposed matches can use the bank candidates
endpoint, and the shared Add guard applies when its normal posting service
runs. It must be merged before its upload endpoints are available.

## Photo retention

New financial image attachments create a permanent provenance row in the same
company database transaction. The existing stored file holds the exact original
bytes and SHA-256; a foreign key prevents removal of the referenced file. The
provenance records attachment and source ids, filename, size, actor, original
upload time and provenance recording time. Removing an active attachment
leaves these bytes and metadata in place and records the removal actor and
time in the existing audit log. Legacy local photos are retained when removed
with unknown original actor; legacy shared-folder/missing photos are excluded.
Pending unsaved forms are not retained until attached. Employee documents and
non-image attachments retain their existing deletion policy.

A signed-in administrator can view/download the archive from the register
(Retained audit photos) or GET /api/attachments/retained?after=0 (100 per page)
and GET /api/attachments/retained/{id}/download. Tokens cannot access the
archive; the active company connection determines all queries. The download
recomputes SHA-256 and verifies byte length. There is no application endpoint
to purge or alter retained evidence. Migration downgrade is refused when
retained rows exist.

This is application-level immutable retention, not certified WORM storage.
A database administrator, destructive company reset, restore of an older
backup or physical disk loss may still remove or modify the data. Use
controlled external backups and storage policies for legal retention.
No configurable expiry/purge is implemented; retaining images increases
database/backup size. Existing images are not bulk backfilled. Attachment MIME
labels in the existing generic uploader are not verified OCR or proof of a
check. Device-camera QA belongs to the separate camera capture branch.
