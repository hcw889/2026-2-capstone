# Officer supplement requests (두배적금, bundle B1)

## 1. Scope / Trigger
- Trigger: a new officer API, new `Review` columns (DB schema change applied to existing DBs at startup), a new criteria field and a cross-layer contract with the applicant side (bundle A). Introduced 2026-12-15 (PR #68 backend, #69 officer UI).
- Applies to `api/officer.py` (endpoint, detail and list projections), `rules/supplement.py`, `rules/programs.py` (`supplement_trigger`, `supplement_days_note`), `rules/criteria.py` (supplement block), `models.Review` (supplement columns), and the applicant-side readers in `api/review.py` / `api/documents.py` (owned by bundle A, see the task contract `.trellis/tasks/12-15-officer-bundle-b/보완_계약.md`).
- Officer UI rules (status line, request form, list chip, `ReviewDraft.adoptOwnWrite`) live in [frontend/officer-documents.md](../frontend/officer-documents.md).

## 2. Signatures
- `models.Review` (all nullable; `_add_missing_columns` adds them to an existing DB, no backfill):
  - `supplement_deadline DATETIME` (existing, reused)
  - `supplement_targets_json JSON` — `[{slot_key, label, reason, document_id}]`
  - `supplement_requested_at DATETIME`, `supplement_requested_role VARCHAR`
  - `supplement_submitted_at DATETIME` — written by the applicant side
  - `supplement_history_json JSON` — previous requests, append-only
- `ProgramConfig.supplement_trigger: Literal["submission", "officer"] = "submission"`, `ProgramConfig.supplement_days_note: str | None = None`. `double_savings`: `supplement_days=None` (off), trigger `officer`, note `데모 추정치`. `job_package`: 7 days, trigger `submission`.
- `rules.criteria.supplement_for_application(app) -> {"allowed": bool, "days": int | None, "trigger": str, "days_note": str | None}`.
- `rules/supplement.py`: `supplement_state(review, now=None) -> "none" | "open" | "expired" | "submitted"`, `stored_targets(review)`, `officer_supplement_view(review, policy, now=None)`, `history_entry(review)`, `countdown(deadline, now=None)`, `SUPPLEMENT_REQUEST_ROLES = {"city"}`, `MAX_TARGETS = 10`, `MAX_REASON_LENGTH = 300`.
- `POST /api/officer/applications/{id}/supplement-request`, body `{expected_revision: int, role: str, targets: [{slot_key: str, reason: str}]}` (`extra=forbid`) → `{application_id, revision, supplement}`.

## 3. Contracts
- Policy source: `allowed` and `days` come from the application's criteria version; `trigger` and `days_note` always come from the current program config (`read_criteria` overrides stored values) because they describe the program's process, not a versioned value.
- Enabling: the province role sends `PUT /api/officer/programs/double_savings/criteria` with `supplement {allowed: true, days: N}`. Only applications created afterwards use the new version. Disabling is another version with `allowed: false`; criteria rows are never deleted.
- State is derived, never stored:

| State | Condition |
|---|---|
| `none` | `supplement_requested_at` is null |
| `open` | requested, `supplement_submitted_at` null, now < `supplement_deadline` |
| `expired` | requested, not submitted, now ≥ deadline |
| `submitted` | `supplement_submitted_at` set |

- A request is one `review_revision.update_review` CAS write (revision +1): targets (label from `checklist_for(app)` upload slots, current document id or null), `requested_at = now`, role, `deadline = now + days`, `submitted_at = null`, and the previous request appended to history when one existed. It never changes `Application.status`, the officer decision or memo, verdict statuses or scores.
- Detail `supplement`: `trigger=submission` keeps the legacy countdown shape (`days, deadline, days_left, hours_left, expired, notice`); `trigger=officer` returns null without a request, otherwise `officer_supplement_view` (adds `state, targets, requested_at, requested_role, submitted_at, days_note`). Detail `supplement_policy`: `{allowed, days, trigger, days_note, can_request, request_roles, slots: [{slot_key, label, document_id, required}]}`; `can_request` = officer trigger and allowed, role in `SUPPLEMENT_REQUEST_ROLES`, decision not approve/reject, state ≠ open. List rows add `supplement_state` and `supplement_deadline` (null unless state ≠ none).
- Applicant side (bundle A contract): set the submission-time deadline only when `trigger == "submission"`; keep the `/status` supplement shape `{days, deadline, days_left, hours_left, expired, targets: [{label, reason}], notice}` and read targets from `stored_targets`; allow re-upload only for target slots while `open`; record submission with `update_review(..., supplement_submitted_at=now)` on the same Review row.
- Before bundle A merges, applicants see nothing new: the current `_supplement` derives targets only from submission blockers (missing required uploads, applicant re-upload findings), which a submitted application cannot have.

## 4. Validation & Error Matrix

| Condition | Result |
|---|---|
| Unknown role value | 400 |
| Role not in `SUPPLEMENT_REQUEST_ROLES` (default only `city`) | 403 |
| Application missing or draft | 404 |
| No Review row | 400 |
| Criteria not allowed, trigger ≠ officer, or days not a positive int | 409 `SUPPLEMENT_NOT_ALLOWED` |
| Officer decision approve or reject | 409 `SUPPLEMENT_AFTER_DECISION` |
| A request is `open` | 409 `SUPPLEMENT_ALREADY_OPEN` |
| 0 or > 10 targets, duplicate slot, slot not in the checklist, blank or > 300-char reason | 400 (server sentence) |
| Unknown body field | 422 |
| `expected_revision` missing | 428 `REVIEW_REVISION_REQUIRED` |
| Stale `expected_revision` | 409 `REVIEW_REVISION_CONFLICT`; nothing written |

## 5. Good / Base / Bad Cases
- Good: a 두배적금 application created after the enabling criteria version, opened in the city role, requests two slots with reasons; detail shows `open` with D-7 and the list chip shows `보완 D-7`; a later hold decision saves with the next revision.
- Base: an application on the default version shows the fixed no-supplement warning, `can_request` false, and the endpoint answers 409 `SUPPLEMENT_NOT_ALLOWED`.
- Bad: enabling 두배적금 with the submission trigger (every NEEDS_REVIEW submission would start a deadline) or letting a bulk decision path create requests without per-document reasons.

## 6. Tests Required
- `demo/backend/tests/test_officer_supplement_request.py` (CI required): default criteria refuse and keep the no-supplement view; enabled request stores targets, deadline and revision +1 without touching status, decision or verdicts; 428 / 409 / 403 / 400 / 422; open request blocks a second one; hold keeps requests possible and approve blocks them; a new request after submission or expiry keeps history; a legacy review table gains null columns and keeps values; applicant responses never carry request columns or reasons.
- `run_p5_scenarios` keeps the job-package countdown (`days == 7`, deadline equals the stored deadline).
- Frontend: `tests/supplement-model.test.ts`, `tests/officer-supplement-draft.test.ts`.

## 7. Wrong vs Correct
#### Wrong
- Add `supplement` to `DECISIONS` and reuse the decision and bulk flow: a later approve or hold overwrites the request, and bulk requests have no per-document reasons.
- Store the state in a column, or add a new `Application.status` value: submission locks, MyPage progress and list queues all read status.
- After its own request the officer screen calls `check()`: the +1 revision looks like another writer and closes the conflict gate.
#### Correct
- Dedicated Review columns plus a dedicated CAS endpoint; derive the state with `rules/supplement.py`, which the applicant side imports instead of recomputing.
- Adopt the officer's own write only when the revision advanced by exactly one with an unchanged decision and memo (`ReviewDraft.adoptOwnWrite`).
