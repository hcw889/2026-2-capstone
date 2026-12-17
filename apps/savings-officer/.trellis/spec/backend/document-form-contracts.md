# Document OCR and Form Contracts

## Accepted alternatives at final review

This backend also exposes `job_package` through its program API. Its checklist's
accepted exam confirmation or transcript must remain accepted in final review
at every quality grade. Preserve the existing primary-type precedence and slot
binding; never rewrite the document's observed type or borrow another slot.
Date, required, signature and quality checks still run unchanged. Low trust
stays REVIEW and independent old-date failures stay FAIL. Regression coverage:
`test_accepted_types_final_review.py` and `test_quality_assessment_parity.py`.

## 1. Scope and trigger

Use this contract when changing OCR/text ingestion, resident-number redaction, NHIS acquisition-loss/qualification/payment, insurance portal, NTS business-proof or resident-history readers and their demo verdict adapters. Form selection uses body text and coordinates. Preserve the existing government24 and generic qualification entry points.

## 2. Signatures

- `nhis_common.birth_from_rrn(text: str) -> date | None` preserves the established century mapping and legacy search behavior. New form value cells must separately full-match the allowed RRN shape.
- `extract(pages, today=None)` returns `detected_type`, `type_confidence`, `fields`, `validations`, `warnings`, and form metadata.
- New form metadata: `form_kind`, `structure_complete: bool | None`; `None` retains legacy validation behavior. A/B document numbers remain internal attributes, not extracted fields.
- `check_document(req, ocr, declared_issue_date=None, file_format="pdf", identity=None, related_nhis_docs=None, suggested_slot_label=None)` keeps its public signature. Its wrapper formats guidance after all rule paths, including early returns.
- `DocType.NHIS_QUALIFICATION` is registered in `engine_v2.engine.EXTRACTORS`. No DB migration or new environment setting is required.
- `privacy.mask_rrn(text: str) -> str`, `mask_markup_rrn(text: str) -> str`, `mask_data(value: Any) -> Any` and `mask_words(words)` are the shared text, markup, nested-data and coordinate-batch redaction boundaries.
- `format_text.normalize_numeric_text(text: str) -> tuple[str | None, tuple[str, ...]]` returns normalized integer text and correction categories. Empty input returns an empty string. Unreadable input returns `None`.
- `nhis_payment.PaymentResult` carries optional `form_kind` and `structure_complete` metadata. The government eight-column family enters through `nhis_payment.extract` and `nhis_payment_gov.recognizes`.
- `nhis_payment.has_failed_payment_validation(fields) -> bool` recognizes critical identity/type/month/numeric/arithmetic failures in serialized `판독검증실패`. Fresh conversion, monetary facts and engine conversion share it, including historical markerless rows with cached PASS.
- `business_registration.extract(pages, today=None)` is registered under `DocType.BIZ_REG_PROOF`. `ensure_business_required_fields(result)` and `ensure_nhis_required_fields(result)` retain required-field checks after common field filtering.

## 3. Data contracts

- Demo `OcrResult.fields` contains string values. `성명`, `생년월일`, `발급일` are required for the new forms; dates use ISO format.
- `양식판독상태` is `완전` or `불완전` for new form results. Failed structure caps confidence at 0.4 and remains visible in `판독검증실패`.
- Final header-value removal cannot leave acquisition-loss or notification missing required fields with all checks passed. Run `ensure_nhis_required_fields` after conversion and after the unchanged common safety filter.
- Qualification `가구원목록` is JSON with Korean keys `성명`, `생년월일`, `자격취득일`, `자격상실일`. Emit it and `가구원수` only for a complete structure. Partial members must not become an authoritative reduced household count.
- Emit `자격확인요청일` separately; it is never an issue-date source. Notification number and validity date stay internal, and validity adds no eligibility rule. Do not infer `가입구분` from subscriber-role labels.
- Insurance row output preserves existing names and fields. Acquisition and parenthesized receipt dates are separate occurrences even when their values are equal. Erase resident-number source tokens even when header identity is ambiguous.
- Insurance 사업장관리번호 (11-19): no decision reads it on the general (government24/unknown) path;
  on the portal path its strict 11-digit cell check feeds `portal_row_cells` (review when unreadable).
  General path: a digit word belongs to the column when it starts at/after the 관리번호 label edge or its
  centre is at/after it (a centred 11-digit number is wider than the stacked label); hyphens, spaces and
  two-line splits are joined; a number fused with the name is split at the first Hangul/bracket; a
  digit-bearing fragment starting with Hangul past the label midpoint is a name. Lookalike letters
  (O, l) or other marks are never converted, and a total other than 11 digits is not kept: the cell is
  blank and the 가입내역 row carries `사업장관리번호상태=불확실`. Other columns stay as read.
