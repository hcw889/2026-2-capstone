# B4 적립금 미납자 명단 — 설계

경로는 따로 적지 않으면 백엔드는 `apps/savings-officer/demo/backend`, 화면은 `apps/savings-officer/demo/frontend` 기준이다.

## 1. 바꿀 파일과 이유

| 파일 | 새/고침 | 이유 |
|---|---|---|
| `arrears_files.py` | 새 | 작업 프로세스에서 도는 파일 읽기. 앞 바이트로 형식을 가리고 xlsx(zipfile+XML)·CSV(utf-8/cp949)를 칸 격자로 바꾼다. 모듈 최상위 함수, 기본 자료형만 돌려준다 |
| `rules/arrears.py` | 새 | 순수 함수: 월 납입액·기준일 상수, 열 별칭과 머리글 찾기, 값 풀기(날짜·금액·계좌·생년월일·이름), 대조·분류, 엑셀 행 |
| `api/arrears.py` | 새 | `GET /api/officer/arrears/rules`, `POST /api/officer/arrears/check`. 역할·시군 범위, 작업 프로세스 호출, 응답과 xlsx(base64) |
| `main.py` | 고침(1줄+import) | 라우터 등록 |
| `tests/test_officer_arrears.py` | 새 | 규칙 경우별, 파일 읽기, API·권한·저장 안 함 |
| `tests/run_p4_scenarios.py` | 고침 | 새 허용 목록 `OFFICER_ARREARS_ALLOWLIST`(화면 저장 버튼 1개)과 `_scan`이 그 목록도 건너뛰게 |
| `.github/ci/backend.py` | 고침 | officer 필수 목록에 `officer_arrears` |
| `demo/fixtures/make_arrears_samples.py` | 새 | 합성 명부·입금 내역 생성기(출력은 git이 무시하는 `demo/fixtures/samples/arrears/`) |
| 화면 `src/pages/officer/ArrearsCheck.tsx`, `arrears.css` | 새 | 보기 화면(입력·결과) |
| 화면 `src/pages/officer/arrears-model.ts` | 새 | 순수 도우미(경로, 역할, 기본 월, 금액 표기, 상태 순서·거르기, base64) |
| 화면 `src/pages/officer/ArrearsSheetButton.tsx` | 새 | 결과 xlsx를 이 PC에 저장(P4 새 허용 목록) |
| 화면 `src/api.ts` | 고침 | `fetchArrearsRules`, `postArrearsCheck`와 형식 |
| 화면 `src/pages/officer/OfficerConsole.tsx` | 고침 | 보기 탭과 `/officer/arrears` 주소, 역할 줄은 두 보기가 함께 씀 |
| 화면 `tests/arrears-model.test.ts` | 새 | 도우미 시험(`.github/ci/frontend.mjs`가 자동으로 찾음) |
| spec `.trellis/spec/backend/officer-arrears.md` + `index.md` 한 줄 | 새/고침 | 계약·오류 표·시험 |
| `handoff/32-officer-arrears-list.md` + `handoff/README.md` 줄, `handoff/05` §6 한 단락, `handoff/12`·`21` D19 | 새/고침 | 인수인계·외부로 나가는 데이터·기관 결정 |

고치지 않는 것: `models.py`, `.env.example`, requirements, 서식·칸 좌표, 공통 OCR(`ocr_gate.py`·`ocr_worker.py`·`ocr/`·`engine_v2/`), `officer_export.py`·`SheetExportButton.tsx`, 신청자·youth 앱.

## 2. 화면 흐름

1. 담당자 화면 머리 아래에 보기 탭 '신청 심사 | 적립금 납입 확인'(시군·도 역할, 목업 `?mock=1` 아님). 역할 줄은 두 보기가 같이 쓴다.
2. '적립금 납입 확인'을 누르면 주소가 `/officer/arrears`가 되고 목록 대신 입력 칸이 나온다.
   - 대상 월(기본: 이번 달), 기준일(15일 납입 확인 / 20일 최종 마감), 시군(시군 역할만, 기본은 목록에서 고른 시군).
   - 참여자 명부 파일, 입금 내역 파일(.xlsx·.csv). '사진·PDF(인쇄본) 판독은 개발 중입니다' 안내.
   - 가정값 안내: 월 납입액 100,000원, 열 이름은 별칭으로 찾음(실제 농협 양식은 도청 확인 전).
