# Applicant submission boundary

## Scope
The savings applicant UI submits from step three. `GET /final-check` remains the preparation API and `POST /submit` recomputes blockers from current stored inputs. Internal engine checks, document findings, Review statuses, scoring and officer projections retain their original contracts.

## Public document projection
`api.common.REUPLOAD_CODES` is the twelve-code allowlist: DOCUMENT_ISSUED_TOO_EARLY, DOCUMENT_ISSUED_AFTER_APPLICATION, IDENTITY_MISMATCH, IMAGE_RESOLUTION_TOO_LOW, LOW_IMAGE_QUALITY, PAGES_INCOMPLETE, UNREADABLE_FILE, MISSING_ADDRESS_DATES, MISSING_BILLING_MONTHS, WRONG_DOCUMENT_TYPE, DECLARED_DATE_MISMATCH, MISSING_REQUIRED_FIELD. Select only findings with severity FAIL; historical omitted severity keeps its existing FAIL default, but a missing/unknown code is never inferred from a message or stage1_status. NEEDS_REVIEW never becomes a reupload blocker.

Applicant document.status is UPLOADED or REUPLOAD_REQUIRED, independent of the stored stage1_status. Public findings contain only allowlisted failures and public keys; confidence and internal detail stay absent. Never promote a hidden outcome to PASS or mutate stored evidence.

Officer-review needs are not public (user decision 2026-12-16, replacing the `REVIEW_REQUIRED`/`review_notices` projection of 12-02): a NEEDS_REVIEW document and a clean one give the same applicant response, remain submittable, and the reasons stay in officer evidence. `document_dict` also omits `extracted` and `detected_doc_type`; hiding them only in the UI would leave them in developer tools. Applicants can preview and download their own original through `/api/files/<id>`.

Identity/read/status responses do not include eligibility blockers. Self-check answers are stored and evaluated as before, but public results include only completed and total_items. Applicant warnings and supplement guidance must not reveal hidden judgments. When all supplement targets are hidden, return no applicant supplement object, preserving the original stored deadline and officer response; generic program-wide policy notices remain. Diagnostic CLIs retain raw reason/document/work/income outputs; only applicant_reason and applicant blockers follow this policy.

## Submission checks
Keep authentication/ownership and already-submitted protections. Check required written-form values, a valid required savings email, saving purpose and other required step-two inputs, completed self-check answers, conditional written-form requirements, required consents/signature or selected paper consent upload, all required upload slots, selected work category and allowlisted document failures. Preserve other programs' required subsidy-item checks. Internal income, age, work and self-check eligibility results never block applicant submission. There is no submit-anyway override.

Both preparation and direct submission use the same blocker function. A previously clear preparation response cannot authorize submission after an upload/input change. The frontend flushes pending saves, invalidates stale readiness and disables submission while loading, uploading, saving or submitting.

## Verification
Use synthetic documents and temporary databases only. Cover each allowlist code in FAIL and NEEDS_REVIEW, safe reading notices, unknown/legacy/mixed findings, identity masking, immutable original data, direct-API required-field/consent/document/work checks, readiness-to-submit changes, and real submission of hidden failures with unchanged Review/officer outcomes. Record every changed existing expectation with file, test, before/after and reason; delete no tests.

## Unsupported auto uploads

### 1. Scope / trigger

`api.documents.upload_document` rejects unsupported automatic document classification
at the API boundary. This is an input restriction only; explicit-slot extraction,
OCR, document checks, submission policy and historical reviews remain unchanged.

### 2. Signatures

`POST /api/applications/{application_id}/documents` accepts multipart `file`,
`slot_key: str = Form(AUTO_SLOT)` and `declared_issue_date: str | None = Form(None)`.
The retained default is rejected; callers must supply an explicit upload slot.

### 3. Contracts

After the existing authentication middleware, reject `not slot_key` or exact
`slot_key == "auto"` before application/checklist loading, file reads, permanent
storage, OCR, assessment, document replacement or review recalculation. Return
HTTP 400 with the standard `{"detail": str}` body and this guidance:

`자동 서류 분류 업로드는 현재 지원하지 않습니다. 서류 종류에 맞는 업로드 항목을 선택해 다시 제출해 주세요.`

Keep the existing local PP-OCRv5/ONNX path and explicit-slot `assess_upload` call.
Starlette owns multipart temporary files and closes them on rejected requests,
including files rolled to disk. Temporary parsing is not permanent storage.