- Payment `월별납부내역` is a JSON list with twelve printed months and eight amount cells per row. Empty optional cells serialize as JSON null. Existing `billed_by_month`, `paid_by_month`, `건강보험료` and average aliases retain their existing meanings. `숫자형식교정` records corrected row, column and categories. The dedicated government reader emits no unprinted insurance category.
- Business proof requires `발급번호`, `과세유형`, `상호`, `사업자등록번호`, `성명`, `생년월일`, `사업장소재지`, `개업일`, `사업자등록일`, `업태`, `종목`, `공동사업자유무` and `발급일`. `업태` and `종목` serialize nonempty string lists as JSON. `공동사업자유무` is `있음` or `없음`. Internal address/list values stay within existing response allowlists.
- Explicit payment review/failure, supplied subthreshold or invalid confidence, and present incomplete structure prevent monetary fields from establishing income facts. Preserve stored fields for officer inspection. Engine conversion carries a high-confidence explicit `NEEDS_REVIEW` through the existing OCR threshold without changing the stored confidence.
- Legacy 월별고지금액 column (11-19): when 고지금액 is a group header (a component sub-header is
  printed below it, `nhis_payment.charge_grouped`), its centre is never used as the billed column; it
  falls on the 장기요양 column of a four-column group. The 건강보험료 sub-column comes from a 건강보험료/
  건강보험 hit, an exact '건강' word ('(건강)' is 보수외소득월액), or the character span of a fused
  '건강보험료장기요양보험료' box; otherwise the month gets no value (review). The explicit combined
  label keeps the old path. The 합계 row is read from the same 건강보험료 column as the months (T3,
  11-19): with no located 건강 sub-column in a group, no 합계 is read (the months are absent anyway).
- Legacy component sub-headers (11-19, T3): a damaged sub-header no longer fails 합계 arithmetic, so
  `nhis_payment.component_headers_incomplete` checks the words below a 고지금액/납부금액 group header
  (legacy reader, `charge_grouped`, not the explicit combined label). They are clustered into columns
  by centre; a column showing a fragment ('보수외', '보수', '소득월액', '소득', '월액', '(건강)', '(요양)')
  must read top to bottom as one of `COMPONENT_LABELS` (보수외소득월액(건강)/(요양), 보수외(건강)/(요양),
  their parenthesis-free forms), with no gap above .5 line height between its lines (a lost middle
  line, e.g. '보수외' / blank / '(건강)'). Otherwise `구성머리글불완전사유`
  (`component_header_issue`: FRAGMENT not a known label, GAP lost line, BOTH). Only GAP and BOTH
  (`COMPONENT_REVIEW_REASONS`, `component_headers_incomplete`) also set `구성머리글상태=불완전`:
  `localocr` caps the confidence at .4 and `check_document` adds PAYMENT_COMPONENT_HEADER_INCOMPLETE
  (NEEDS_REVIEW, reason in its detail, in `verify_upload.SAFE_CODES`). FRAGMENT alone (11-19) is
  recorded in `구성머리글불완전사유` only and changes neither decision nor confidence: real government
  forms reach the legacy reader when own OCR reads a whole '보수외' box only once or twice a page
  (no eight-column signature), and the other 보수외소득월액 columns then read '보수의/보수 + 소득월액 +
  (요양)', a FRAGMENT on a column the amounts never use. The government-form reader never sets the
  fields. GAP is needed: a lost '소득월액' leaves '보수외' + '(건강)', which reads as the
  known short label 보수외(건강) (damaged_component_headers[2,3,4] PASS without it).
- 고지금액 guard (11-19, both readers, values never replaced): for 2025-10~12, a 0원 pick, a pick 12-14%
  of another amount in its row, a pick under a 장기요양 or unreadable/low-confidence (<.85) header, or a
  larger amount under a 건강 header in its row set `월별고지금액상태=불확실` and
  `월별고지금액불확실사유` (ZERO_AMOUNT, CARE_RATIO, HEADER_CARE, HEADER_UNCERTAIN, LARGER_HEALTH).
  `check_document` adds PAYMENT_AMOUNT_COLUMN_UNCERTAIN (NEEDS_REVIEW) and
  `facts._payment_amounts_trusted` returns False (PREMIUM_UNTRUSTED), whatever the stored status.
- Resident shared page image (11-19 D10): `preprocess` keeps the main image xref of an EMBEDDED page
  (`PageImage.image_xref`) and, only for pages whose xref is another page's too, a digest of the 72 dpi
  render (`render_digest`). `localocr._from_resident` adds `쪽표기자료.image_groups` (per counted page:
  null or [image group, render number in page order]; numbers only, never xref or digest) when any
  page shares an image. Before PAGES_DUPLICATED, `_check_resident_pages` returns PAGE_IMAGE_SHARED
  (NEEDS_REVIEW) when every repeated marker comes only from pages of one image group with pairwise
  different renders (the OCR input repeats, the shown pages do not). A repeat across different images,
  the same page shown twice (same render), or missing/malformed groups stays PAGES_DUPLICATED FAIL.
  PyMuPDF stores one identical image once, so synthetic image PDFs share an xref; their identical
  renders keep the existing duplicate expectations.
- Historical payment rows retaining a critical failed validation require the same read-time monetary suppression and review confidence even when cached status is PASS. Retain the stored row for owner-controlled cleanup.

## 4. Validation and error matrix

