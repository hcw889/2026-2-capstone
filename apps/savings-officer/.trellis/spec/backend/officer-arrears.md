# Officer arrears check (두배적금, bundle B4)

## 1. Scope / Trigger
- Trigger: the 12-08 institution request (find who did not pay the monthly 10만 원 deposit by the 15th from the bank's deposit file) and the 12-17 user decisions: the participant list comes **only from an uploaded roster file**, a deposit that matches a roster name only (unique name, no account/birth to compare) counts as paid but is labelled `성명만 일치`, and only xlsx/CSV are read for now (photos and PDFs show "in development").
- Applies to `demo/backend/arrears_files.py` (file reading, runs in the aside worker process), `demo/backend/rules/arrears.py` (pure matching rules), `demo/backend/api/arrears.py` (routes), `main.py` registration, `tests/run_p4_scenarios.py` (`OFFICER_ARREARS_ALLOWLIST`), and the officer screen (`ArrearsCheck.tsx`, `ArrearsSheetButton.tsx`, `arrears-model.ts`, `arrears.css`, `OfficerConsole.tsx` view tab, `api.ts`).

## 2. Signatures
- `GET /api/officer/arrears/rules?role=` → `{monthly_amount, due_days[{day,label}], default_due_day, regions[14], accepted:["xlsx","csv"], in_development:["pdf","jpg","png"], max_bytes, statuses, roster_columns, deposit_columns}`.
- `POST /api/officer/arrears/check?role=&region=` multipart `month` (`YYYY-MM`), `due_day` (15 | 20), `roster` (file; optional when `deposits` is a confirmation, see §8), `deposits` (file) → `200` JSON with `Cache-Control: private, no-store` and no `Content-Disposition`:
  `month, due_day, period{from,to}, monthly_amount, scope{role,role_name,region}, roster{format,encoding,rows,in_scope,columns,header_row}, deposits{format,encoding,rows,counted,after_due,other_month,withdrawals,not_deposit,summary_rows,unreadable,out_of_scope,columns,header_row}, summary{unpaid,amount_mismatch,needs_review,paid,unmatched_deposits,total}, warnings[], assumptions[], participants[], unmatched[], sheet{filename,xlsx_base64}`.
- `arrears_files.read_table(data: bytes) -> {"format","encoding","sheets":[{"name","rows":[[row_number,[cells]]]}]} | {"error": code}`; called through `ocr_gate.run_isolated_aside(read_table, data, seconds=20)`.
- `rules.arrears.find_table(raw, "roster" | "deposits") -> Table`, `rules.arrears.check(roster | None, deposits, *, month, due_day, region) -> dict` (a confirmation goes to `check_confirmation`), `rules.arrears.deposit_kind(table) -> "transactions" | "confirmation"`, `rules.arrears.sheet_header(result)`, `rules.arrears.sheet_rows(result) -> list[list]`, constants `MONTHLY_DEPOSIT` (from `DOUBLE_SAVINGS_DETAIL.savings_plan.monthly_self`), `DUE_DAYS`, `REGIONS`, `DEPOSIT_ALIASES`, `ROSTER_ALIASES`, `SHEET_HEADER`.

## 3. Contracts
- **No storage**: upload bytes go from memory to the worker (no temp file); nothing is written to the DB or `demo/storage`; the log line carries counts only. The screen keeps the result in React state only.
- **Isolation (E1)**: the uploaded file is opened only in the aside worker (`run_isolated_aside`, not the OCR read slot, so applicant document reads on the same host are never delayed). `READ_BUSY` → 503 + `Retry-After: 10`; `READ_TIMEOUT`/`READ_FAILED`/`ReadError` → 400 "could not read". Tests run with isolation off (`tests/__init__.py`), so the reader runs in-process there.
- **Formats by content, never by file name**: OLE2 (`.xls`, encrypted xlsx) → `xls`; `%PDF-` → `pdf`; PNG/JPEG/GIF/WEBP/BMP/TIFF/HEIF → `image`; HTML → `html`; `PK` without `xl/workbook.xml` → `zip_not_xlsx`; anything else is decoded as CSV (`utf-8-sig`, then `cp949`; NUL bytes → `unreadable`). Limits: 5 MB per file, 20,000 non-empty rows, 60 columns, 10 sheets, 500 zip entries, 40 MB per part / 80 MB total uncompressed (checked from the zip header before reading), any `<!DOCTYPE`/`<!ENTITY` refuses the file.
- **Header detection**: in the first 30 rows of each sheet, the row with the most alias matches that has the required fields (roster: name; deposits: amount + (name or account)). Header text is compared after removing brackets, spaces and `·.:/_-`. Aliases are assumptions until the institution confirms the bank format (D19).
- **Matching** (whole roster first, then scope): account (masked `*` digits allowed, ≥ 6 visible shared digits, same length) → name + birth → name. A unique name match is `MATCH_NAME` ("성명만 일치"). Two or more name candidates, an account or birth that differs from a roster person with the same name, or several roster people on one account send the deposit to `unmatched` and the candidates to `needs_review`. Unreadable rows (amount, date when a date column exists, no payer) never count; a person they point to becomes `needs_review`.
- **Period**: `month-01 … due_day` counts; later days of the month are `after_due` and older/newer months `other_month` (both noted, never counted). No date column → everything counts and an assumption says so. Withdrawals, zero and negative amounts and `합계/총계/소계/누계` rows are skipped and counted.
- **Status**: any review reason → `needs_review`; counted sum == `MONTHLY_DEPOSIT` → `paid` (split deposits summed); 0 → `unpaid`; otherwise `amount_mismatch` with `부족/초과 n원`. If unattributed deposits exist, every unpaid row gets a note and the screen warns before reminders. Sort: unpaid, mismatch, review, paid; then region (quota order), town, name.
- **Scope**: only `city` and `province` (`ARREARS_ROLES`, screen `canUseArrears`). City needs one of the 14 quota regions and a roster `시군` column; people outside it disappear, their deposits are only counted (`out_of_scope`), unattributed deposits stay visible.
- **Privacy**: the response never carries full account numbers (`account_tail` = last 4 digits) and never reads or returns other roster columns (phone, address). Sheet columns = `SHEET_HEADER` (no contact, no account).
- **P4**: the only file that saves anything is `frontend/src/pages/officer/ArrearsSheetButton.tsx`, listed in its own `OFFICER_ARREARS_ALLOWLIST` (B3's `OFFICER_SHEET_ALLOWLIST` stays exactly two files, pinned by `test_officer_sheet_export`). Backend files contain neither forbidden word.

## 4. Validation & Error Matrix

| Condition | Result |
|---|---|
| No officer session | 401 (middleware) |
| Unknown role / `town` | 400 / 403 |
| City role without a quota region | 400 |
| `month` not `YYYY-MM` (2020–2100), `due_day` not 15/20 | 400 |
| Empty file, > 5 MB | 400 (prefixed `참여자 명부:` / `입금 내역:`) |
| PDF / photo / `.xls` / HTML / zip / encrypted / DOCTYPE / too many rows / unreadable | 400 with the `FILE_ERRORS` sentence |
| Header not found, roster without people, city role and roster without `시군` | 400 (`ArrearsInputError`) |
| Aside worker busy | 503 + `Retry-After: 10` |

## 5. Good / Base / Bad Cases
- Good: the synthetic set (`python -m demo.fixtures.make_arrears_samples`, 2026-12) gives province `미납 4 · 금액 차이 2 · 확인 필요 1 · 납입 13 · 맞지 않은 입금 2`, the cp949 CSV of the same data gives the same, city 전주시 gives `2 · 1 · 0 · 5 · 1`.
- Base: a passbook CSV with payer names only gives `성명만 일치` matches, homonyms in review, and the family-name deposit as unmatched.
- Bad: deciding by the uploaded file name; calling a person `unpaid` because an unreadable row was skipped; adding phone/account columns to the sheet without the institution decision; parsing the file in the server process.

## 6. Tests Required
- `demo/backend/tests/test_officer_arrears.py` (CI required): value parsing; account/name+birth/name/homonym/unknown/short/over/split/family/after-due/other-month/withdrawal/unreadable/roster-duplicate/city scope/due day 20/no date column/swapped files; xlsx shared strings, inline strings, title rows, CSV utf-8/cp949/tab/quotes; refused formats; zip/DOCTYPE/row limits; API 401/400/403/200, no-store, no full account or phone, sheet header, DB row counts and storage files unchanged, busy 503 vs stopped 400; P4 allowlist.
- `run_p4_scenarios` passes; `test_officer_sheet_export` unchanged.
- Frontend `tests/arrears-model.test.ts`: roles, path, default month, money/day formats, filters, in-development hint, file-name cleaning, base64.

## 7. Wrong vs Correct
#### Wrong
- Open the uploaded workbook with `zipfile` in the request thread "because it is fast".
- Treat the photo/PDF path as "not found → unpaid".
#### Correct
- Hand the bytes to `run_isolated_aside(read_table, …)`, map refusal codes to sentences, and let pure `rules.arrears` decide.
- Keep photos/PDFs out until the OCR path exists (design note in the task `design.md` §10: read slot via `ocr_gate.reserve`, deskew, verification-based trust, not-found → review).

## 8. Confirmation format (12-17 night, 적립금 내역 확인서)
- Trigger: the institution's example '청년 적립금 내역 확인서' is **one row per participant** (header row 1: 선정연도·시군·이름·청년납입계좌·납입횟수·최종납입일·납입금액; names full or masked `홍*동`; dates as Excel date cells). User decisions (12-17 night): the confirmation alone is enough (roster optional), this month's status comes from `최종납입일`, `납입횟수` only adds a note.
- Kind by content: `deposit_kind(table)` → `confirmation` when a `last_date` alias column exists; a `count` column without `last_date` → `ArrearsInputError`; otherwise `transactions` (roster required, `ROSTER_NEEDED` → 400). New `DEPOSIT_ALIASES` keys: `last_date`, `count`, `cohort`, `region`; account adds `청년납입계좌`/`납입계좌`.
- Response: `kind: "confirmation"`, `roster: null` without a roster, `deposits.kind`, `deposits.before_month/after_month/no_date`; each participant adds `cohort, count, last_date, amount` and one `deposits[]` entry (the ledger row, `counted` when it decided paid/mismatch). Sheet = `SHEET_HEADER_CONFIRMATION` (14 columns, no contact/account).
- Status from `ledger_period(last_date)`: in (1st–due day) → `paid` if amount == `MONTHLY_DEPOSIT` or == count × monthly (note "누계"), other positive amount → `amount_mismatch`, blank amount with an amount column → review; after due → `unpaid` (note); before the month → `unpaid` (note); after the month → `needs_review`; blank date → `unpaid` if count is 0, else review; unreadable cells → review. Count below the highest count of the same 선정연도 → note "이전 달 미납 의심" (status unchanged).
- With a roster: account → name+birth → name, masked names via `masked_name_matches` (same length, ≥ 2 visible chars equal), candidates narrowed to the ledger's 시군; several candidates → review + unmatched; roster people with no row → review "확인서에서 찾지 못함". Without a roster: each row is a participant; duplicate accounts → review; city scope needs the confirmation's 시군 column.
- Tests: `test_officer_arrears.py` confirmation tests (no roster, sheet columns, roster + masked names, scope/errors/helpers, date cells, API without roster). Samples: `make_arrears_samples` writes `적립금내역확인서_<월>_가상.xlsx` and `_이름가림_가상.xlsx` (date cells via `xlsx_sheet` style 2).
