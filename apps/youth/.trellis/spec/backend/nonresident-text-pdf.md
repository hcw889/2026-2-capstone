# Nonresident PDF source certainty (D10-b, 2026-12-01)

## Contract

A PDF text layer does not establish that its Unicode values match visible glyphs.
Approved synthetic render-mode-3, mixed-page, ToUnicode and ActualText controls
reproduced wrong PASS in both programs, including nonresident evidence. The
existing visible-ink comparison is retained, but cannot certify value equivalence.

`engine_v2.pipeline.text_layer_trust` is common OCR code protected by both manifests.
For fresh reads since 2026-12-17, a complete [render match](../../../../../handoff/33-pdf-render-match.md)
from local own OCR clears only the source hold. For all other reads, a bounded check of all PDF pages marks a text-bearing
PDF `PDF_TEXT_UNVERIFIED`; inspection failure is unverified too. Only a completed
text-free inspection records `PDF_RASTER_ONLY`. The source marker check itself adds no rasterization or
ONNX inference. Existing resource limits and isolated-reader deadlines still apply.
Local own OCR records raster-only provenance even at low confidence. This does not clear a confidence hold.

The document-rule wrapper preserves existing FAIL, raw fields, boxes and confidence.
Other real text-bearing PDF results request original review. FixtureOcr is exempt
only inside its existing synthetic test/seed boundary; there is no environment
switch to disable the hold. Resident abstracts retain their separate D10 hold.
Program policies, required fields, manual receipts/unsupported types and generated
electronic consent remain separate.

## Reuse and historical records

Absence of the marker is not proof of raster-only input. Old own/unknown-engine
PDFs can mix OCR and hidden text pages. `document_fact`, officer document views
and engine conversion qualify these historical sources without rewriting the DB.
A raster marker cannot override contradictory pdftext engine/tier provenance.
Authenticated generated consent is not an uploaded PDF and keeps its own path.

Explicitly unverified values cannot establish scoring facts, income, household
links, paired subscriber identity or work continuity. The workplace-name-only
exception does not override a source-uncertainty token. Preserve independently
certain issue-date failures and the older hidden/unshown-date checks.

A historical Review is history, not a new evidence confirmation. Current officer
eligibility uses null plus original-review guidance for affected work/income.
`stored_ok`, `stored_basis` and `stored_income` qualify the old values; DB snapshots,
revisions and final verdicts are untouched. Partial score dictionaries without an
income item must also withhold income status/percent/over-limit metadata. Project
old work/income/household reasons as historical source-review reasons, retaining
origin/stored_reasons. Incoming and outgoing old household edges both need source
qualification. Do not delete relationships or rewrite old reviews.

Savings summary payloads independently apply the same gates, including to partial
historical detail dictionaries. Unverified document facts stay empty; derived
eligibility, monetary percentages and dependent tiebreak evidence are not sent as
confirmed facts. Existing full-payload caching naturally changes with the payload.
Youth checklist null is pending (`?`), not a rejection. Savings score tables label
unverified saved points and bands as history and do not assert an income cap FAIL.

## Verification and limits

`test_nonresident_text_pdf`, `test_nonresident_text_pdf_api` and
`test_nonresident_history_projection` run with the production default in required
CI. Existing tests of another parser/policy predicate explicitly opt into
`text_pdf_hold_off`, like `resident_hold_off`; it is not autouse and restores the
module constant after each test. Pure authored DB evidence must identify its
fixture provenance rather than masquerading as a verified uploaded PDF.

Normal text PDFs also lose automatic PASS. This is a broad temporary technical
hold, not an institution eligibility policy, authenticity checker, or proof that
all existing FAIL are administratively justified. Raster-only OCR can still be
wrong. Real administrative-document accuracy and human review efficiency were not
measured. Keep discovery/regression, independent frozen controls and adaptive
reviewer challenges in separate denominators. See handoff/22 and its evidence.