| Evidence | Result |
|---|---|
| Recognized complete new form | Continue existing business and identity rules |
| Unknown/conflicting form, missing required value, malformed cells | Failed checks, confidence at most 0.4, `NEEDS_REVIEW` |
| New A/B/C has two physical pages or wrong page marker | Incomplete structure; `NEEDS_REVIEW` |
| Acquisition identity missing or mismatching | `NEEDS_REVIEW`; another person's history must not establish `FAIL` |
| Qualification applicant is a household member | Existing subscriber assessment still requires the matching payment/qualification pair |
| Correct document in the wrong slot | Existing `WRONG_DOCUMENT_TYPE` behavior; qualification/acquisition are not substitutes |
| Issue date equals announcement date | Accepted by the unchanged inclusive lower bound |
| PDF finding with photo retake guidance | Remove only `PHOTO_RETAKE_GUIDANCE`; retain all other sentences and jpg/png output |
| Acquisition lower-row loss <= upper-row acquisition | Valid neighbor order, including a coverage gap |
| Acquisition lower-row loss > upper-row acquisition | Incomplete structure and `NEEDS_REVIEW` |
| Payment numeric correction with matching eight column sums and paid grand total | Retain correction record and continue normal checks |
| Payment unreadable amount, conflicting period, crossing metadata or mismatching arithmetic | Incomplete structure, confidence at most 0.4 and `NEEDS_REVIEW` |
| Business checksum failure, missing reference identity or missing/mismatching representative identity | `NEEDS_REVIEW` |
| Corporate/unknown business entity code or conflicting corporate text | Suppress representative birth and require identity review |
| Resident unassigned/duplicate ordinal or missing address-entry ordinal | Failed history validation, all field confidence at most 0.4 and `NEEDS_REVIEW` |

Structural review precedes eligibility rejection based on partial history. A strong title may establish document type while its form/fields remain incomplete. Preserve existing government24 multi-page behavior.

## 5. Good, base, and bad cases

- Good: one observed identity value row, a unique valid date between confirmation and issuer, correct table headers and marker, and complete row cells.
- Base: an existing generic qualification PDF stays on its prior PdfText reader; the existing family/subscriber helper is unchanged.
- Bad: a neighboring RRN header used as a name; two competing identity rows; malformed extra dates ignored after a valid date; a marker row hiding an extra member; missing headers replaced by default column guesses; management cells shortened by discarding unknown text.

## 6. Required tests

- Font/model independent coordinates: NHIS required identity, form structure, qualification rows, insurance portal cells and century mapping.
- Text-layer PDFs: use the existing cjk `TextWriter` helper and temporary storage. A model/font asset skip must not suppress coordinate coverage.
- `demo/backend/tests/test_portal_uploads.py`: actual TestClient uploads agree with direct reading under renamed nonfixture filenames and differing expectations; assert normal PASS, multi-page review, dedicated identity review and existing paired-member behavior.
- `test_document_guidance.py`: assert the exact photo fragment is the only output difference for PDF, including early returns.
- Run engine tests, backend pytest tests, P2 and the existing backend scenario modules. Compare failures against an explicit baseline; do not delete or weaken existing tests.
- Privacy suites must cover full/split and compact/spaced identifiers, all eight sex digits, date validation, merged ASCII labels, G+18 whole/split identifiers, markup entities/continuations, raw text, batch adapters and historical response projections. Actual temporary uploads must assert birth preservation and absence of the fictitious suffix in OCR JSON, findings, responses, logs and serialized objects.
- `test_p2_acquisition.py` and `test_p2_qualification.py` cover one-to-ten rows, two-to-four-character names, scaling/jitter/skew, optional empty columns, markers, missing/hidden cells and scoped date ambiguity. Keep the recent-five-year helper's established meaning when testing gaps.
- `test_p2_payment.py`, `test_p2_payment_uploads.py`, `test_p2_payment_facts.py` and review regressions cover twelve months/eight columns, optional nulls, all column totals, correction-plus-arithmetic, complete-cell metadata, final required guards and income-status propagation. Include legacy payment arithmetic failures through text-layer uploads.
- `test_business_registration.py` and `test_p2_business_uploads.py` cover all thirteen required fields, checksum, personal/corporate identity, multiline tails through the joint-section boundary, partial joint columns and competing issuer dates. Preserve registration-before-opening cases.
- `test_p2_resident.py` and `test_p2_resident_uploads.py` cover three-page history, source-shaped isolated note ordinals, arbitrary contiguous starting numbers, unnumbered annotations and unresolved-history confidence through core/demo verdicts.

## 7. Wrong versus correct

- Wrong: take the first name/date-like substring, ignore extra candidates, and trust successful-check counts after a field is removed.
- Correct: delimit the form's value cells, validate the entire value and candidate uniqueness, preserve failed checks after safety filtering, and connect missing/ambiguous evidence to review.
- Wrong: publish only the household rows that happened to parse or use default coordinates as proof that a table exists.
- Correct: require observed table structure and all required row evidence before publishing an authoritative list/count.

## 8. Coordinate layout evidence

