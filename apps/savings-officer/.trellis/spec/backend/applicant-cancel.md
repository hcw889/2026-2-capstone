# Applicant cancellation (12-17)

An applicant cancels their own 두배적금 application from 마이페이지. The application is **not deleted**: the status becomes `cancelled`, `application.cancelled_at` records when, and every stored record (form values, documents and files, consents, Review with its write guards) stays. Officers no longer see it. The youth app follows the same contract (`apps/youth/.trellis/spec/backend/applicant-cancel.md`).

## 1. Scope / Trigger

- New applicant route, a new application status, a new `application` column (added at startup by `models._add_missing_columns`), and a projection change on every officer path that meant "submitted" by `status != draft`.
- User decisions (12-17): cancel is allowed until an officer saves approve or reject; cancelled applications are hidden from officers; the same person re-verifying starts a new application; no deletion.

## 2. Signatures

- `models.STATUS_CANCELLED = "cancelled"`; `Application.cancelled_at: Optional[datetime]`.
- `models.SUBMITTED_STATUSES = (submitted, reviewing, decided)`: the only statuses an officer path may read.
- `models.CANCELLABLE_STATUSES = (draft, submitted, reviewing)`.
- `POST /api/applications/{id}/cancel` in `api/review.py` (`cancel`), decorated `@serialized_application_write` + `@transactional_write` like `submit`. No body.
- `api/officer.py::_require_visible(app, message)`: 404 for draft and cancelled; cancelled gets `신청자가 취소한 신청입니다({application_no}). 목록을 새로고침해 주세요.`
- `GET /api/applications/{id}/status` adds `cancelled_at` (ISO seconds or null) and `can_cancel` (status in `CANCELLABLE_STATUSES`).

## 3. Contracts

- Response 200: `{"application_no", "status": "cancelled", "cancelled_at", "message": "신청을 취소했습니다."}`. A repeated call on a cancelled application returns the same values (idempotent).
- `/status` for a cancelled application: every progress step `todo`, `supplement` null, `first_come` null, `resubmission.open` false, `result_notice` = `review.CANCELLED_NOTICE`.
- Officer side: list (`_load_entries`), sheet export, AI summary queue (`officer_summary._queue`), incoming household warnings, household linking candidates (`review._link_overlapping_households`), first-come position (`review._queue_position`) use `SUBMITTED_STATUSES`. Detail, summary, decision, bulk decision, supplement request, field correction and the authored-form read go through `_require_visible`. The officer supplement-file view returns 404 for a non-visible application, and `/api/files/{id}` returns 404 to officers (no owner authorization on the request) for a cancelled application while the owner keeps opening it from 마이페이지.
- A3: `identity_match.find_existing` skips `cancelled`, so re-verification creates a new application. `/api/applicant/resume` already lists only `submitted/reviewing/decided`.
- There is no applicant-side undo. An operator restores by setting `status` back and clearing `cancelled_at`: `draft` when `submitted_at` is null, `reviewing` when the Review decision is `hold`, otherwise `submitted`.
- Demo identity verification accepts any values, so whoever knows a person's name, birth date and phone can resume (A3) and cancel that person's application. Production needs the certification CI (handoff/31 §7).
- Stored `related_applications` on other Reviews are never rewritten; they may still name a cancelled number, whose detail is then 404.
- Officer UI: the officer frontend never shows server bodies, so `pages/officer/review-save.ts` maps a 404 save to a fixed "신청자가 취소했거나 더 이상 심사할 수 없는 신청이라 저장하지 않았습니다 (404)…" sentence (`tests/officer-review-save.test.ts`). A stale detail load keeps the existing 404 sentence.

## 4. Validation & Error Matrix

| Condition | Result |
|---|---|
| no or other owner cookie | 403 (ApplicantAccess) |
| unknown id | 404 |
| `draft` / `submitted` / `reviewing` | 200, status `cancelled`, `cancelled_at` set, Review untouched |
| already `cancelled` | 200 with the stored `cancelled_at` |
| `decided` | 409 `DECIDED_CANCEL_MESSAGE` |
| any applicant write on `cancelled` (PATCH, identity, consents, uploads, submit, supplement) | 409 (`_require_draft` and `submit` say `취소한 신청…`; job-package subsidy items keep their 400) |
| officer path on `cancelled` | 404 `신청자가 취소한 신청입니다(...)`; list/sheet/summary queue omit it |
| officer decision prepared before the cancel | 404 inside the write transaction; status stays `cancelled`, Review revision unchanged |

## 5. Good/Base/Bad Cases

- Good: submitted, then cancelled; officer list no longer shows it; the person re-verifies and gets a new draft.
- Base: a draft is cancelled before submission; nothing reached officers; records stay for the retention decision (D21).
- Bad: deleting the application or its Review to "cancel" (the write guards forbid it and the audit trail is lost), or checking `status != "draft"` in a new officer path (shows cancelled applications).

## 6. Tests Required

`demo/backend/tests/test_applicant_cancel.py` (CI required, `.github/ci/backend.py` `shared`):

- draft cancel: response keys, row status/`cancelled_at`, data kept, `/status` fields, idempotent repeat, PATCH and submit 409.
- owner cookie required (403, row unchanged).
- submitted cancel: list, sheet and summary queue drop it; detail/summary/decision/bulk/supplement/field-correction 404 with the hidden message; Review dump, document/consent counts and the 7 triggers unchanged.
- parametrized hold (cancellable) / approve / reject (409, status stays decided, still listed).
- decision prepared before the cancel is refused and does not overwrite.
- same person re-verifying after cancel gets a new application (`resumed` null).
- household linking ignores a cancelled candidate (control: linked while submitted).

## 7. Wrong vs Correct

Wrong:

```python
apps = s.exec(select(Application).where(Application.status != STATUS_DRAFT)).all()
```

Correct:

```python
apps = s.exec(select(Application).where(Application.status.in_(SUBMITTED_STATUSES))).all()
```
