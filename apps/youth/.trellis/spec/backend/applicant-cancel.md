# Applicant self-cancellation (My Page)

## 1. Scope / Trigger

12-17 user decision: an applicant can cancel their own application from My Page,
for the employment package (`job_package`) and every generic posting
(`posting_<id>`). The same contract exists in savings-officer for double savings.

- Cancelling is a state change, not a deletion. A submitted application always
  has a Review row, and the review write guards forbid deleting it
  ([review-integrity](./review-integrity.md)). Documents, consents, written-form
  archives and supplement files also stay.
- Allowed until an officer saves approve or reject (`decided`). Drafts,
  submissions, holds (`reviewing`) and open supplement requests can be cancelled.
  The application period does not matter.
- Cancelled applications are hidden from officers (user decision).
- Retention and destruction of cancelled records is an institutional decision
  that has not been made yet. Nothing is removed automatically.

## 2. Signatures

- `models.py`:
  - `STATUS_CANCELLED = "cancelled"`
  - `SUBMITTED_STATUSES = (submitted, reviewing, decided)`: the only statuses officers see.
  - `CANCELLABLE_STATUSES = (draft, submitted, reviewing)`
  - `CANCELLED_OFFICER_MESSAGE`
  - `Application.cancelled_at: Optional[datetime]`. `_add_missing_columns` adds it to old DBs at startup.
- `POST /api/applications/{id}/cancel` (`api/review.py: cancel`): `@guarded_write` + `@transactional_write`, no body.
- `api/review.py: cancel_state(app)`: the `cancelled_at`/`can_cancel` pair, shared by the built-in and generic `/status`.
- `api/officer.py: require_officer_visible(app)`: per-application officer guard.

## 3. Contracts

- 200 `{application_no, status: "cancelled", cancelled_at: ISO seconds, message: "신청을 취소했습니다."}`.
  Repeating the request returns the first `cancelled_at` (retry after a lost response).
- `/status` (built-in and generic) adds `cancelled_at` (ISO or null) and
  `can_cancel` (status in `CANCELLABLE_STATUSES`). When cancelled:
  - every progress step is `todo`
  - `result_notice` is "취소한 신청입니다. 이 신청은 심사하지 않습니다."
  - `first_come`, `supplement` and `subsidy` are null
  - documents and consents are still listed
- Hidden from officers:
  - `_load_entries`: list, queues, quota, posting counts
  - `_incoming_household_warnings` sources and `_link_overlapping_households` candidates
  - `_queue_position`: first-come order moves up
  - `_unchecked_numbers`
  - `validate_bulk_decisions`
- Officer per-application routes answer 404 with `CANCELLED_OFFICER_MESSAGE`:
  - detail, reasons, reason-explanation
  - decision, bulk decision: checked inside the decision write
  - supplement request, supplement-file view
  - generic detail, checks, decision, written.pdf, page.png
  - officer inline reads of `/api/files/*`, `/api/applications/{id}/forms*` and
    identity-pledge: blocked in `generic_access.py` unless the same browser is
    also the owner
- `resume.py` finds only `SUBMITTED_STATUSES`, so a cancelled application is never offered to reopen.
- Existing draft-only write guards refuse all applicant writes after
  cancellation (PATCH, consents, doc-context, subsidy items, uploads, submit).
  Their messages are unchanged.

## 4. Validation & Error Matrix

| Condition | Result |
|---|---|
| draft / submitted / reviewing, owner | 200, status `cancelled`, `cancelled_at` set, Review untouched |
| already cancelled, owner | 200 with the original `cancelled_at` |
| decided (approve or reject) | 409 "담당자 결정이 끝난 신청은 취소할 수 없습니다. 문의처로 연락해 주세요." |
| missing or other owner's cookie, officer session only | 403 (ownership middleware) |
| unknown id | 403, the same answer as another owner's application |
| officer route on a cancelled application | 404 `CANCELLED_OFFICER_MESSAGE` |
| bulk decision including a cancelled id | 404, and no row of the batch changes |

## 5. Good/Base/Bad Cases

- Good: a held application is cancelled. An officer then saves a decision from a
  screen opened earlier, with the current revision, and gets 404. The status stays `cancelled`.
- Base: a draft is cancelled. The applicant later starts a new application; the
  old one stays as a record.
- Bad: deleting the application or its Review on cancellation (guards abort it,
  and the audit trail is lost), or letting officer views keep a cancelled row by
  filtering with `status != draft`.

## 6. Tests Required

`demo/backend/tests/test_applicant_cancel.py` (CI required, `shared` list):

- draft cancel and idempotent retry; `/status` fields
- submitted and held cancel: Review dict and all seven guards identical, original still visible to the owner
- approve and reject → 409, status unchanged
- stranger, other owner and officer-only clients → 403
- every officer route → 404 with the message; list, queues and the bulk batch unchanged
- decision-then-cancel (409) and hold-cancel-decide (404) ordering
- applicant writes after cancel refused by the draft guards (asserting the refusal messages)
- first-come position skips cancelled applications
- generic posting: review, checks, decision, written.pdf, list, posting count and originals hidden; the owner still sees originals
- household overlap ignores a cancelled candidate; an incoming warning disappears when its source is cancelled
- an old DB gains `cancelled_at`

## 7. Wrong vs Correct

Wrong: treating "not a draft" as "submitted".

```python
select(Application).where(Application.status != STATUS_DRAFT)  # cancelled rows reach officers
```

Correct: positive list.

```python
select(Application).where(Application.status.in_(SUBMITTED_STATUSES))
```

Wrong: checking cancellation before the decision transaction, then writing.
Correct: re-read the row inside the same `BEGIN IMMEDIATE` write
(`_apply_decision`, `cancel`), so whichever commit comes first wins.