- Spaced labels are comparison views only. Keep original value tokens/bounds; never merge single-character words into person or workplace values. New-form `nhis_forms.label_hits` checks glyph spacing without changing the legacy common reader.
- Identity values may start left of their centered header. Scope below the header, require horizontal overlap with that label and unique candidates, and stop before the next section. Side role labels and header-only values are not names.
- Derive ordered table boundaries from persistent gaps in body word intervals, including marker cells for empty optional columns. Headers identify/order columns; their start positions are not cell edges. Reject missing/ambiguous corridors. Reserve observed date tokens before measuring acquisition-history employer overprints, and preserve the employer continuation completeness check.
- Reconstruct label comparison order from normalized coordinate lines. `OcrResult.text` has pixel-sized reading-order buckets and can reorder separated glyphs after resolution changes or small vertical perturbations.
- Portal header/row regions use labels, header height, table end cues and row spacing. Portal numbers are 14 digits; government document-number validation remains separate. Receipt and acquisition dates remain distinct occurrences in the same row band.
- Resident-document coordinate classification is a fallback after legacy keywords fail. Require a large upper-page `주민등록표` title and adjacent title subtype, ignoring parenthesis damage. Side/lower notices and combined/contradictory subtype evidence cannot resolve a type. Preserve the resident field extractor and existing review behavior after classification.
- Cover both normalized geometry changes and resolution scaling, plus final adapter/verdict behavior. Coordinate evidence alone is not an end-to-end OCR accuracy claim.

## 9. Redaction lifecycle

Redact after the earliest complete textual context is acquired and before an adapter exposes or retains it. Own, Apple, EasyOCR and Paddle adapters sanitize complete word batches. `OcrResult.__post_init__` sanitizes generic coordinate results and split words. Text-layer `_load_pages` builds that result before extraction. PageImage text, PdfText raw reads, LocalOcr routing probes and external OCR text/HTML/OTSL results use the same recognizer. Raw `OcrWord` construction is transient because neighboring fragments can establish a preserved identifier.

A candidate has a date-valid front six digits and sex digit 1–8, with supported whitespace/dash separators. Retain those seven digits and replace the final six digits with stars, preserving text length and geometry. Century validation uses 2000 for sex digits 3/4/7/8 and 1900 otherwise. Digit boundaries and an explicit G+18-digit exclusion preserve other document identifiers. Complete batches must resolve G+13/five-digit and three-word splits before redaction. Geometry separates distant columns, and output preserves word order, coordinates and confidence.

OTSL continuation cells are sanitized after reconstruction. HTML matching spans inline markup/entities while retaining cell/block boundaries. `mask_data` covers newly persisted OCR/findings/review/score JSON and historical applicant/officer projections. Original upload and split-page bytes can retain printed identifiers. Existing artifacts and old database rows require separate owner-controlled cleanup.

```python
# Returned OCR batches have enough context for preserved split document IDs.
words = mask_words(recognized_words)
return OcrResult(engine=engine_name, words=words)

# Persisted or historical nested JSON receives a second shared boundary.
safe_payload = mask_data(payload)
```

## 10. Bounded OCR forms

- `nhis_forms.label_hits(..., x_bounds=...)` permits justified glyph labels only within observed label-cell bounds. Preserve source value tokens.
- `table_columns(..., optional_columns=(), minimum_gap_ratio=1.0)` keeps strict defaults. Supported OCR forms opt into observed header-backed optional columns and a half-glyph corridor where needed. Bound rows by the observed blank marker before discovering whitespace.
- Ignore artifacts only with scoped geometry/confidence evidence. Marker punctuation may vary. Ordinary names, dates, numbers and employer fragments beside/after a marker remain completeness evidence. Date-shaped invalid loss tokens retain their date-cell role even beside an oversized employer box.
- `confirmation_issue_date` requires a unique confirmation/organization block and a unique full date within it. Same-valued request/validity dates elsewhere are harmless. Extra valid/malformed date evidence overlapping the issuer invalidates uniqueness.
- Preserve the existing positive recent-five-year date paths and explicit-period precedence. Neighbor gaps alone add no coverage rule. Absent range evidence is not proof of insufficient coverage; use the tri-state contract below.

## 11. Payment and business cells

Payment numeric correction is restricted to bounded OCR amount cells. Allowed substitutions are O/o to 0, I/l to 1 and valid three-digit grouping punctuation. Unknown letters or malformed grouping remain unreadable. Text-layer values keep their grammar. Every column sum and the paid grand total must match before corrected values establish completeness.

Read metadata as complete observed cells. Account for crossing words and all pre-table period candidates, including periods grouped with the unit annotation. Document numbers require full-cell matching. An explicitly observed empty workplace is valid. A missing workplace cell or header-only purpose remains reviewable after final field safety filtering. Legacy required/numeric/continuity/arithmetic payment validation failures also cap confidence.

Business number validation reuses `job_common.brn_is_valid` and full-matches the printed number. Personal entity codes are 01–79 and 90–99. Corporate codes 81–88, unknown codes 80/89 and explicit corporate taxpayer text cannot establish a representative birthday. Compare both representative name and birth with reference identity before continuing normal assessment.

Multiline business values extend through the observed following section header. Account for crossing fragments at that boundary. Joint-participant columns use observed side-caption/value bounds, aligned row counts and row pitch. Partial names or identifiers require review even when another cell states absence. Read opening/registration/issue dates as metadata, preserving the supported registration-before-opening case.

## 12. Resident history evidence

