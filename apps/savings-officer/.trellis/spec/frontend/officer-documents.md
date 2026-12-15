# Savings officer application views

## 1. Scope / Trigger
Use for this repository's officer-only React entry: the application list (role switch, queue tabs, filters, bulk bar, reason rows), navigation, and inline review detail. Applicant and youth-job UI are absent; retained backend contracts do not authorize exposing their UI again. Program settings/info tabs and the sidebar menu from the 26-2-youth officer UI are intentionally not ported.

## 2. Signatures
- `pages/officer/list-model.ts`
  - `queueOf(row: OfficerRow): 'needs_review' | 'pass' | 'done' | 'rejected'`
  - `queueCounts(rows)` returns `{ needs_review, pass, done, rejected }`.
  - `matchesFilters(row, { search, from, to })` — search matches `application_no` + `name` (case-insensitive); `from`/`to` are inclusive `YYYY-MM-DD` against `submitted_at`.
  - `importanceOf(row)` counts documents needing a look: non-PASS originals plus required documents with `document_id === null`.
  - `sortRows(rows, 'importance' | 'latest' | 'oldest')` returns a new array; it never mutates rows.
  - `firstDocument(row)` returns the first non-PASS original `{ documentId, slotKey }`, else the first original, else `null`.
  - `collectOfficerList(loadPage)` loads every page and keeps the first page's `role` and `scope`.
  - `selectOfficerDocument(documents, documentId, slotKey)` selects an exact ID first; a missing explicit ID must not fall back to another file.
- `pages/officer/tiebreak.ts` — `tiebreakParts(sheet)` turns the backend tiebreak key into display text, or `null` when the key is absent.
- `api.ts` — `fetchOfficerRoles()`, `fetchOfficerList({ role, region?, town? }, page)`, `fetchReviewDetail(id, role = 'province')`, `postDecision(id, decision, memo, role = 'province')`, `postBulkDecision(ids, decision, memo, role)`.
- Canonical routes: `/officer`, `/officer/review/:applicationId?document=:documentId&slot=:slotKey`. Explicit preview uses `mock=1`. The role is kept in `sessionStorage` (`officer-role`), never in the URL.
- `officer-session.ts` — `OFFICER_SESSION_EXPIRED = 'officer-session-expired'`; `officerSessionResponse(path, response)`; `readOfficerSession(): Promise<{kind:'signed-in', expiresAt} | {kind:'signed-out'} | {kind:'unconfigured', detail}>` (throws when the server cannot be reached); `loginOfficer(password): Promise<{kind:'signed-in', expiresAt} | {kind:'rejected', detail} | {kind:'unconfigured', detail}>`; `logoutOfficer()`.
- `pages/officer/OfficerSession.tsx` — `<OfficerSession headerHost={element}>{console}</OfficerSession>`; `App.tsx` passes the `.shell__session` element at the right of the header.

## 3. Contracts
Read the officer list API with `program=double_savings`, `page_size=200`, the selected `role`, and `region`/`town` only when the role requires them (`requires_region` / `requires_town`). Send the same role to detail, decision and bulk-decision calls.

Queue classification is display-only: an officer `decision` of `reject` means `rejected` (반려 tab, placed after 처리 완료); any other decision means `done`; otherwise `ai_status === 'PASS'` means `pass`; every other value (`NEEDS_REVIEW`, `FAIL`, `null`) means `needs_review`. Never write saved verdicts while deriving a queue. Tab counts are computed after search/date filters.

Sorting is client-side within the shown tab. `importance` (default, 중요도순) puts more documents-to-check first, ties by oldest `submitted_at`; `latest` (최신순) and `oldest` (등록순) order by `submitted_at`, with undated rows last. The 사유 toggle shows the importance count. The list has no score column; scores appear in the detail 심사표 panel.

Bulk selection exists only when `role.can_bulk` and a bulk handler are present; the town role renders the checkbox column empty so column positions do not shift. The bulk bar replaces the filter row in place. Reason rows load the detail API on demand and render only stored values: non-PASS documents with their `findings`, required documents with `document_id === null` as 미제출, and application-wide `ai.reasons`. Do not invent explanations or recompute eligibility.

Detail must verify `program_code` before displaying a direct URL. The right panel order is 1 최종 판정 (AI 종합의견 card, AI 제안 vs 담당자 판단, fixed no-supplement warning, application-wide reasons) → 2 신청서 입력 내용 → 3 심사표 (total, tiebreak values, 서식6 with income marked 데모 추정치) → 4 판독 결과 for the selected document → 5 담당자 처리. Step numbers are fixed, so a detail without score items shows 1, 2, 4, 5. Eligibility and exclusion panels stay out until the detail API returns those values.