3. '대조하기' → 결과: 요약 칩(누르면 표를 그 상태로 거름) → 경고 → 참여자 표 → 명단과 맞지 않은 입금 표 → 읽은 방식 → '엑셀로 저장'.
4. 역할·시군을 바꾸거나 다른 보기로 가면 결과를 지운다(서버에도 브라우저 저장소에도 남기지 않음).
5. 읍·면·동 역할에서 주소로 들어오면 '시군·도 역할에서 쓰는 기능입니다' 안내만 보인다.

## 3. API

`GET /api/officer/arrears/rules?role=` → `{monthly_amount, due_days:[{day,label}], regions:[14시군], accepted:["xlsx","csv"], in_development:["pdf","jpg","png"], aliases:{...}}`

`POST /api/officer/arrears/check?role=&region=` (multipart: `month`, `due_day`, `roster`, `deposits`)

- 200 JSON, `Cache-Control: private, no-store`:
  `month`, `due_day`, `period{from,to}`, `monthly_amount`, `scope{role,role_name,region}`,
  `roster{format,rows,in_scope,columns,warnings}`, `deposits{format,encoding,rows,counted,after_due,other_month,withdrawals,unreadable,out_of_scope,columns,assumptions}`,
  `summary{unpaid,amount_mismatch,needs_review,paid,unmatched_deposits,total}`, `warnings[]`,
  `participants[{status,status_label,name,birth,region,town,roster_no,paid,difference,match,match_label,deposits[{row,date,amount,name}],notes[]}]`,
  `unmatched[{row,date,name,amount,reason}]`, `sheet{filename,xlsx_base64}`.
- 계좌번호는 응답에 통째로 싣지 않는다(근거에 뒤 4자리만). 명부의 다른 열(연락처·주소 등)은 읽지 않고 싣지 않는다.

| 경우 | 응답 |
|---|---|
| 로그인 없음 | 401(미들웨어) |
| 모르는 역할 / 읍·면·동 | 400 / 403 |
| 시군 역할인데 시군이 없거나 14개 밖 | 400 |
| 월 형식(YYYY-MM)·기준일(15·20) 틀림 | 400 |
| 파일이 5MB 초과, 비었음 | 400 |
| PDF·사진 | 400 '사진·PDF 판독은 개발 중입니다. 엑셀(.xlsx)이나 CSV로 올려 주세요.' |
| .xls·암호 엑셀(OLE2), 웹 문서(HTML) | 400 '.xlsx나 CSV로 다시 저장해 올려 주세요' 안내 |
| 머리글을 못 찾음(명부: 성명 / 입금: 금액 + (입금자 또는 계좌)) | 400(찾은 열과 필요한 열 이름 안내) |
| 시군 역할인데 명부에 시군 열 없음 | 400 |
| 행 20,000 초과, xlsx 압축 해제 한도 초과, XML DOCTYPE | 400 |
| 작업 프로세스가 바쁨·시한 초과 | 503 '잠시 후 다시' |

## 4. 파일 읽기 (작업 프로세스)

- `ocr_gate.run_isolated_aside(arrears_files.read_table, data, seconds=20)`: 바이트를 넘기고(임시 파일 없음) 격자를 받는다.
  판독 차례·대기 자리를 쓰지 않으므로 체험 링크의 서류 판독을 막지 않는다. 격리가 꺼진 시험에서는 그 자리에서 부른다.
- 형식(앞 바이트): `PK\x03\x04` + `xl/workbook.xml` → xlsx / OLE2 → .xls·암호 엑셀 거절 / `%PDF-`·PNG·JPEG·GIF·WEBP·BMP·TIFF·HEIC → 개발 중 / `<html`·`<table` → 웹 문서 거절 / 그 밖의 글자 → CSV.
- xlsx: 시트 10개까지, 시트마다 행 20,000·열 60까지. `sharedStrings`, `inlineStr`, 숫자, `t="b"`·`t="str"`·`t="d"`. 압축 해제 크기(부분 40MB, 합 80MB)를 읽기 전에 확인하고, `<!DOCTYPE`·`<!ENTITY`가 있으면 거절. iterparse로 읽는다.
- CSV: `utf-8-sig` → 안 되면 `cp949`. 구분자는 첫 줄의 쉼표·탭 수로 고른다.
- 돌려주는 값: `{format, encoding, sheets:[{name, rows:[[str|int|float|None,...]]}]}`(기본 자료형만 — `ocr_gate`의 답 복원 허용 목록 안).

## 5. 머리글·값과 대조 규칙 (`rules/arrears.py`)

머리글: 앞 30행에서 별칭과 맞는 칸이 가장 많은 행(공백·괄호 속 단위·`*`를 지우고 비교). 같은 뜻 열이 둘이면 별칭 순서가 앞선 것.