Associate an isolated ordinal with a law-change annotation only when adjacency is unique under relative font height and observed row pitch. Account for observed ordinals across pages. Preserve established contiguous offsets and unnumbered annotation handling. A remaining history failure caps every extracted field and demo confidence at 0.4 and contributes a review warning. Declared-date and residence checks using those uncertain fields must remain reviewable.

## 13. Exact-shape reproduction and contextual labels

- Preserve every source word box, order, confidence, literal label and page size when reproducing a masked layout. Use obviously fictitious values and balanced arithmetic. A word-shape digest can protect the full projection without requiring access to source documents during tests. Masked prose cannot establish embedded label text. Obtain public label-only context before attributing an unreproduced failure to geometry.
- Payment group labels are scoped after metadata, before the first printed month and above observed component headings. Notice prose can legitimately repeat a group label. Reconstruct horizontal/vertical header fragments only in a comparison view, require all eight component columns in their printed order and retain body-corridor, required-cell, correction-record and arithmetic checks.
- NHIS issue-date selection uses a leading standalone organization/role anchor below confirmation. Later notice prose mentioning the organization is separate evidence. Date fragments may share the confirmation baseline or span lines. Require exactly one entire valid date sequence. Labeled output/request/validity dates cannot supply it. Extra malformed date-shaped words remain uncertainty, including alphabetic date lookalikes.
- Resident page markers can remain reliable after duplicate body history lowers the LocalOcr document confidence to 0.4. The paging exception requires reliable independent classification/marker evidence and solely history/occurred or derived page-completeness failures. External OCR, fallback reasons, unrelated failed fields and other low-confidence values retain review. Preserve history/residence uncertainty independently.

## 14. Acquisition-history coverage evidence

- `자격이력자료` retains `period` and `rows`, with `recent_five_years_covered: true | false | null`, `coverage_basis: query_period | full_history | history_rows | undetermined`, `coverage_years` and `period_label_present`. LocalOcr must preserve the extractor's null; a failed boolean validation does not replace it.
- A readable explicit query period determines coverage using the requested cutoff and issuance date. An observed unreadable/conflicting period label requires review even when rows extend beyond the cutoff. Row-based positive evidence retains the existing helper's behavior; insufficient row-only evidence is unknown.
- **Inference (추정):** a recognized NHIS form with no query-period label, a geometrically valid table-ending 이하여백 and every existing form/history check passing represents complete history. This supports recent coverage even when the earliest acquisition is newer than the cutoff. The supporting evidence is the absent period cell and explicit blank-table ending; it is not an independently verified issuer guarantee. Missing marker or incomplete structure never establishes this inference.
- `NHIS_HISTORY_PERIOD_UNREADABLE` is review-only. Structural failures retain the earlier `REQUIRED_FIELD_UNREADABLE` review gate. Only a sufficiently readable insufficient explicit period can produce `NHIS_HISTORY_PERIOD_MISSING` FAIL and reissuance guidance. Legacy negative/no-period results may retain the missing code for compatibility, but severity and guidance must be review/manual inspection.
- Markerless legacy JSON retains prior true booleans and positive date recalculation, including old empty-period representations. New evidence is recalculated for the actual requested year count where its basis is a period or rows. Missing/malformed/contradictory evidence must not become stricter than the prior result or establish an automatic rejection.
- Regression checks must cover complete recent history with one gap/current blank loss, missing/out-of-table/ambiguous markers, malformed structure, insufficient/readable and unreadable explicit periods, old positive text/image histories, old JSON and low-confidence short periods. Keep prior snapshot digests for pre-existing fields while separately asserting additive JSON keys.

## 15. Payment adjustment and header recovery

- Government payment adjustment separation requires exactly one whole label equal to `nhis_payment_gov.SETTLEMENT_LABEL` (`연말정산`), in a distinct bounded row after month twelve and before the observed sum. Require certain label/cell observations, all required health/care cells, valid optional cells and no unexplained row words. Unknown, duplicate, partially read or misplaced adjustments remain incomplete. Whitespace variants and substring matches are not exact label evidence.
- Keep adjustments internal. Their eight component values contribute only to the corresponding column equations and paid grand total. They never enter `월별납부내역`, monthly billed maps, the three-month premium average or missing-month replacement. A nonzero adjustment cannot establish a missing monthly cell or override independent period conflict.
- Header-edge recovery (C2) is held by user direction. Retain the original top-edge component band. Do not restore center-based overlap selection merely because independent paging exists.
- Split at most one proximity-fused component pair. Require all nine full expected labels in order, certain observations and exactly one whole-fragment assignment whose centers agree with independently observed persistent body corridors. Missing/extra/swapped labels, true merged observations, competing assignments and missing/ambiguous corridors remain incomplete. Do not change shared layout tolerances, infer labels or fall back from an incomplete government form to legacy.
- Preserve `payment_period.collect`, independent conflict/unreadable evidence and arithmetic-backed zero correction. Do not discard low-confidence out-of-range positives. Normal text uploads and forced batch OCR use different word sources; text references are not merged into batch verdicts.
- Required regressions: exact/unknown adjustment labels; nonzero/zero adjustment arithmetic and unchanged monthly averages; missing required adjustment/month cells; individual arithmetic/grand-total faults; clipped/fused headers at multiple scales; ambiguous/absent corridors; actual image-PDF uploads; text/forced-own routing and complete-table period-conflict precedence. Add authored fixtures, never private dumps or copied source coordinates.


