# Applicant PDF Workspace

## Scope and ownership

`demo/frontend/src/forms/PdfFormsWorkspace.tsx` serves the double-savings applicant in an inline document panel. Employment-package frontend forms and the alternative viewer shell were removed from this repository. The shared backend form APIs, templates and coordinate maps remain unchanged.

`ApplyFlow` owns the controlled `form1`, `answers`, `consent`, and `form5` values. A document selection or edit/preview change must not reset those values. Keep applicant data out of navigation URLs, as specified in [state management](./state-management.md).

## Original document contract

- Render the existing form-page image endpoint with the existing layout fields and masks. Scale the PDF background, masks, inputs, check hit areas, and page height using the same `pageWidth / pageSize.width` ratio. A narrow viewport may scroll the document; do not reflow its cells into a replacement form.
- Show every page of the selected form in the same vertical viewport. Keep each page's background and overlay at its own layout scale; the page controls scroll to a page and the count follows the page in view.
- Reuse the existing field renderer and validation helpers for the savings workspace. Updating the surrounding layout is not a reason to edit templates or coordinate maps.
- Public form numbers/order come from the API/layout `public_form`, backed by `demo/form_numbers.py`. Internal `서식1` is public form 2; internal `서식2` is public form 1. Explicitly sort the savings display list by the same public metadata used for labels, then initialize the active document from that ordered list; response order alone is not a guarantee. Do not sort internal identifiers or duplicate the mapping client-side. Use a stable fallback after known public forms if metadata is absent.

## Saving before transitions

The component's existing boundary is:

```typescript
onFlush: () => Promise<void>
```

Flush before switching documents or requesting a written preview. `ApplyFlow` saves consents and signature metadata as soon as they change (bundle A2) and posts them again in `onFlush`, so a flush is still the point where everything on screen is known to be stored. Removing a modal's close action must not remove this persistence step.

The compact navigation row below the document places "이전으로" on the left and "다음으로" on the right. Both use the same flush-first selection path as the form list. **Never change forms automatically** (user decision 2026-12-16, bundle A1): a text field counts as filled after one character, so advancing when the last required field (예금주) got its first character moved the applicant away mid-typing and the rest of the input was lost. When the active form in edit mode has no remaining required items, show a success `Notice` above the navigation row (`formCompletion` in `src/forms/form-progress.ts`) with an emphasised "다음 서식으로" button that uses the same flush-first path, or "서류 제출 단계로" on the last form, which uses the normal continue gate. The notice never moves focus. `tests/form-progress.test.ts` covers it.

### Locked fields explain themselves

Fields the applicant cannot change keep their rules but must not look broken. `lockReason` in `src/forms/locked-field.ts` gives the reason for the automatic period/deposit checkboxes, the household count before '10인 이상', name/birth after identity verification and the automatic written date. Those checkboxes use `aria-disabled` and cancel the click instead of `disabled`, so they still receive clicks and focus. Locked text inputs stay `readOnly`. Clicking or focusing shows the reason under the field for a few seconds (`role="status"`), and `aria-describedby` points to the same text. A form that is read-only as a whole (after submission) keeps `disabled` and shows no reason. `tests/locked-field.test.ts` covers the reasons.

| Condition | Required behavior |
| --- | --- |
| Current form incomplete | Allow document navigation; validate required submission inputs at the upload/submit boundary |
| Flush pending | Prevent conflicting transitions and edits to the outgoing snapshot |
| Flush rejects | Keep the current document and values, display the error, allow retry |
| Application/program changes or component unmounts | Ignore stale asynchronous UI completions |
| Read-only or paper-submission mode | Preserve existing editing restrictions and payload rules |

For example, selecting public form 4 from public form 1 must save the existing values before changing the selected document. Do not clear `active` or navigate in a `finally` block: that would also navigate after a failed save.

### Self-check opens as questions first

The self-check form (code `서식2`, public `서식1`) opens in edit mode as `SelfCheckWizard` (user decision 2026-12-16, bundle A5): one question at a time from `SELF_CHECK_ITEMS`, large 예/아니오 buttons with `aria-pressed`, previous/next question, then an answer summary. A toolbar switch (`문답형으로 보기` / `서식으로 보기`) shows the PDF sheet; the choice is component state only. Both views read and write the same `answers` through `onAnswers`, so the sheet boxes, incremental PATCH and the written PDF stay identical.

- Choosing an answer never advances; only the question buttons move (same rule as forms). Choosing the same answer again clears it, like unticking the sheet box.
- Reopening starts at the first unanswered question, or the summary when all eight are answered (`self-check-flow.ts`).
- Render question text from the data only; `questionParts` splits `**bold**` without changing a character (tested for all items). Never show `ineligibleReason` or any eligibility verdict.
- Preview, read-only (submitted) and paper modes keep the PDF sheet. Re-measure the sheet width when switching back to it.

## Signature dialog lifecycle

Form 5's signature portal remains a dialog above the inline PDF. It must own its Escape handling, body-scroll lock/cleanup, keyboard focus containment, and focus return to the signature trigger. Those effects previously came partly from the parent viewer modal and cannot be assumed after removing that modal. Preserve drawing, image-upload validation, clearing, confirmation, and signature-mode behavior.

The form 5 canvas signature is saved as a transparent PNG cropped to the ink bounds with a small margin. Its PDF image field is much wider and shorter than the drawing canvas; retaining the canvas whitespace makes the ink appear tiny when the PDF fits the full image. Use a thicker form 5 pen while leaving other `SignaturePad` uses at their default width.

