# Review integrity and household discovery

## Scope and lifetime contract

Applicant submission may discover overlaps but must never update another Application or Review. Preserve officer memo, role, decision, decision time, engine result, payload and revision. Add directed links only to the new Review payload using `_append_household_link`, which preserves FAIL and deduplicates reasons. Do not skip an overlapping submitted Application just because it has no Review. Persist the source Review and its Application status in the same outer `BEGIN IMMEDIATE` transaction. A rollback must leave no reverse warning.

The existing policy scope is scored selection, same program, same `created_at.year`, non-draft candidates, and verified qualification member name plus birth. There is no intake-round model; criteria_version is a rules snapshot rather than a round. Do not invent administrative rules. Resolve round/year policy explicitly before production rollout.

Officer detail projects reverse warnings from persisted submitted-source Review edges via `_incoming_household_warnings`; existing decisions stay unchanged. Include related case numbers in the rendered messages, without household member names/birth dates in reverse warnings. The existing reason UI renders these messages. Applicant projections must continue hiding internal judgments and relationships. This does not introduce a new review queue or automatic reopening/approval.

## SQLite DML guards

Retain guard-v3 exact UPDATE (+1 revision) and duplicate INSERT definitions. Add hard DELETE rejection and immutable Review `(id, application_id)` UPDATE protection. INSERT protects REPLACE/UPSERT before any existing row can be removed. UPDATE identity protection also covers UPDATE OR REPLACE collisions. Never depend only on DELETE triggers: SQLite conflict replacement fires them only with recursive_triggers enabled.

Retain the reviewed parent Application using DELETE/INSERT/UPDATE guards. Cover both unique parent keys: `id` and `application_no`. In particular INSERT OR REPLACE with an automatic/new id and an existing reviewed application_no can delete the victim when recursive_triggers and foreign_keys are both OFF; checking only NEW.id is insufficient. UPDATE OR REPLACE from an unreviewed parent into a reviewed application_no is also forbidden. Ordinary parent field updates remain compatible.

Review identity stays permanent under these installed guards, so current CAS can continue using application_id + revision without a new token or column. Do not claim protection against privileged DROP/ALTER, old backups, divergent DB copies, or a restored token namespace. Those require controlled offline migration, writer shutdown, backup policy, and session/token invalidation before rollout.

Migration reserves the writer before schema inspection, adds revision without deleting old rows, validates exact guard SQL, and installs additive guards in one transaction. Wrong definitions fail closed. A missing guard is installed by the migration/startup path; there is no persistent historical tamper detector. Reapplying is idempotent. Interrupted DDL must roll back. No production migration is authorized by this task.

## Maintenance and fixtures

Do not add an online bypass or remove guards for seed cleanup. Existing maintenance/seed tools reject reviewed records before moving any files. Use a fresh isolated synthetic DB for a new fixture lifecycle. Construct unreviewed fixture rows when testing first submission; never DELETE a protected Review to prepare the test. Unreviewed seed cleanup retains its existing ownership/path/rollback guards. Offline administrative correction, retention/deletion and audit procedures require separate approval and design.

## Required verification

Use synthetic temporary databases and block external network calls. Test full previous-record snapshots, no-overlap/scope/status/decision cases, multiple edges, rollback/retry, simultaneous submission, FAIL precedence and reverse officer warnings. Test all recursive_triggers and foreign_keys 0/1 combinations, Review/parent INSERT OR REPLACE, UPDATE OR REPLACE, UPSERT, rowid aliases, ORM delete/merge/bulk, actual cascade, normal CAS, stale 409, missing 428, invalid 422, and genuine legacy schema migration/reapplication/interruption. Real mixed-version HTTP must use real blockers, pipeline and DB writes; disclose any stubs separately. Official CI must include `test_integrity_closure.py`.

Reference: https://www.sqlite.org/lang_conflict.html and https://www.sqlite.org/pragma.html#pragma_recursive_triggers.


## Standalone scenario contracts

Legacy P4/P6 scenario writes must send the exact revision from an authorized officer GET as `expected_revision`; bulk writes need `expected_revisions` keyed by every selected application ID. Assert successful status before reading response labels. Never hardcode a token or retry a stale decision. Preserve 428 (missing), 422 (invalid/boolean) and 409 (stale) with complete persisted Review/Application invariance. Source download scans remain strict; prose comments must not introduce forbidden source tokens.

P16 must distinguish an observed issue-date field from receipt/interview event aliases: missing required issue labels remain NEEDS_REVIEW. Keep separate explicit-issue positive controls. P18 uncertain OCR dates produce LOW_OCR_CONFIDENCE review without fabricated definite date-bound violation codes; at the confidence threshold real bound violations still FAIL. Do not change runtime policies to satisfy obsolete scenarios.

Youth P5/P6/P12 receipt upload scenarios must expect manual review with no automatic fields. Prove configured OCR callbacks remain unused, even for mismatch/unavailable/old-date inputs. Isolate `api.common.STORAGE` together with documents/applications/files so the required-original check observes the same synthetic files. For job_package, only an officer request with explicit documents and reasons starts the supplementation period. The retained P16 low-level reader is separate from canonical upload orchestration.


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
