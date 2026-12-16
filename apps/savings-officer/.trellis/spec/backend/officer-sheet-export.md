# Officer list sheet export (두배적금, bundle B3)

## 1. Scope / Trigger
- Trigger: a new officer API that returns a file and a P4 allowlist change (the first officer-side exception to "officers view originals only in the browser"). Introduced 2026-12-15 (user decision D3: xlsx, standard library, two allowlisted files).
- Applies to `demo/backend/xlsx_sheet.py`, `demo/backend/api/officer_export.py`, `main.py` router registration, `tests/run_p4_scenarios.py` (`OFFICER_SHEET_ALLOWLIST`), and the officer list screen (`SheetExportButton.tsx`, `sheet-file.ts`, `api.ts` `fetchOfficerSheet`).

## 2. Signatures
- `xlsx_sheet.build_xlsx(sheet_name: str, header: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes`; `xlsx_sheet.column_letter(index: int) -> str`.
- `GET /api/officer/application-sheet.xlsx?role=&region=&town=` → `200` with `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, `Content-Disposition: attachment; filename="application-sheet.xlsx"; filename*=UTF-8''<두배적금_신청목록_YYYYMMDD.xlsx>`, `Cache-Control: private, no-store`.
- `officer_export.SHEET_COLUMNS: tuple[(title, row -> value), ...]`, `officer_export.SHEET_ROLES = {"city", "province"}`, `officer_export.sheet_rows(role, region, town) -> list[dict]`.
- Frontend: `fetchOfficerSheet(query: OfficerListQuery, shown: OfficerRow[])` sends a POST to the same path with an ordered list of `{application_id, revision}`. Only `SheetExportButton` saves a Blob.

## 3. Contracts
- The GET returns the full authorized scope from `list_applications` (every page of 200). The UI POST selects rows from that same scope by ID in display order after tab, search, date and sort. A missing, duplicate, out-of-scope or stale row fails the entire request with 409. An empty array yields headers only.
- Columns (default until the institution decides): 신청번호, 시군, 읍면동, 접수일시 (`YYYY-MM-DD HH:MM`), AI 판정, 점수, 미비 서류 수, 처리 상태 (`미처리` when none), 보완 상태 (`보완 요청 중` / `보완 기한 지남` / `보완 제출` / blank). Values are taken only from the list row dict; no originals, file URLs, names, accounts or contacts.
- xlsx: one sheet, bold frozen header, estimated column widths; text cells are `inlineStr` (a leading `=` never becomes a formula), numbers are numeric cells, `None` is an empty cell, illegal XML control characters are removed, everything else is escaped. No new dependency.
- P4: `_scan` skips `APPLICANT_FORM_FILE_ALLOWLIST` and `OFFICER_SHEET_ALLOWLIST`; the officer allowlist holds exactly `backend/api/officer_export.py` and `frontend/src/pages/officer/SheetExportButton.tsx`. Keep it separate from the applicant list, otherwise `_download_feature_imports` flags the officer console importing the button. The review-session inline check (P4 [6]) is unchanged.
- Frontend: the button shows only for `canSaveSheet(role)` and never in `?mock=1`; it sends the list scope; a 401/503 follows the usual officer-session expiry path; 403 shows a role message.

## 4. Validation & Error Matrix

| Condition | Result |
|---|---|
| No officer session | 401 (middleware, `private, no-store`) |
| Unknown role | 400 |
| `town` role | 403 |
| City role with a region | rows of that region, same as the list |
| No visible applications | 200 with the header row only |

## 5. Good / Base / Bad Cases
- Good: province saves a sheet whose rows equal the list rows and whose 보완 상태 shows `보완 요청 중` after a request.
- Base: an empty scope returns a valid workbook with only the header.
- Bad: adding an applicant form value (name, account) to `SHEET_COLUMNS` without an institution decision, or renaming words to dodge the P4 scan instead of using the allowlist.

## 6. Tests Required
- `demo/backend/tests/test_officer_sheet_export.py` (CI required): column letters; text vs number cells, escaping, control characters, sheet-name rules, no `<f>`; row width check; province response headers, header row, application number, no `/api/files`, `file_url` or the synthetic name; supplement state label; town 403 and unknown role 400; city scope equals the list; 401 without a session; P4 `_scan` passes with exactly the two allowlisted files.
- `run_p4_scenarios` passes ([7] source scan and [6] inline checks).
- Frontend `tests/sheet-file.test.ts` (roles, file-name parsing and sanitising).

## 7. Wrong vs Correct
#### Wrong
- Build rows with a new query that drifts from the officer list (different scope, order or columns).
- Serve the workbook `inline` so the word `attachment` disappears from the source.
#### Correct
- Call `list_applications` for every page and map only `SHEET_COLUMNS`; serve `attachment` from the one allowlisted backend file and save the Blob only in the one allowlisted frontend file.