신청서 입력 내용 (bundle B2, 12-15) renders `application_form` from the detail API: the applicant's form1 values in the paper-form groups 신청인 · 비상연락 · 가구 · 근로 · 계좌 · 기타, one collapsible group each, open by default. The backend (`officer_form_view.application_form_view`) owns labels, order, ISO dates (`YYYY-MM-DD`), list joining and the 10인 이상 head count; the frontend (`form-inputs.ts` `formInputSections`) only trims and shows `null`/blank as 입력 없음. Values are unmasked like the authored form PDF and exist only in the officer response; applicant responses never carry `application_form`. A response without the field (older backend) renders no groups.

List sheet (bundle B3, 12-15). The role bar shows `SheetExportButton` (`엑셀로 저장`) only for `sheet-file.ts` `canSaveSheet(role)` (city, province) and never with `?mock=1`. It calls `fetchOfficerSheet({ role, region?, town? })` with the list scope, saves the returned Blob under the server's `filename*` name (`sheetFileName`, sanitised, `.xlsx` only), and shows a role message on 403 and a generic message otherwise. It is the only frontend file allowed to save a file (P4 `OFFICER_SHEET_ALLOWLIST`); the sheet holds list columns only, never originals (backend spec `officer-sheet-export.md`).

Supplement requests (bundle B1, 12-15). 최종 판정 renders `SupplementStatus`: without `supplement_policy.allowed` (or with an older response) the fixed no-supplement warning stays exactly as before; otherwise one status line from `supplement-model.ts` `supplementStatusText` — 요청 가능 (days, trigger, `days_note` such as 데모 추정치), `보완 요청 중 · D-n (deadline까지, note)`, `보완 기한 지남`, `보완 제출됨` — plus the stored targets with their reasons. 담당자 처리 renders `SupplementRequestForm` only when `supplement_policy.can_request` (the server decides role, criteria version, open request and final decision): slots come from `supplement_policy.slots` (missing required slots are marked 미제출), every chosen slot needs a reason (≤300 chars, ≤10 slots, checked before sending), and the request carries the revision the screen showed (`postSupplementRequest`). After success `ReviewDraft.adoptOwnWrite(previousRevision)` adopts the new state only if the revision advanced by exactly one and decision and memo are unchanged; anything else keeps the conflict gate, and a memo draft is never replaced. Errors use `supplementRequestError` (SUPPLEMENT_ALREADY_OPEN / SUPPLEMENT_AFTER_DECISION / SUPPLEMENT_NOT_ALLOWED / revision conflict / 428 / 403 / 400) and never claim success. The list adds a supplement chip after the status chip (`supplementChip`: 보완 D-n, 보완 기한 지남, 보완 제출); queue classification and tab counts do not change. Preview (`mock=1`) never sends a request.

판독 결과 starts with one line `판독 방식: … · 판정한 때: …` (bundle B5, 12-15) from `ocr_tier`, `ocr_engine` and `uploaded_at` (`reading-source.ts` `readingSourceLine`). `fixture` reads 시연용 고정 판독(견본 전용, 11-26 저녁 이전), `localocr` is named by its engine (`pdftext` → PDF 글자층, `own` → 자체 OCR), and an unknown value stays visible as 기타(<raw>). The line explains why the same sample judged before and after the 11-26 fixture shutdown differs; it never recomputes a verdict.

Officer login gates the whole console without its own URL, so the address the officer opened (list or review detail) is shown unchanged after login. On mount `OfficerSession` asks `GET /api/officer/session`: 200 renders the console and portals `담당자 로그인됨 · 로그아웃` into the header; 401 shows the login card (one password field, `담당자 로그인`, `담당자 비밀번호`, `로그인`); 503 shows the server's configuration message with 다시 확인; a network failure shows 다시 시도. A timer at `expires_at` and the `officer-session-expired` event (dispatched by `api.ts` `json()` for any `/api/officer/…` 401/503 except the login call) return to the card or the configuration message. Logout calls `POST /api/officer/logout` and shows the card. The session cookie is HttpOnly; the frontend never reads or stores a token. `?mock=1` renders the console with no session call and no logout bar. Originals are fetched by the viewer from `/api/files/{id}` with the same cookie; an expired session there yields the viewer's error, and the next officer API call returns to login.

Design tokens live in `src/index.css` (`--color-*`, status `-5/-10/-50/-60`, `--fs-*`, 4px `--space-*`). Logo accents (`--accent-*`) are decoration only. Pretendard GOV is bundled locally; `.form-sheet` keeps Malgun Gothic to mirror the paper form.

