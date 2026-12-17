# Applicant mutation and navigation UX contract

## Scope

Applicant-only adapters share equivalent small contracts across the savings and youth repositories. Policy field sets, consent requirements, generic schema/snapshot, upload slots and administrative eligibility stay with existing APIs. Shared helpers must not import applicant CSS into officer bundles. No form values, signature images or Files are persisted in browser storage by these helpers.

## Saving

`SaveStatus` describes `idle | saving | saved | failed`, with dirty consent/signature state taking precedence over a previous success; the wording lives in `lib/save-status.ts` and a finished save shows the Korean clock time of the last acknowledged write ("저장됨 14:32").

**Consents save immediately** (user decision 2026-12-16, bundle A2). Choosing a consent, agreeing to the administrative consent, drawing or clearing a signature and switching the signing mode each call `saveConsents`, which posts the whole current consent set built by `forms/consent-payload.ts` through the same serial queue as incremental PATCHes (the server replaces all consents per request). Each change bumps a generation counter; only the newest generation's acknowledgement clears the dirty flag, so an older save finishing late never hides a newer change. A handwritten administrative consent waits until its scan is uploaded (`canSaveConsentsNow`), because the server rejects it with 400 before that. The workspace's leave warning follows the parent's `consentDirty` prop. A full flush serializes behind pending edits and writes the current snapshot plus selected policy consents. One flush Promise is shared until settlement. Failed flushes keep the document and values mounted. Inputs are disabled during the full snapshot flush; ordinary incremental saves retain the existing editing model.

### Draft fields the backend validates on every PATCH

Incremental saves resend the whole `form1`, and `PATCH /api/applications/{id}` rejects a nonempty malformed `email` with 400 even for drafts (`_normalize_form_values`). An address that is only unfinished must not fail on every keystroke. Route every incremental `form1` payload (savings `ApplyFlow`; youth `ApplyFlow` and `GenericProgramFlow`) through `withSavableEmail(form1, savableEmailRef)` from `src/forms/email.ts`. It sends the last savable email (empty or valid) until the typed one is valid; seed the ref from the restored draft with `savableEmail(restored.email, '')`. Full flushes keep sending the typed form, so a malformed address is still rejected at the transition boundary, and the on-sheet hint remains the in-progress feedback.

```typescript
// Wrong: each keystroke of "hong@exa" PATCHes an email the backend rejects (400, save state failed)
void save({ form1: locked })
// Correct: the incremental save carries the last savable email; the full flush still sends form1 as typed
void save({ form1: withSavableEmail(locked, savableEmailRef) })
```

`tests/email-save.test.ts` asserts that typed prefixes never yield a rejected email, that editing a saved address keeps the last valid value, and that clearing the field sends an empty email.

## SPA and browser navigation

`useSaveBeforeLeave` registers current draft handlers in `lib/applicant-navigation.ts`. Shell history listeners MUST call `handleApplicantHistory(event)` before changing their React screen key. A listener installed by a child is insufficient: after a child remount, the older shell listener may run first and destroy the draft before the guard sees popstate. History entries carry a non-sensitive `applicantIndex`; restore the current entry, flush, then replay the intended back/forward direction. Failed saves stay on the current entry with values intact. The shell home action uses `requestApplicantLeave`. Native reload/close remains a separate beforeunload warning: it does not promise to finish saving.

Workspace local saves and bankbook uploads report busy state to the flow. Do not navigate away or start competing operations while these are pending. A File retained after an unsuccessful upload lives only for that mounted screen; tell applicants that leaving requires selection again.

## Uploads

Known transport byte events alone enable a percentage. `onSent` changes to indeterminate server processing; it does not prove OCR completion. XHR response deadline is 120 seconds; a timeout is an unknown write result, not proof of failure. Preserve HTTP status on both transports. Bankbook retains its separate existing 20MB gate; document preflight has a large-file hint rather than a new hard cap.

After an unsuccessful request, an explicit checklist GET precedes retry. A changed document ID proves only that the server slot changed; show the server original and results without attributing the local File or preview to it. An unchanged slot permits an explicit replacement warning/confirmation, not automatic retry. Keep File/slot/date in memory while mounted. A failed state query must not send the POST. Never fabricate idempotency keys or backend processing states. Exact-once writes and cross-worker delayed commits still require a backend operation/idempotency contract.

## Submission

`useApplicantSubmission` owns a ref-based duplicate guard and a generation guard. Read server status, then fresh final-check before POST. Preserve FAIL blockers and NEEDS_REVIEW semantics. A receipt requires non-draft status plus submitted_at from POST or status GET. On any uncertain response, attempt status recovery without another POST. If recovery cannot confirm submission, disable resubmission until an explicit status-only check. The submit response deadline is 15 seconds. Savings request transport must preserve TimeoutError/AbortError instead of flattening them into network status 0. Parent navigation receives submission busy state.