## 12. Independent file quality

Reading/identity/history uncertainty does not downgrade a separately measured original-resolution defect. The demo upload boundary treats LOW_IMAGE_QUALITY as FAIL while keeping LOW_OCR_CONFIDENCE review-only. Scalable text pages and unknown measurements cannot establish that defect. Preserve additional-page form scope and all other certain findings; see failure-filtering.md sections10–11 for daily selected-history completeness, quality provenance and full blocker-message contracts. This does not modify engine/ rules or income/age/work thresholds.


## 16. Payment paging and table-completeness fallback

### Scope / trigger

NHIS_PAYMENT only, in both own and text conversion through `_from_nhis`. Preserve other extractors, period reconciliation, income semantics and upload persistence. C1 exact adjustment and C3 unique cluster splitting remain; C2 stays held.

### Signatures

`payment_paging.collect(pages, uploaded_page_count=...)` emits `납부쪽표기자료`; `payment_completeness.collect(pages, extraction)` emits `납부표완전성자료`. `_check_payment_paging` validates them at `check_document` after ordinary assessment and before quality finalization. No new request parameter or database migration.

### Contracts

- Folios use only whole source observations in bounded upper/lower margin cells outside the table. Support slash/fullwidth-slash positive counters, optional spaces and split tokens, no leading zero, one unique candidate and source confidence at least .85. Dates, periods, money and body fractions are not adopted. Identify connected whole-row date/money token runs before horizontal division; never turn a split date suffix into a counter. A distant independent counter on the same row must remain eligible. If the table ending is unreadable, do not search a purported footer below it.
- A folio never establishes PASS, including 1/1. Excluding the paging-review finding requires a READABLE nonconflicting printed query range, every requested and printed-range month, actually observed printed total(s), existing arithmetic validations, and issue information read from the received source.
- Completeness evidence binds the original monthly map, issue date and controlled financial-field representations (including observed totals). Validate digit-string values and require current fields to match the source proof; stale arithmetic flags cannot authorize changed/corrupt amounts or dates. Government proof requires all eight column sums, paid total, headers/columns, sum row and numeric checks. Legacy arithmetic's vacuous `not totals` success is insufficient; require an observed billed total, and validate an observed paid total too.
- Both inspected codebases retain exactly one replacement file per explicit slot. That file is the slot's complete received set. Complete, high-confidence, consistent printed totals greater than physical file pages establish PAGES_INCOMPLETE FAIL, independently of table/issue success. A later upload replaces the first and is judged from the remaining file. Never aggregate a batch folder into that set. Conflicting totals, invalid metadata or uncertain counters retain REVIEW. Selected same-form counts remain separate for attachment/fallback safety.
- Missing historical paging evidence preserves compatibility; fresh malformed/unknown evidence retains review. Paging review is manual-inspection only and is not essential-field/quality failure evidence. Existing unrelated confirmed failures survive.

### Validation / error matrix

| Evidence | Payment paging outcome |
| --- | --- |
| Full table + confirmed period + printed matching totals + read issue fields; marker absent/unreadable/1/1 | No paging finding; retain all other checks |
| 1/1 but incomplete table | REVIEW |
| Missing/conflicting period, missing target month, absent/mismatching total or unread issue fields | REVIEW |
| Reliable consistent printed total exceeds physical pages in retained slot file | PAGES_INCOMPLETE FAIL, never waived by complete table |
| Conflicting totals / duplicate current markers / malformed metadata | REVIEW |
| Date/period/money/body fraction | Not adopted as a counter |

### Good / base / bad cases

Good: a markerless balanced table with confirmed range and source issue date retains its previous assessment. Base: the unchanged synthetic split-page defect is PAGES_INCOMPLETE FAIL in both native own and reference. Bad: waive uncertain query dates with twelve rows, use 1/1 as completeness, or use files from a batch directory as one applicant's received set.

### Required tests

`test_payment_paging_refinement.py` in engine/backend covers expanded margins, formats, dates/money/body exclusion, unknown table ending, required issue-only last-page omission, misread 1/1, split-file non-FAIL, period conflict/unreadability, totals conflicts, missing printed sum, stale amount/date proof and actual own/text PDFs. Preserve prior tests pending an exact approved expectation-impact list. Run all four regression groups plus unchanged 410-pair original-baseline comparison; any new negative PASS stops work.

### Wrong versus correct

Wrong: aggregate unrelated batch-folder files into an upload slot. Correct: the explicit-slot replacement contract makes its retained file the complete received set; require reliable consistent printed excess before FAIL. Wrong: existing arithmetic_complete=True survives changed monthly fields. Correct: validate and bind original source-derived monthly values and issue date before excluding paging review.

## 17. Resident continuation table recovery

### Scope / trigger

Resident abstracts whose continuation headers are separated into nearby OCR lines. Preserve shared OCR grouping, local model assets, legacy same-line tables and existing page policy.

### Signatures