## 4. Validation & Error Matrix
| Input | Behavior |
| --- | --- |
| No decision, AI PASS | 적합 tab |
| No decision, AI NEEDS_REVIEW / FAIL / null | 확인 필요 tab, 사유 toggle shown |
| Officer decision `reject` | 반려 tab; 사유 toggle shows the stored decision memo first, then document reasons |
| Other officer decision (approve / hold) | 처리 완료 tab, chip shows `decision_label` |
| Role without `can_bulk` (town) | No checkboxes, no bulk bar |
| Role requiring region/town | Region/town selects from `scope`; changing them refetches |
| Multiple API pages | Fetch through `page_count`, then classify |
| Two documents sharing a slot | Selected document ID determines original |
| Missing explicit ID / original | Empty state, no silent first-document substitution |
| Applicant/criteria/other-role route | Normalize to `/officer` |
| Non-savings detail | Error without rendering its business UI |
| Empty API / failed API | Empty tab copy / error with 다시 시도; no automatic mock fallback |
| No officer session (401) | Login card at the same URL; after login the same list or detail opens |
| Wrong password / five failures | Server message under the field (`비밀번호가 올바르지 않습니다.` / `로그인을 잠시 후 다시 시도해 주세요.`); the field is cleared |
| Server without `OFFICER_PASSWORD` or `OFFICER_SESSION_SECRET` (503) | Configuration message and 다시 확인, no login field |
| Session expires or is logged out elsewhere | Next officer API call or the expiry timer returns to the login card with `로그인 시간이 끝났습니다.` |
| `supplement_policy.allowed` false or missing | Fixed no-supplement warning, no request form |
| Policy allowed, role/decision/open request forbids it (`can_request` false) | Status line only, no request form |
| Supplement request saved | Detail re-read; +1 revision with unchanged decision/memo is adopted, else conflict gate |
| Supplement request 409/428/403/400 | Reason-specific message under the form; selections stay, nothing claims success |

## 5. Good / Base / Bad Cases
Good: a seeded all-PASS application appears only in 적합, a NEEDS_REVIEW application only in 확인 필요, and opening it lands on its non-PASS original. Base: refresh/back/forward retains the selected document and the session's role. Bad: bucketing by a single document status, or storing a queue value back to the API.

## 6. Tests Required
Run `npm test`, `npm run lint`, `npm run build` in `demo/frontend`, plus `pytest demo/backend/tests/test_officer_frontend_integration.py`. `tests/officer-session.test.ts` checks that only officer-API 401/503 (never the login call, originals or applicant routes) dispatch the expiry event, that the session check tells signed-in/signed-out/unconfigured apart, and that login sends only the password and returns the server's reason. Native TypeScript tests require Node 22.18+; app development uses Vite's supported Node 20.19+/22.12+ environment. The backend integration test compiles the real `list-model.ts` and `ApplicationList.tsx` in memory with installed TypeScript and React, renders each queue tab from seeded API rows, and checks placement without changing saved rows. Preserve fonts TTF/WOFF2/OFL: backend forms and P7/P14 still depend on them.

## 7. Wrong vs Correct
Wrong: select the first `__unassigned__` document by slot, or change FAIL into NEEDS_REVIEW in storage. Correct: keep the document ID and source status; derive only the view queue. Wrong: put the role in the URL or let it change the review route. Correct: role stays in session state and is passed to API calls. Wrong: remove all `forms`/font assets with applicant UI. Correct: preserve officer ScoreSheet's shared FormSheet shell and backend font assets. Wrong: redirect to a separate login URL and lose the review address, or fall back to mock data when the session check fails. Correct: render the login card in place and keep the URL; mock data appears only with `?mock=1`.

## Initial lookup errors

An initial GET failure has no write result or memo draft to report. `reviewLoadError` supplies read-specific 401/403/404/network messages;
`ReviewDraft.check` uses it only before a baseline exists. Save/readback conflicts still preserve drafts and require explicit reconciliation.
Regression: `tests/officer-review-save.test.ts` initial 404/network/retry case and `handoff/verification/review_workflow.e2e.mjs` at the monorepo root.

## Unverified historical OCR presentation

Uploaded documents with missing, malformed, nonfinite or below-threshold OCR confidence are unverified, even when an older stored verdict says PASS. Show source caution and qualify only PASS for current display; keep independent FAIL unchanged. Consume the API evidence_review_required flag in overall/stage badges and replace the stored recommendation in the current-conclusion slot with original-review guidance. Never rewrite stored decisions or reuse uncertain readings as established facts. Generated authored forms are not OCR: the generic API reserves slot_key written with negative document_id, which must remain exempt from OCR-confidence warnings. Ordinary uploaded rows are positive IDs.