## Errors, validation and accessibility

Applicant mutation copy maps structural numeric HTTP status; do not parse a status from exception text or render internal exception bodies. 503 is transient, 401 authentication, 403 ownership/permission, 409 workflow conflict. Owner credential removal actually returns 403 in these backends; do not label it as an expired login. Actual officer-session failures return 401. Tests must distinguish injected statuses from actual API responses.

Keep required conditions unchanged. Show a focusable missing-field summary; preserve input descriptions while mounted. In youth, save failures/status must be inside the active form dialog because the page behind it is inert. Original PDF coordinates and field sizing stay unchanged. Axe target-size findings on these original PDF overlays exist in the baseline; retain raw findings and compare the exact same viewport/field set instead of claiming zero violations or stretching PDF geometry.

## Verification

Run types/build/lint and the actual Node test list. Browser tests cover duplicate writes, retained drafts, SPA/history/native navigation separately, upload statuses and response loss after a real commit, real submit timeout plus status-only recovery, bankbook native File retry, original PDF, generic dev/preview and both fresh own ONNX applicant-to-officer flows. A Playwright route.fetch replay may produce an empty multipart file for a reused File; verify with native XHR before diagnosing a service defect. Calendar focus return is asynchronous: wait for the previous picker to close and restore focus before opening another picker in a keyboard harness. Preserve failed attempts and explain successful reruns.

Nine viewport checks and actual chrome.tabs.setZoom at 200/400% are separate from real devices, assistive technology and WCAG certification. Document untested areas honestly.

## Policy adapters and moving baselines

Savings and youth public document states are both UPLOADED/REUPLOAD_REQUIRED; PASS/FAIL/NEEDS_REVIEW are stored and officer-only.

`src/lib/document-status.ts` owns the savings presentation (user decision 2026-12-16: applicants see only the state of their own files, plus preview and download). `UPLOADED` is neutral "업로드됨" with a file icon and gray badge, never an approval; it covers both automatic PASS and officer review, and the server does not say which. Upload, final check and MyPage offer preview (`FilePreview`/`FileLink`) and `DownloadLink` for each own file and nothing read from it: no original-check notice, extracted value or detected type. `REUPLOAD_REQUIRED` keeps its danger badge, confirmed repair guidance and fresh-server submit blocking, including `DECLARED_DATE_MISMATCH` and confirmed `MISSING_REQUIRED_FIELD`. A mismatch is corrected by uploading the same or corrected file with the date shown in the original. `tests/document-status.test.ts` guards these rules.

SQLite document IDs can be reused after slot replacement/deletion. An unchanged ID is never proof that a timed-out request did not commit. A changed ID is not proof of the local file identity. Native reupload tests compare the stored PDF hash rather than requiring a new integer ID. Replacement requests hide previous guidance until the current response and checklist reconciliation settle; the new response controls the visible state and announcement. `tests/document-status.test.ts` and `tests/reupload-guidance.test.ts` cover the public states and confirmed repair codes.

When a status recheck temporarily makes its card inert, a later confirmation dialog cannot rely on the current activeElement for focus return: specify the actual retry trigger explicitly. Test forward and reverse Tab, Escape and focus return after both successful and unsuccessful rechecks.

If a reference service main advances during work, keep the tested base, record the new SHA/change lineage, and rerun relevant safety gates on a separate clean clone. Do not normalize a failing legacy test into PASS or change backend code to fit a frontend phase. Report intentionally added response fields and strict projection equality failures separately from stored administrative decisions.

## Retry-After guidance

Preserve a valid numeric or HTTP-date Retry-After on both fetch and native multipart XHR errors. Applicant 503 guidance states the requested minimum wait before checking server state. Invalid headers fall back to the existing transient-error message; never render raw header/exception text or automatically replay a POST. Explicit server-state reconciliation still precedes a user-confirmed retry. The 120-second response deadline remains unchanged.

## Final review form list

The applicant GET forms list includes paper-eligible forms, including the selected paper-mode form whose online export returns404. Filter final-review previews/counts and submission confirmation only by actual context.paper_forms selections. program.paper_forms is an availability map, not a selection: merging it into the selection hides an online signed form5. Verify both empty selection (five online forms including form5) and selected paperform5 (four online previews; scan listed with uploaded documents).

## Immutable document identity and deletion

SQLite row IDs can be reused after delete/reupload. Treat document_version plus document_id as the observed original identity, including local blob previews and uncertain-upload state reconciliation. Every document DELETE sends the exact quoted If-Match version from the file the user saw; missing metadata must fail before transport and trigger fresh state, never an unconditional delete. HTTP412/428 require fresh server state and a new explicit confirmation. Do not auto-replay a destructive request after conflict. Retain unrelated typed data/selected Files. Versioned original URLs prevent stale links silently aliasing a newly reused row ID. Versions are not authorization credentials; ownership checks still apply.