## Compact workspace chrome

Savings step 2 uses the application title/compact step strip above a document heading in the panel; do not restore a second workspace heading/subtitle or an always-reserved save-guidance row. Keep downloads in the document actions, including read-only and paper modes. The selected original PDF remains in the existing independently scrolling viewport, with a viewport-based height and the same coordinate scale. Changing the surrounding spacing must not change the PDF renderer. The shared top-bar application controls are owned by `ApplyFlow` through a portal as specified in [state management](./state-management.md).

The stage strip uses a connected horizontal rail with circular markers and captions/names/statuses below. Keep current/passed/upcoming stages distinct through explicit status text plus a marker shape: a filled check for complete, a ring with a dot for current, a number for waiting. Current styling and `aria-current` take precedence when a stage is also complete. A stage before the restored current stage is visually passed even if child-reported upload counts have not loaded yet; do not change actual upload completion or navigation/gating rules to implement this presentation. Preserve counts when available; they carry a noun (`서식 3 / 5`, `서류 2 / 5`). Stages that cannot be navigated render as text, not as dead buttons. Keep the track continuous and labels readable at narrow widths, wrapping text rather than overlapping it.

The title and the stage strip sit in one full-width head band that is identical on every stage: title on the first row, strip on the second at shell width. Step 2 no longer places the title in a sidebar-width column beside the strip, and the page CSS no longer shares sidebar-width/gap variables with the workspace (`.pdf-forms` defines its own). Sidebar status is icon plus text: draft text remains accent/heavier than neutral empty text, complete uses the success icon; no pill badges. The active item has a tinted background, a left bar and `aria-current`.

Applicant chrome reads the tokens and component classes in [Applicant UI Foundation](./applicant-ui-foundation.md); backend and engine behavior stay unchanged. Do not change the legacy `--brand` family in `index.css`, document fonts, PDF field coordinates or assets to restyle navigation. Keep primary save/continue actions distinguishable from secondary preview/save-file and quiet reset actions. Preserve the save-file menu's positioned header stacking context and right-edge anchoring when changing panel spacing or corners; it closes on Escape, outside click, form switch and dialog open.

Missing required fields on the sheet are the one sheet colour state that changes with interaction: a calm blue outline/fill by default, and the red state only under `.pdf-forms--show-errors`, set per form after the applicant presses save or continue (or leaves a started form) with fields missing. Geometry, sizes and fonts of the fields do not change between the two states. The continue action is never disabled for incompleteness: pressing it while forms are incomplete lists each incomplete form with its remaining count, and each entry switches through the normal flush-first path. The gating rule itself is unchanged.

The application title is an `h1` at 24px bold in the head band on every stage. Do not add per-stage or per-breakpoint title size overrides.

The two period-calculation dates below internal form 1 retain calendar selection. Their compact calendar uses a scrollable year list owned by the application, then a month grid, then the day grid. The browser-native date picker's year-scrolling menu cannot be tuned. Its last selectable day follows the current Seoul calendar day while the workspace stays open, including after a month changes. Validate complete calendar dates before calculating a residence or work period.

Stage captions are centred under their markers on every stage. Narrow screens may wrap the name and drop the count to its own line; never truncate or overlap.

## Three-step submission and reupload guidance

The applicant flow has identity, forms, and upload/submission steps. Legacy `/apply/final` and `from=final` normalize to upload. Keep the preparation API `/final-check`; remove a separate final-confirmation screen. Internal eligibility results do not gate self-check navigation or display in identity/upload/MyPage; preserve answer completion and required consent/input checks.

`DocumentUpload` requests checklist and readiness together, invalidates readiness before mutations, and ignores stale generations. Document uploads go through a client queue with exactly one request in flight while the rest of the page stays usable; see [Document Upload Queue](./upload-queue.md). Work-type change, leftover delete and submit remain serialized behind the page-wide lock, and conflicting parent navigation is blocked while the queue or a mutation is active. Flush form saves before leaving forms and recheck preparation before submit; only the server's fresh checks authorize submission. Submission passes through a confirmation dialog because it cannot be undone.

Only the ten public reupload codes at FAIL severity appear in the grouped dialog; omitted historical severity retains FAIL semantics. UPLOADED means upload complete, not eligibility approval. Never display raw internal findings or confidence. The fixed guidance uses public checklist labels/periods and agency home-page links; do not interpolate another person's identity or guessed dates/page numbers.

The shared Modal uses a body portal with preserved sibling inert/scroll states, title focus, Tab/Shift+Tab containment, Escape, labelled title/short description and focus restoration. Reason and fix for a rejected document are also shown inline in that document's card, with a line stating it is an automatic check and the programme contact. The grouped dialog opens automatically only when the queue is idle and a rejected document/code pair has not been shown before in this tab; it does not reopen on remount or refresh, and its trigger button always reopens it. Reupload actions focus the actual target upload/date control. Keep all issue documents/reasons in one dialog and update the list without stacking duplicate dialogs.

## Verification

Run frontend lint and build. Check direct nonsequential form navigation, consent persistence, save failures, stale transitions, every original field type, all PDF pages, preview/edit/reset, paper mode, and completion gating. Verify background/overlay alignment after resizing and narrow-screen scrolling, plus signature dialog keyboard/pointer workflows. Continue running preserved backend officer/employment-package regression scenarios; there is no employment-package frontend modal to check. Static checks alone do not establish visual or interaction correctness; record unavailable browser checks explicitly.