| 뜻 | 입금 내역 별칭(앞이 우선) | 명부 별칭 |
|---|---|---|
| 입금일 | 입금일자·입금일·거래일자·거래일·거래일시·일자·날짜 | — |
| 입금액 | 입금액·입금금액·맡기신금액·납입액·납입금액·입금·금액 | — |
| 출금액 | 출금액·출금금액·찾으신금액·지급액·출금 | — |
| 입금자 | 입금자명·입금자·의뢰인·의뢰인명·보낸분·송금인·입금인·거래기록사항·기록사항·성명·이름·고객명 | 성명·이름·참여자명·가입자명·고객명 |
| 계좌번호 | 적립계좌번호·계좌번호·적립계좌·입금계좌번호·계좌 | 적립계좌번호·적립계좌·계좌번호·계좌 |
| 생년월일 | 생년월일·생일 | 생년월일·생일 |
| 시군 / 읍면동 / 명부 번호 | — | 시군·시군명·거주시군·지역 / 읍면동·행정동 / 신청번호·관리번호 |

값: 날짜 `2026.12.03`·`2026-12-03`·`2026/12/03`·`20261203`·뒤에 시각·엑셀 날짜 수(20000~80000), 금액 `100,000`·`100000원`·`₩100,000`·숫자 칸,
계좌 숫자만(`*`는 가려진 자리로 보고 같은 길이에서 보이는 숫자만 비교), 생년월일 8자리·6자리(30 이상 19xx), 이름은 공백·괄호 속 글자·기호를 지운 한글·영문.

기간: 대상 월 1일 ~ 기준일 → 셈. 기준일 다음 날 ~ 말일 → '기준일 뒤'(세지 않고 메모). 다른 달 → '대상 월 밖'(세지 않고 메모). 날짜 열이 없으면 모두 기간 안으로 보고 가정값에 적는다.
출금(입금 0·빈칸, 출금 > 0)과 0원·음수는 세지 않는다.

입금 한 줄을 사람에게 붙이는 순서(전체 명부 기준, 붙인 뒤 시군 범위로 거름):

| 입금 줄에 있는 값 | 결과 |
|---|---|
| 계좌번호가 명부의 한 사람과 같음 | 그 사람(근거 '계좌번호 일치'). 입금자명이 명부 성명과 다르면 메모 '입금자명이 명부와 다름(가족 명의 입금 등)' |
| 계좌번호가 명부에 없거나 여러 명 | 이름이 같은 사람이 있으면 그 사람 '확인 필요'(계좌번호 다름), 입금은 '맞지 않은 입금' |
| 계좌번호 없음, 생년월일 있음 | 성명+생년월일이 한 사람과 같으면 그 사람('성명·생년월일 일치'). 성명만 같고 생년월일이 다르면 '확인 필요' |
| 계좌번호·생년월일 없음 | 성명이 명부에 한 명 → 그 사람('성명만 일치'). 두 명 이상 → 그 사람들 '확인 필요'(동명이인). 없음 → '맞지 않은 입금'(명부에 없는 이름) |
| 날짜·금액·입금자를 읽지 못함 | '맞지 않은 입금'(이유). 이름이 명부의 한 사람과 같으면 그 사람 '확인 필요' |

사람 한 명의 상태(위에서 붙인 입금으로):

| 조건 | 상태 |
|---|---|
| '확인 필요' 사유가 하나라도 있음(동명이인, 계좌·생년월일 다름, 읽지 못한 입금, 명부에 같은 계좌번호 둘) | 확인 필요 |
| 기간 안 합계 = 월 납입액(나눠 낸 입금 합산, 메모 '두 번에 나눠 입금') | 납입 |
| 기간 안 합계 > 0 이고 다름 | 금액 차이(메모 '부족 n원'·'초과 n원') |
| 기간 안 입금 없음 | 미납(기준일 뒤·대상 월 밖 입금이 있으면 메모) |

- 명단과 맞지 않은 입금이 하나라도 있으면 화면 위 경고 '명단과 맞지 않은 입금 n건 — 가족 명의 입금일 수 있으니 미납 안내 전에 확인하세요'와 미납 줄 메모.
- 명부 경고: 같은 계좌번호 둘, 같은 성명+생년월일 둘, 성명 빈 줄, 14개 밖 시군(도 역할은 그대로 보이고 시군 역할에서는 빠짐).
- 시군 역할: 명부의 시군이 고른 시군인 사람만 결과에 남는다. 다른 시군 사람에게 붙은 입금은 개수만(`out_of_scope`).
- 표 순서: 미납 → 금액 차이 → 확인 필요 → 납입, 그다음 시군(정원 표 순서)·읍면동·성명.

