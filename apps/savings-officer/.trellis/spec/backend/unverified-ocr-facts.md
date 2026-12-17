# Unverified OCR downstream facts (2026-11-30)

## Scope and signatures

`rules.ocr_trust.unverified_ocr` recognizes exact TEXT_NOT_SHOWN/TEXT_SHOWN_UNCHECKED reason tokens and supplied nonfinite, boolean, invalid or below-.85 confidence. A legacy minimal fact dict with no confidence key retains its earlier compatibility contract; runtime Document projections supply the key, so missing stored confidence is unverified. Do not use a stored NEEDS_REVIEW alone as a global trust veto: a normal high-confidence resident document is held by D10 independently of field reading.

## Contracts

- Preserve raw masked OCR fields, bboxes, confidence, engine, original files and stored document verdicts. Unverified values are still available to authorized original review, with the existing frontend caution. This is no assertion of document authenticity or manual verification.
- `api.common.document_fact` now also carries fallback_reason so downstream consumers cannot lose explicit visibility uncertainty even if historical confidence is contradictory.
- `facts._field` cannot provide unverified 전입일/취업일 as scoring facts. Existing form-input fallback remains an explicitly form-only reference calculation. Its FactSource has no document_id/bbox and says original review is required. Age stays the submitted birth under its independent age/identity policy; an unverified abstract cannot claim document corroboration.
- Existing income confidence, structure, validation and status guards remain; visibility uncertainty also blocks monetary/insurance facts. Preserve the specialized reliable workplace-name-only work trust exception.
- NHIS paired reassessment excludes unverified related fields. A low-confidence current NHIS read cannot emit a confirmed dependent-subscriber relationship; it keeps subscriber identity review. Existing trusted pair and business policies are unchanged. The pure legacy related tuple API carries caller-trusted fields; runtime pairing must filter using stored metadata before constructing it.
- `qualification_members` cannot use explicitly unverified qualification fields to link different applications. Original list storage remains intact.
- Officer detail projects a caution prefix and unverified_ocr_source marker only on historical residence/work/income score items linked by source_document_id/slot to unverified OCR. Numeric stored scores, ranking, CAS revisions, decisions and database snapshots are not rewritten. Normal bases are unchanged. Income depends on both the payment source and qualification household-size evidence; an unverified qualification marks an income item even when its primary source_document_id points to a healthy payment. The projection is idempotent.
- Savings officer AI summary sends no raw/derived factual identity/date assertions or OBS evidence from unverified documents (`facts={}`, `facts_status=UNVERIFIED_OCR`). For affected historical score items it withholds score/band/total and dependent tiebreak dimensions and requests original review. Payload changes invalidate the existing full-payload cache key. The summary also withholds old income_status and the definite income eligibility basis/outcome, using an explicit unknown + original-review evidence. It must not describe an old PASS snapshot as all requirements confirmed when its income evidence is unverified. Independent stored FAIL remains history, not a newly recomputed verdict. Youth has no equivalent external officer-summary implementation.
- Current form BUILDERS contain no 서식6 score export and no Review.score_json/tiebreak_json reads. Form PDF exports use the applicant identity/form inputs; they do not copy OCR fields into supported blank form values. Applicant projection retains its existing allowlist and display contract.

## Tests and limits

`test_unverified_ocr_consumers.py` exercises stored Document -> production document_fact -> scoring, summary, household linkage and paired NHIS reassessment. It includes real isolated SQLite Review persistence, .85 normal boundary, invalid scores, form-only sources, trusted references and immutable raw snapshots. Existing fixture-only fact tests that intentionally test confirmed comparisons must explicitly supply confirmed confidence; never lower the guard to satisfy a fixture.

Historical stored Review rows remain historical. No background backfill, rescore or operational DB mutation occurs. Response annotations depend on a retained document/source link; provenance lost by external historical exports cannot be reconstructed. General document authenticity and D10 hold remain separate limitations.

## Payment identity and amount review (2026-12-18)

- A fresh one-page local own-OCR payment read may retain the minimum identity token and document classification score as `subscriber_confidence` inside the payment table proof. This requires boxes and successful validation of both identity fields. No additional identity values are stored.
- When only amount validations failed, both values can be compared with the authenticated applicant for the current document. This requires a verified raster source for PDFs, the arithmetic confidence cap, and the usual OCR threshold for the independent evidence. A match removes the redundant subscriber warning. Amount review, page checks, income holds, related-document filtering and household matching remain independent.
- Unverified readings use `NHIS_SUBSCRIBER_UNVERIFIED`. Conflicting subscriber names or valid birth dates on two trusted documents use `NHIS_SUBSCRIBER_CONFLICT`. A different applicant may be a dependent and can still require relationship review. All three reviews retain NEEDS_REVIEW severity. Stored decisions are never recomputed by projection.
- Regression tests in `test_nhis_subscriber_evidence.py` cover synthetic image uploads, persisted reassessment, source and confidence boundaries, officer reason projection and the public response.
