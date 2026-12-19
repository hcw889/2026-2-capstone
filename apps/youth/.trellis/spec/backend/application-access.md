# Application and officer access

## Job package supplement queue

Keep open, expired and submitted requests in the supplement queue until a
final decision or withdrawal. Count submitted requests as pending review.
Apply `supplement_status` only on this queue, after scope and counts but
before pagination. Validate the visible filtered rows for either export
mode. Export all four queues without this filter for all-status exports.

## Job package supplement withdrawal

Only the requesting city or province role can withdraw an open or expired
request before submission. Check visibility, program, frozen policy and the
review revision. Archive the request with the withdrawal reason, role and time
in the same conditional write that clears the active request. Keep prior
submissions, signatures and first-come order. A stale applicant submission
or competing withdrawal must fail with 409. The owner status exposes only
`supplement_withdrawn: true` for the latest withdrawal and stops showing it
on a new request. Keep archived messages, reasons and file links officer-only.

## Owner and officer credentials

All application versions require the per-application HttpOnly owner cookie for
reads, writes, previews, signatures and uploaded originals. New owner cookies use
the API-wide path; expire the former narrow cookie at creation. Missing legacy
credentials are denied. Unknown private identifiers use the same denial response
as an unrelated browser. Do not add a credential recovery endpoint.

Existing narrow owner cookies can move to the API-wide path when the browser
requests an existing public asset beneath their old scope. Verify the stored hash
and reuse the exact token; do not mint a credential. The applicant read helper may
request the old HWP-options path after a 403, then retry once. Missing, unrelated,
invalid and tokenless historical credentials stay blocked. Scope-changing asset
responses are private/no-store and keep Secure on HTTPS.

The built-in blank assets, layouts, original forms and public program information
retain their explicit public exceptions. Application-frozen generic assets retain
their existing ownership boundary. Parse integer aliases consistently with the
router, and treat every preview value other than a recognized false spelling as
private.

Every officer endpoint is guarded centrally, including future routers. Passwords
and session signing configuration are runtime settings; no implicit development
bypass is allowed. Roles describe workflow scope after login. Officer sessions may
read inline originals but cannot authorize applicant mutations. An expired session
returns the screen to login and preserves its local officer return path. Explicit
mock mode must make no backend requests.

Applicant JSON is projected through positive field lists, including PATCH replies.
Stored signature paths become protected API URLs. Redact textual resident numbers
before persistence, and preserve image data only for recognized, decoded PNG
signature fields. Rendering-time redaction alone does not meet the storage rule.

Tests must run without local credentials. Authenticate existing officer fixtures
through the real login endpoint with synthetic environment settings. Direct DB
seeds used as applicants need explicit synthetic ownership credentials in test
setup. Keep independent no-session clients in security tests; never monkeypatch
the production authorization guard. Retire only authorized anonymous-success
expectations and record their exact names and before/after results.

Original files (`GET /api/files/{document_id}`) are looked up twice: `GenericApplicantAccess` resolves the document to its application for the owner check, and the handler loads the same id again. `Document.id` is a plain SQLite rowid, so deleting the newest document hands its id to the next insert of any application. The middleware therefore records the application it authorised in the request state (`api.files.AUTHORIZED_APPLICATION`, applicant requests only) and the handler returns 403 when its own row belongs to another application (11-29, reproduced on a real server). Officer sessions record nothing and still open every original. Test: `test_file_owner_recheck.py`.


## IU-01 conditional document identity (2026-12-02)

SQLite document IDs can be reused after deleting the greatest row. Every applicant
document projection now returns opaque `document_version` (64 lowercase SHA256
hex over immutable row ID/application/path/uploaded timestamp identity), and a
`file_url` with `?version=<token>`. Append identity fields after content masking;
a random hash is protocol data and must not be rewritten as a personal number.
The token reveals no stored path and is not an ownership credential.

DELETE `/api/applications/{id}/documents/{document_id}` requires exactly quoted
`If-Match: "<document_version>"`. Missing token is 428; stale/malformed/wildcard/weak
token is 412 with fixed refresh guidance. Existing ownership denial403, draft
conflict409 and document-membership404 checks take precedence. Validate the token
inside the existing application/SQLite write transaction before any journal or
filesystem change; preserve rollback, original bytes and immutable submissions.
No migration/backfill or stored verdict rewrite. A current explicit confirmation
can delete only its observed original version, even when a new upload reuses both
ID and basename.

GET `/api/files/{id}?version=<token>` validates optional version after owner
recheck and returns404 on mismatch; authorized unversioned URLs remain compatible.
Modern applicant views use versioned URLs so a stale original cannot alias a new
version. `tests/test_document_version.py` is critical CI: reused-ID/same-name
replacement, no-side-effect stale/missing rejection, active-transaction validation,
owner/status precedence, current delete and stale/current original reads. Existing
legitimate-delete tests send explicit current headers via test helper; missing and
stale tests send their actual headers, never a globally modified client fixture.