`resident_abstract._table_bounds(lines, *, allow_split=True, corroborated=False)` retains the default callable contract. `ResidentAbstractResult.history_table_issues` is a default-empty list of fixed reason codes. No API/DB migration.

### Contracts

- Recovery requires observed number/address/date-or-holder header categories in ordered column regions, bounded vertical distance (at most 3.5 page-height points and three median glyph heights, adjacent relevant lines at most 1.5 heights), and matching independent ordinal/address/report-date rows. Two complete rows are required by default; one requires an immediately preceding read table and compatible consecutive markers with the same total.
- Parse candidate pages into temporary state before merging. Match observed ordinals and date cells to the parsed rows; do not append an unread candidate to the prior address. Preserve existing memo numbering and blank-page exclusions. `_table_end` shares the established military-section/blank-space/footer boundary between detection, split-header search and omission-risk evidence; later unrelated sections cannot support recovery or review.
- Unrecovered structured evidence emits `TABLE_NOT_FOUND`; an otherwise consistent legacy continuation with unread date-cell evidence emits `ROWS_UNREADABLE`. Header-free suspicion requires multiple aligned regional-address/ordinal/date rows. A compact partial header plus an aligned regional-address row supports review only.
- `history_tables_readable=False` is added for new issues or an existing counted empty-table page. Exclude this new check from the legacy global confidence cap; cap history/count/current-address fields instead. The direct engine consumes its accompanying warning; the adapter retains the exact existing `EMPTY_PAGE` reason for already detected empty tables. Existing number/date defects retain their established global confidence policy.
- `_from_resident` extends `주소이력불확실사유`, sets `주소이력상태=불확실`, and suppresses residence-derived transfer/count/region/history-presence values. Independently verified identity, issue-date and page FAIL evidence remains usable. The existing `ADDRESS_HISTORY_INCOMPLETE` finding is review-only; FAIL retains precedence.
- Date-value concatenation is not introduced. Fragmented/conflicting/unread report-date cells are uncertainty; never substitute lookalike characters or invent missing components.
- Diagnostic observers must preserve public extractor `*args, **kwargs`, record invocation before calling and re-raise failures. Do not wrap private bounds/row helpers with fixed signatures or equate their call counts with pages/committed rows: split recovery performs internal probes. Count committed entries by `HistoryEntry.page`; keep telemetry errors distinct from engine errors and retain closed, value-free output schemas.

### Validation / error matrix

| Evidence | Outcome |
|---|---|
| Compact ordered split header and complete aligned rows | Recover observed entries; retain ordinary assessment |
| Structured continuation but failed recovery / unexplained date cells | No speculative page merge; scoped history uncertainty and review |
| Independent confirmed identity/date/page failure plus new history issue | Preserve FAIL and its code |
| Unrelated prose/table, scattered labels or dates without address-row geometry | No new history issue; retain existing page assessment |

### Good / base / bad cases

Good: eight entries plus two recovered continuation entries. Base: normal one/two-page same-line tables keep their previous results. Bad: concatenate whole-page prose to find labels, treat every extra page as incomplete, or globally lower identity confidence because the address table is unread.

### Required tests

New engine/backend `test_resident_history_continuation.py` covers 8+2, single corroborated row, split labels, proximity boundaries/scaling, ambiguous/partial tables, date fragments/lookalikes, attachments, old ordinal/page protections and combined independent failures. Keep previous expectations unchanged; run full suites/scenarios/frontend and identical synthetic before/after measurement, reporting all status transitions without document keys.

### Wrong versus correct

Wrong: eight sequential parsed rows establish completeness after an unread second table. Correct: independent continuation evidence requires recovery or explicit review. Wrong: new uncertainty globally caps issue-date confidence. Correct: scope the cap to history and preserve independent FAIL precedence, including the existing history-limited page-confidence exception.


## 18. Insurance workplace-name consistency

### Scope / trigger

Fresh government24/portal insurance extraction, its local adapter, document review and independent work-evidence trust. No production name correction, OCR retry, shared layout change, database migration or historical-result backfill.

### Signatures

`insurance_4.extract(pages, today=None)` and `InsuranceRow` retain existing constructor behavior with default-empty internal provenance. `insurance_workplace.comparison_key(str)` is comparison-only NFC plus collapsed whitespace. `proof(rows_json, groups)` and `name_review(fields)` own the local typed review envelope shared by document assessment and work trust.

### Contracts