When switching an administrative consent from paper to online mode, the workspace first reads the current scan and explicitly discloses its current filename and versioned original link in the destructive confirmation. The subsequent DELETE uses exactly that disclosed version. If it changes while the confirmation is open, fail closed and require another current-source confirmation; never silently delete a freshly fetched file behind a generic mode-change prompt.

## MyPage re-upload during the intake period (bundle A4, 12-17)

`/status.resubmission` (`{open, ends_at}`) is the only switch. When `open`, MyPage reads the checklist once and offers "다시 올리기" only for upload slots that already hold a document; the download and re-upload buttons share one column so the table never needs five columns. One slot form at a time, opened in a row under its document. Order: declared date (when `check_declared_date`) → file pick (`resubmit-model.pickProblem` blocks only type/HEIC/empty) → `REPLACE_WARNING` with an explicit "이 파일로 바꾸기" → `uploadDocumentWithProgress` → refresh `/status`. Never auto-send on pick.

A 409 means the window closed or the officer acted: show that the current document stays submitted and refresh so the column disappears. A timeout or status-0 failure re-reads `/status`; a changed document ID in that slot counts as saved but the notice says the slot now holds a new document, not that the picked file was saved. Otherwise keep the current document and ask for another explicit try. The result notice shows only `UPLOADED`/`REUPLOAD_REQUIRED` and the public reupload guidance titles. Supplement (B, `SupplementPanel`) is a separate flow and stays unchanged.

## MyPage cancellation (12-17)

`/status.can_cancel` is the only switch for the "신청 취소" card at the bottom of MyPage (`cancel-model.canCancel`; a missing value from an older server hides it). The trigger is a secondary `.btn`; only the `ConfirmDialog` confirm is `danger` ("신청 취소하기", left "돌아가기"), and its text names the application number and says it cannot be undone and a new application starts from the beginning. On success MyPage refreshes `/status`, moves focus to the cancelled notice and calls `onCancelled`. A 409 (an officer decision was saved first) keeps the server sentence on screen and refreshes, so the button disappears. All copy lives in `src/pages/applicant/cancel-model.ts`; `tests/cancel-model.test.ts` guards it, including "no score words".

A cancelled application (`status === 'cancelled'`) shows "취소한 신청입니다." with `cancelledText(cancelled_at)` and "새로 신청하기" (ApplyFlow passes `restartIdentity`, the same new start as the header's '처음으로'). MyPage hides the progress card, stops the 15-second refresh and keeps the documents (titled "올린 서류" when never submitted) and consent history as records. ApplyFlow treats a loaded or just-cancelled application as cancelled: it opens only MyPage, hides the stepper, the intake notices and "신청 화면으로 돌아가기", and reports no unsaved progress. It never sets `submitted` for a cancelled application, so nothing shows "접수 완료". Re-verifying the same person starts a new application on the server (backend spec `applicant-cancel.md`).

## MyPage consent history: one line per form (12-17)

`/status.consents` has one row per consent type, and form 3 (서식3) holds two of them (`privacy`, `unique_id`), so drawing each row made "서식3" appear twice on MyPage while the apply flow shows one form. `consent-history.groupConsents` groups the rows by the form number that starts the server label (`서식3 …`) and MyPage draws one line per form: the label lists the form's consents (`서식3 개인정보 수집·이용 동의, 고유식별정보 수집·이용 동의`), the badge is 동의함 / 동의하지 않음 / 일부 동의 (a partly answered draft also names the consent that was not given), the time is the latest of the form's rows, and the signature kind comes from the row that has one. Forms are ordered by number and the consents inside a form follow the form (`privacy`, `unique_id`, `third_party`, `admin_info`), whatever order the server saved them in; a repeated consent type counts once (latest row); a label without a form number keeps its own line after the forms. The server response and the stored consent records are unchanged. `tests/consent-history.test.ts` guards it.

## Same-person resume and other-device lock (bundle A3, 12-17)

`verifyIdentity` returns `{identity, resumed}`. When `resumed` is set, the blank application this tab created is already gone: `ApplyFlow.reopen` writes the resumed id to `ACTIVE_APPLICATION_KEY`, routes to `/apply/forms` (draft) or `/apply/mypage?from=identity` (any other status) with replace, stores a one-shot `applicant.resumedNotice`, and asks App to remount the flow (`onReopen`) so everything is restored from the server. The info notice shows once on that stage and can be closed.

Only the device that verified last can write. A 403 on any save sets `ownershipLost`: a warning says "다른 기기에서 이 신청을 이어 쓰고 있습니다." with "다시 본인 확인", which runs the header's new-start path (`onRestart` → `goToHome`). Do not change the shared 403 copy in `lib/applicant-mutation.ts` for this. The identity page tells applicants they can continue on another window or device by verifying with the same name, birth date and phone.