## 6. 역할·지역

- 시군·도만(`ARREARS_ROLES`, 화면 `canUseArrears`가 같은 값). 역할은 화면 범위일 뿐 계정 권한이 아니다(handoff/05 §1과 같음).
- 시군 역할은 `region`이 정원 표(`rules/programs.py` `quota_by_region`)의 14개 시군 중 하나여야 한다. 명부 시군 값은 '전주'·'전주시'를 같게 본다.

## 7. 꺼내기와 P4

- 대조 응답에 xlsx를 base64로 싣는다(`xlsx_sheet.build_xlsx` 재사용, 한 시트). 다시 계산하거나 서버에 남길 필요가 없다.
- 열: 상태, 성명, 생년월일, 시군, 읍면동, 명부 번호, 대상 월, 기준일까지 입금액, 월 납입액과 차이, 맞춘 근거, 확인할 점. 연락처·계좌번호 없음(D19).
- 파일 이름: `적립금_납입확인_<YYYY-MM>_<시군|전체>_<YYYYMMDD>.xlsx`.
- P4: 저장하는 코드는 `ArrearsSheetButton.tsx` 하나다. `run_p4_scenarios.py`에 `OFFICER_ARREARS_ALLOWLIST = {그 파일: 이유}`를 새로 두고 `_scan`이 건너뛰게 한다.
  `OFFICER_SHEET_ALLOWLIST`는 B3 시험이 두 파일로 고정해 건드리지 않는다. 백엔드 새 파일에는 두 낱말을 쓰지 않는다(머리 Content-Disposition 없음).
  `_download_feature_imports`는 신청자 서식 목록만 보므로 영향이 없다.

## 8. 저장하지 않는 설계

- 업로드 본문은 메모리에서 작업 프로세스로 바로 넘긴다. 임시 파일·`demo/storage`·DB 쓰기가 없다.
- 응답은 `no-store`. 화면은 결과를 React 상태에만 두고 sessionStorage에도 넣지 않는다.
- 기록(log)에는 행 수·상태별 개수만 남긴다. 이름·금액·계좌는 남기지 않는다.
- 시험이 대조 전후 DB 행 수와 storage 파일 수가 같은지 본다.

## 9. 시험

- 백엔드 `tests/test_officer_arrears.py`(CI 필수 목록에 넣음):
  규칙(계좌·성명+생년월일·성명만·동명이인·명부에 없음·부족·초과·나눠 입금·가족 명의·기준일 뒤·다른 달·출금·0원·읽지 못한 줄·명부 중복·시군 범위·20일 기준),
  읽기(xlsx sharedStrings·inlineStr·날짜 수·여러 시트·머리글 위 제목 줄, CSV utf-8-sig·cp949·탭, .xls·PDF·사진·HTML 거절, 크기·행·DOCTYPE 한도),
  API(401·400·403·200, no-store, 응답에 전체 계좌번호·연락처 없음, xlsx 머리글, DB·storage 변화 없음, 작업 프로세스 바쁨 503).
- P4 시나리오: 새 허용 목록으로 `[7]` 통과, B3 시험 그대로 통과.
- 화면 `tests/arrears-model.test.ts`: 역할, 경로, 기본 월, 금액 표기, 상태 순서·거르기, base64.
- 화면 lint·build·`node .github/ci/frontend.mjs`.

## 10. 다음 단계 메모 (사진·PDF, 이번 범위 밖)

- 판독은 `ocr_gate.reserve()` → `ticket.run` → `run_isolated(…, seconds=MAX_READ_WALL_SECONDS)`로 체험 링크 서류 판독과 같은 차례(호스트 1건, 대기 8건·90초, 넘치면 503)를 쓴다.
- 글자층 PDF는 PyMuPDF 단어 좌표, 스캔·사진은 `preprocess`(작업량 한도) + `run_ocr("own")` 단어 상자.
- 기울기: 단어 중심을 -5°~5°로 돌려 가로 줄 분포가 가장 날카로운 각을 찾고 줄을 묶는다(예비 측정 사진본 1.8°에서 줄이 한 칸씩 어긋남을 확인).
- 열: 머리글 단어 위치 + 값 모양(날짜·금액·계좌)으로 순서를 지키며 붙인다(오른쪽 정렬 금액 대비).
- 믿음: OCR 점수가 아니라 검증(날짜·금액 형식, 잔액 연결, '합계 n건 금액' 줄 대조)으로 정하고, 검증이 실패한 파일에서 나온 판정은 모두 '확인 필요'.
  사진·PDF에서 찾지 못한 참여자는 '미납'이 아니라 '확인 필요'.