### 4. Validation & error matrix

| Input | Result |
|---|---|
| `auto`, omitted Form field, empty Form field, multipart `None` encoded empty | 400 unsupported-auto guidance |
| Query `slot_key` with no/empty Form slot | Same 400; Query cannot supply Form data |
| Whitespace, literal `null`/`None`, `AUTO`, padded ` auto `, unknown slot | Existing 400 invalid-slot error; no trimming/case folding |
| Explicit current checklist slot with `upload=True` | Existing format/date/assessment behavior |
| Missing required file | Existing framework validation error |

### 5. Good / base / bad cases

Good: the applicant explicitly uploads a PDF to `work_proof`. Base: image and text
PDFs use their existing ordinary-slot paths. Bad: assuming an omitted slot is a
valid default or enabling the private merged helper from another public route.

### 6. Tests required

`test_auto_upload_rejection.py` covers image/text PDFs, identity mismatch, workplace
conflict, implicit-auto forms and other invalid slots. Compare every DB table,
permanent file hashes, stored FAIL/NEEDS_REVIEW and officer PASS queue; assert zero
OCR, assessment, merged processing or review calls and closed multipart handles.
The synthetic historical-risk test demonstrates that stored unassigned documents
can coexist with PASS and remain excluded by a fresh review. This restriction
performs no migration or historical reassessment; remediation requires separate work.

### 7. Wrong vs correct

Wrong: disable the frontend button or reject only after writing/assessing a file.
Correct: reject at the input boundary and prove permanent state remains unchanged.
Wrong: claim existing auto documents are repaired. Correct: report their remaining
risk separately without changing stored data or engine rules.

## Intake-period re-upload after submission (bundle A4, 12-17)

A submitted document stays immutable (`_require_draft`, 409) except for one path: the single-slot `POST /documents` uses `_require_writable`, which also passes when `rules/resubmission.resubmission_window` is open — double savings, status `submitted`, a center-enabled intake whose phase is `open`, no officer decision, and no supplement request ever made on the Review. With intake disabled the lock is unchanged (`test_submitted_document_immutability`). Delete, merged upload, doc-context, forms, consents and signatures keep `_require_draft`.

The re-upload uses the normal upload path unchanged (journal, new row before `_replace_existing`, OCR isolation, recheck after the read). In the same write transaction `review.rejudge_submitted` recomputes `_run_review` plus `_link_overlapping_households` for this application only and writes `final_status, stage1_status, stage2_status, score_json, total_score, tiebreak_json, review_payload_json` with `update_review` (revision +1). Officer decision/memo, supplement fields, application status, `submitted_at` and the written-form archive are untouched. `/status` exposes `resubmission: {open, ends_at}` and nothing else new. Tests: `tests/test_intake_resubmission.py`. The supplement flow (`officer-supplement.md`) is separate: an open, expired or submitted supplement closes this path.

## Same-person resume at identity verification (bundle A3, 12-17)

`POST /applications/{id}/identity` on a double-savings draft first looks for another application of the same program and the same person (`identity_match.find_existing`). The same person means name with all whitespace removed + birth date + all 11 phone digits. New rows store `identity_json.match_key` (sha256 of `savings-identity-v1` and those three values). Rows verified before A3 have no key and match on name + birth + the stored masked phone. A non-draft match wins (latest `submitted_at`); otherwise the latest updated draft.

A match is used only when the current application is still blank (`_is_blank`: no form1/self-check/form5/doc-context values and no Document, Consent or SubsidyItem rows). Then the blank application is deleted, the matched application gets a new owner token (`applicant_access_hash` replaced, `set_owner` cookie, `Cache-Control: private, no-store`), and the response carries `resumed: {id, application_no, status}` with that application's identity and form1. The previous owner cookie stops matching and gets 403. Otherwise the call behaves as before with `resumed: null`; a different person, another program, or a non-blank current draft always gets its own application.

`match_key` is server-only: `applicant_identity` drops it, and neither applicant nor officer responses contain it. Demo risk: the demo identity step accepts any input, so anyone who knows a person's name, birth date and phone can open that person's draft or MyPage. The real service must replace this lookup with the CI (connecting information) value from the identity provider and keep the same "replace the owner token" rule. Tests: `tests/test_identity_resume.py`.
