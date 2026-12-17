# Backend Development Guidelines

> Best practices for backend development in this project.

---

## Overview

This directory contains guidelines for backend development. Fill in each file with your project's specific conventions.

---

## Guidelines Index

| Guide | Description | Status |
|-------|-------------|--------|
| [Directory Structure](./directory-structure.md) | Module organization and file layout | To fill |
| [Database Guidelines](./database-guidelines.md) | ORM patterns, queries, migrations | To fill |
| [Error Handling](./error-handling.md) | Error types, handling strategies | To fill |
| [Quality Guidelines](./quality-guidelines.md) | Code standards, forbidden patterns | To fill |
| [Logging Guidelines](./logging-guidelines.md) | Structured logging, log levels | To fill |
| [Income and age eligibility](./income-eligibility.md) | Tri-state membership, exact income bounds, age and final-review consistency | Active |
| [Applicant submission](./applicant-submission.md) | Public reupload allowlist, neutral statuses, shared server submission checks | Active |
| [One backend for both frontends](./unified-backend.md) | Linked run topology, applicant projection boundary, stored-verdict test rule | Active |
| [Access control](./access-control.md) | Owner cookie on applicant routes and originals, officer login, middleware order, test helpers | Active |
| [Confirmed failure filtering](./failure-filtering.md) | Upload certainty, provisional continuity and submission blockers | Active |
| [Document OCR and Form Contracts](./document-form-contracts.md) | Resident-number redaction, coordinate forms, arithmetic, identity and review boundaries | Active |
| [Scanned resident completeness](./resident-scan-completeness.md) | 11-26 temporary no-auto-PASS guard for OCR-read 초본, end evidence, audit field and re-allow conditions | Active |
| [Resident auto-PASS hold](./resident-auto-pass-hold.md) | 11-30 D10 temporary safety measure: no automatic PASS for any 주민등록초본 read from a real file (text layer, own OCR, JBAI) → NEEDS_REVIEW + `RESIDENT_ABSTRACT_MANUAL_REVIEW`; FAIL, fields and applicant scope unchanged; lift conditions | Active |
| [Common OCR parity](./common-ocr-parity.md) | 11-27 common OCR (pipeline, PP-OCRv5 ONNX, 초본 extractor and completeness signals, page integrity) identical in savings-officer and youth; manifest + CI parity test; business rules separate | Active |
| [Text layer visibility](./text-layer-visibility.md) | 11-29 text-layer PDF whose drawn text is not visible on the rendered page (white/covered/opacity 0/tiny/same colour) → confidence 0.4 + `TEXT_NOT_SHOWN`, never auto-PASS; residual limits | Active |
| [OCR resource limits](./ocr-resource-limits.md) | 11-27 CPU·memory guard for own OCR: page images made and released one at a time, MuPDF cache release, no CPU arena, workload limits (pages, pixels, seconds); over a limit the whole document goes to officer review, never a partial read | Active |
| [OCR execution model](./ocr-execution.md) | 11-28 document reads run in one dedicated worker thread per process (not on the event loop): one read at a time, bounded waiting (503 + Retry-After before anything is stored), queue-wait deadline, cancellation that never claims a running read stopped; since the second 11-28 change the read itself runs in one killable worker process (no GIL sharing with the server), with real cancellation, a hard wall-clock stop and a host-wide read limit | Active |
| [Upload journal and crash recovery](./upload-recovery.md) | 11-28 what a forced kill leaves in storage and DB, and the startup recovery that removes only verified leftovers (journal entry of a dead server process + no referencing row in the same DB); everything undecidable is kept and counted | Active |
| [Stored paths never leave the server](./stored-path-exposure.md) | 11-28 response-time scrubbing of storage paths kept in legacy rows, applicant/officer projections, hidden SQL parameters, bounded stored file names | Active |
| [Officer reason projection](./officer-reason-projection.md) | 11-27 response-time mapping of stored stage1 reasons to each document's actual review reason; scan completeness vs OCR confidence; audit origin | Active |
| [Officer supplement requests](./officer-supplement.md) | 12-15 두배적금 officer supplement request (bundle B1): Review columns, criteria trigger, CAS endpoint, derived states, applicant-side contract | Active |
| [Officer list sheet export](./officer-sheet-export.md) | 12-15 두배적금 officer list as a standard-library xlsx (bundle B3): list scope reuse, default columns without originals or form values, city/province only, two-file P4 allowlist | Active |
| [Officer arrears check](./officer-arrears.md) | 12-17 두배적금 monthly deposit check (bundle B4): roster file × bank deposit file (xlsx/CSV only), aside-worker reading, match order account → name+birth → name, statuses, no storage, sheet in the response, own P4 allowlist | Active |
| [Applicant cancellation](./applicant-cancel.md) | 12-17 applicant cancels from 마이페이지 until an officer saves approve/reject: status `cancelled` + `cancelled_at`, nothing deleted, hidden from every officer path via `SUBMITTED_STATUSES`, A3 re-verification starts a new application | Active |
| [Synthetic officer seeding](./officer-demo-seeding.md) | Fixed samples, demo-only ownership, idempotence and safe cleanup | Active |
| [Demo stage-two seeding](./seed-application.md) | Guarded developer CLI, shared validation, ownership cleanup and same-tab upload restoration | Active |
| [Private case verification](./verify-cases.md) | Shared upload assessments, ignored manifests, value-free snapshots and signed regression differences | Active |
| [Value-free batch assessment](./batch-assess.md) | Resumable per-document JSONL, local engines, policy-separated summaries and synthetic-only verification | Active |
| [Payment structure dump](./payment-structure-dump.md) | Exact constant-label masking, provider geometry, scoped value-free diagnostics and synthetic verification | Active |
| [DocumentAI measurement](./documentai-measurement.md) | Own-only observation, exact/CER denominators, synthetic matrix and private silver-reference safety | Active |
| [OCR baseline measurement](./ocr-baseline.md) | Page OCR/field agreement, symmetric masking, payment tables and private resumable metrics | Active |
| [Own adapter diagnostics](./own-adapter-diagnostics.md) | Original extraction/replay, conservative cause evidence, closed outputs and explicit denominators | Active |
| [Officer AI summary](./officer-summary.md) | 전북AI 종합의견: allowlist projection, scrubbing, grounded check points, rule fallback, cache | Active |
| [Per-document timing](./doc-timing.md) | Production upload path, delegation-only stage wrappers, cold start, warm-up/repeat statistics and value-free outputs | Active |
| [Classification recovery diagnostics](./classify-recovery-diag.md) | Existing-result crosstab, LocalOcr exit and cause codes, shadow-only candidate rules and value-free outputs | Active |
| [Blind label review](./label-review.md) | Localhost-only blind labeling for B/C, fixed samples, code-only labels and Clopper-Pearson summary | Active |

---

## How to Fill These Guidelines

For each guideline file:

1. Document your project's **actual conventions** (not ideals)
2. Include **code examples** from your codebase
3. List **forbidden patterns** and why
4. Add **common mistakes** your team has made

The goal is to help AI assistants and new team members understand how YOUR project works.

---

**Language**: All documentation should be written in **English**.

- [Review integrity and household discovery](./review-integrity.md): lifetime DML guards, cross-application preservation, mixed-version tests and seed retention.

- [Unverified OCR downstream facts](./unverified-ocr-facts.md): preserve raw readings; block uncertain scoring, cross-document identity, cross-application linkage and summary assertions; annotate historical score sources without DB backfill.

- [Address history certainty](./address-history-certainty.md): distinguish explicit absence from unobserved PDF history without weakening independent FAILs or D10.

## D10-b PDF source certainty

See [Nonresident PDF source certainty](./nonresident-text-pdf.md) for text-PDF holds, historical reuse and response projections.