- Keep selected name/management words and actual transformed name fragments/join internally. Preserve existing per-form fragment selection, normalization and stored strings. Per-row name confidence/position precision never caps independent identity/date confidence. Exact name-word boxes are preferred; fused observations remain coarse.
- Compare active nonempty names only under an exact observed 11-ASCII-digit management key. Require clean allowed source separators, finite non-boolean minimum management score >= .85, unique confident ordered observed headers and independent bounded number/name allocation. Exclude fused number/name observations, crossing/ambiguous cells, fallback coordinates alone and unsupported forms. Taller text-layer glyphs use an observed-header band scaled to glyph height; retain legacy parsing anchors and prove comparison allocation independently from observed labels. No majority, similarity, punctuation removal or Hangul correction.
- Add `사업장명칭상태=불확실`, `사업장명칭불확실사유=SAME_MANAGEMENT_NAME_CONFLICT`, `사업장수상태=미확정` on reliable conflicts; otherwise fresh count state is `명칭목록기준`. Preserve exact first-occurrence name-list contents. The direct engine receives the fixed reason as a warning; no structural validation is added.
- `사업장명칭불확실근거` is local JSON `{version:1,rows_sha256:<byte-separated SHA-256 hex>,groups:[[row indices],...]}`. Bind the existing exact serialized membership payload, active same-number/non-equivalent-name relation and current first-occurrence list. Reject malformed/duplicate/bool/out-of-range indices, stale digests, missing/unknown states and mismatching lists. Byte-separated hex cannot resemble an RRN and survives existing `mask_data`; it is never external summary input. This is observational binding, not authoritative spelling proof.
- Accepted insurance documents with a valid envelope receive review-only `INSURANCE_WORKPLACE_NAME_INCONSISTENT`. Independent confirmed FAIL retains precedence. Never trigger from warning text alone or emit an unrelated generic LOW_OCR finding.
- The work-trust exception requires an actual insurance type, stored NEEDS_REVIEW, matching valid proof and a nonempty list of complete string-typed findings whose every code is the new code and every severity is NEEDS_REVIEW. Retain all identity, birth, confidence, quality, structure, validation, issue-date and acquired-row guards. MET/NOT_MET may remain independently established; stored document review is unchanged. Keep existing applicant submission policy: hidden internal work FAIL does not itself block submission, and must remain FAIL in the stored review/officer result afterward.
- Production path adds zero OCR calls. The standalone synthetic crop tool has no document-path input; four authored rows, original and predeclared 2x/1.1-contrast variants, <=1 MP each, eight serial region calls with a five-second call budget. Record every correct/wrong/empty/error/timeout/high-score error, disagreement and cold/warm latency; never apply candidates or remove review.

### Validation / error matrix

| Evidence | Result |
|---|---|
| Reliable same number + substantive different names | Scoped review; original names retained |
| NFC/collapsed-space equivalents | No new spelling conflict |
| Weak/invalid/fused/ambiguous/missing number or observed columns | No inferred group; existing checks retained |
| Name-only typed review + independently complete work evidence | Preserve MET or NOT_MET and overall review/FAIL |
| Mixed/malformed findings, stale proof, weak identity/date/quality/structure | No work-trust exception |
| Certain independent failure plus name conflict | Keep FAIL |
| All rows share the same plausible wrong spelling | Undetectable by this consistency check |

### Good / base / bad cases

Good: three active rows share a trusted number but differ in one Hangul character; request original-cell review without selecting a majority. Base: ordinary matching government24/portal names keep old membership/date/validation behavior. Bad: repair a high-score spelling guess or treat equal numbers as a proven business identity.

### Tests required

New engine/backend `test_insurance_workplace_consistency.py`, engine `test_insurance_workplace_crop_study.py`, backend work-continuity, summary and submission suites cover A–N, exact score boundaries/nonfinite/bool scores, ASCII/separators, observed versus fallback columns, source stages, fused exclusion, actual synthetic PDFs, direct-engine/adapter findings, confirmed FAIL, document_fact, officer review and real submission, stale state, scoped confidence and zero added OCR. Include a constructed digest/RRN collision through mask_data. Keep all old expectations, frozen refs and synthetic corpus truth unchanged; compare 410 original pairs and both G sets before/after.

### Wrong versus correct

Wrong: any one allowed review finding bypasses all other findings; a plain hash happens to be redacted, silently losing work evidence. Correct: every complete finding is name-only, current source proof matches and survives masking, and all independent trust guards still apply.

## Resident explicit issue-label recovery (2026-11-30)

Keep the measured upper-right Korean-date reader unchanged. Only when it has no date and the upper title identifies a resident abstract, accept exactly one complete observed line starting with an existing issue label (발급일/발급일자/발행일/발행일자/발급년월일/교부일자), followed only by a valid numeric or Korean date. Every word must score at least .85. Count damaged/competing labeled lines before validation; never select a valid subset, an address-history date, a prose example or a guessed character. Retain source words/bbox and existing cross-page/date confidence checks. A recovered date does not waive the resident auto-PASS hold, history uncertainty, independent FAIL or identity policy.

`test_resident_issue_label.py` covers positive recovery, ambiguous/invalid/prose/no-label negatives, unchanged legacy dates and distinct requester/subject fields. Requester identity must never fill missing subject fields. The original generic qualification reader remains unchanged: only the notification contract selects its dedicated subscriber cells; do not add first-name/date matching for the development corpus.

### NHIS qualification and payment checks (2026-12-18)

- On supported qualification forms, compare each member's acquisition date with that member's date of birth and the verified issue date, inclusive. A conflict fails `household_acquisition_dates_valid`, withholds the entire household list and count, and routes the case for review. Report the affected row numbers without personal values. Do not substitute the request date or expiry.
- On the government payment form, if the usual header search fails, two distinct group labels with a small vertical offset may justify a second search for the nine exact headings. Require the full month sequence, legible labels, original column boundaries and unchanged arithmetic checks. Do not infer a missing heading.
