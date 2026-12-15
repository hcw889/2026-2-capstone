# 설계 — 두배적금 담당자 화면 묶음 B

경로는 따로 적지 않으면 `apps/savings-officer/demo/` 기준이다. 결정 번호(D1~D5)는 `prd.md`를 따른다. 파일 주인은 프롬프트 4절과 같다.
- B가 고치는 파일: `frontend/` 전체, `backend/api/officer.py`, `officer_auth.py`, `officer_summary.py`, `review_reasons.py`, `review_revision.py`, 새로 만드는 파일
- B가 주인이고 A와 함께 쓰는 파일: `models.py`, `main.py`, `rules/programs.py`, `rules/criteria.py`, `tests/run_p4_scenarios.py`
- A 소유라 고치지 않는 파일: `api/review.py`, `api/documents.py` 등

## 0. 공통 원칙
- 판정·OCR·엔진은 건드리지 않는다(`upload_assessment.py`, `engine*/`, `ocr/`). 담당자 화면은 저장된 값만 보이고 다시 판정하지 않는다.
- 새 코드(주석·변수 이름 포함)에는 'download'·'attachment'를 쓰지 않는다. P4 허용 목록에 이유와 함께 올린 B3 파일 2개만 예외다.
- 담당자가 쓰는 값은 모두 `review_revision.update_review` CAS를 거친다(428·409, 트리거가 revision +1만 허용).
- 새 DB 칸에는 기본값(NULL·빈 목록)을 둔다. `_add_missing_columns`가 기존 DB(체험 링크 포함)에 칸을 더하는데, 되돌릴 수 없으니 칸 목록은 한 번에 정해 넣는다.
- 신청자 응답에는 점수·내부 사유·신뢰도가 새로 실리지 않게 한다. 신청자 API는 A 소유다.

## 1. B2 신청서 입력 내용 + B5 판독 방식 표시 (PR-1)

### 백엔드
- 새 파일 `backend/officer_form_view.py`
  - `application_form_view(app) -> list[dict]`는 `app.form1_json`을 묶음별 표로 바꾼다.
  - 모양: `[{key, label, rows: [{key, label, value}]}]`
  - 묶음과 필드는 prd의 표를 따르고, 필드 이름은 신청자 서식 화면의 용어를 그대로 쓴다.
- 값 변환
  - 날짜(`birth`·`transferIn`·`employedAt`)는 `forms/values.format_date`로 `YYYY-MM-DD`로 바꾼다.
  - 목록(`referralPaths`)은 `, `로 잇는다.
  - 빈 값은 `null`이고, 화면이 '입력 없음'으로 보인다.
  - 선택형 값(성별·근로유형 등)은 서식 보기 글자가 그대로 저장돼 있어(`forms/values.py`의 `group.보기` 체크) 바꾸지 않는다.
- `review_detail`(`api/officer.py:905`)에 `"application_form": application_form_view(app)`를 더한다.
  - 초안 404, 담당자 로그인, `no-store` 같은 기존 규칙을 그대로 따른다.
  - 계좌번호·연락처는 가리지 않는다. 작성 서식 PDF와 같은 수준이다(prd R2-4).
- 신청자 API는 고치지 않는다. 시험으로 신청자 `/status`·상세 응답에 `application_form`이 없음을 확인한다.

### 프런트
- `src/pages/officer/form-inputs.ts`: 응답을 표 줄로 바꾸는 순수 함수와 '입력 없음' 처리.
- `src/pages/officer/ApplicationFormPanel.tsx`: 묶음별 `<dl>`. 묶음마다 `<details open>`으로 접을 수 있다.
- `ReviewDetail.tsx`
  - 오른쪽 패널 순서를 1 최종 판정 → **2 신청서 입력 내용** → 3 심사표 → 4 판독 결과 → 5 담당자 처리로 바꾼다(D4).
  - 심사표가 없을 때의 번호도 맞춘다.
- B5 판독 방식 표시(D5)
  - `src/pages/officer/reading-source.ts`: `readingSource(ocr_tier, ocr_engine) -> string`. 아래 표대로 옮기고, 모르는 값은 '기타(원문 값)'로 둔다.

    | 응답 값 | 화면 이름 |
    |---|---|
    | `fixture` | 시연용 고정 판독(견본 전용, 11-26 저녁 이전) |
    | `pdftext`, 또는 `localocr` + 엔진 `pdftext` | PDF 글자층 |
    | `own`, 또는 `localocr` + 엔진 `own` | 자체 OCR |
    | `jbai` | 전북AI OCR |
    | `manual` | 판독 안 함(담당자 확인) |
    | `none` | 읽지 못함 |

  - 판독 결과 칸(새 번호 4) 머리 아래에 한 줄 '판독 방식 · 판정한 때(`uploaded_at`)'를 보인다.
  - 값은 이미 응답에 있다(`api/officer.py` `_document_view`: `ocr_tier`·`ocr_engine`·`uploaded_at`). 실제 값과 표는 구현할 때 코드로 다시 맞춘다.
- 화면 spec `.trellis/spec/frontend/officer-documents.md`의 칸 순서 문단을 고친다(영어로 쓴다).

### 시험
- 백엔드 `tests/test_officer_application_form.py`
  - 상세에 묶음·라벨·날짜 형식이 나오는지 본다.
  - 빈 칸은 `null`이다.
  - 초안은 404다.
  - 신청자 응답에 `application_form`이 없다.
  - 이 파일을 `.github/ci/backend.py` 필수 목록에 넣는다.
- 프런트 `src/pages/officer/form-inputs.test.ts`, `reading-source.test.ts`(Node 시험, `frontend.mjs`가 자동으로 집어 감).
- `pytest demo/backend/tests/test_officer_frontend_integration.py`가 계속 통과해야 한다.

## 2. B1 보완 요청 — 담당자 쪽 (PR-2 백엔드, PR-3 화면)

### 2-1. 선택지 비교 (D1에서 '보완 전용 칸·API'로 정함)

| | (가) 판단(DECISIONS)에 '보완 요청' 추가 | (나) 보완 전용 칸·API ✅ |
|---|---|---|
| 서류별 대상·사유 | 판단 칸에 담을 곳이 없어 결국 새 칸이 필요 | 처음부터 전용 칸 |
| 뒤이은 승인·보류 | 판단 칸을 덮어 보완 기록이 사라짐 | 판단과 따로 남음 |
| 일괄 처리 | 서류별 사유가 없어 맞지 않음 | 건별만(일괄 없음) |
| 목록 분류·역할 라벨 | '처리 완료' 분류와 라벨이 바뀜 | 그대로, 칩만 더함 |
| CAS | 같음 | 같음(`update_review`) |

### 2-2. 데이터 (models.py, 한 번에 넣음 — A 계약과 같음)
Review에 더하는 칸(모두 기본 NULL):

| 칸 | 형 | 뜻 |
|---|---|---|
| `supplement_targets_json` | JSON 목록 | `[{slot_key, label, reason, document_id}]` — 요청 당시 서류 번호(없으면 null) |
| `supplement_requested_at` | datetime | 담당자가 요청한 시각 |
| `supplement_requested_role` | str | `town`·`city`·`province` |
| `supplement_submitted_at` | datetime | 신청자가 보완 제출한 시각(A가 씀) |
| `supplement_history_json` | JSON 목록 | 다시 요청할 때 앞 요청을 통째로 옮겨 둠(감사용) |

- 기한은 이미 있는 `supplement_deadline`을 그대로 쓴다. 취업패키지의 자동 기한과 같은 칸이다.
- 상태는 저장하지 않고 계산한다.
  - `none`: 요청 시각이 없다.
  - `open`: 요청했고, 아직 제출하지 않았고, 지금이 기한 전이다.
  - `expired`: 요청했고, 제출하지 않았고, 기한이 지났다.
  - `submitted`: 보완을 제출했다.
- 신청 상태(`Application.status`)와 담당자 판단 칸은 바꾸지 않는다.

### 2-3. 정책 (programs.py·criteria.py)
- `ProgramConfig`에 `supplement_trigger: "submission" | "officer"`를 둔다. 취업패키지는 `submission`(지금 동작), 두배적금은 `officer`다.
- 기준 버전 보완 블록을 `{allowed, days, trigger}`로 넓힌다.
  - `trigger`는 사업에서 나오고, PUT으로는 바꿀 수 없다.
  - 옛 버전은 `read_criteria`가 사업 기본값으로 채운다. DB는 쓰지 않는다.
- 두배적금 기본값은 지금처럼 `allowed=False, days=None`이다.
- 켜는 방법: 도 역할이 `PUT /api/officer/programs/double_savings/criteria`에 `supplement {allowed: true, days: 7}`를 보내 새 기준 버전을 만든다(`api/criteria.py:180`, 이미 있음).
  - 새 버전은 그 뒤 새로 만드는 신청에만 붙는다. 기존 신청은 그대로다.
  - 화면은 만들지 않는다. 체험 링크에서는 사용자 확인 뒤 운영 명령으로 한다(D2).
- 기한 7일은 '(데모 추정치)'다. 도청 결정 전까지 담당자 화면의 기한 옆에 '(데모 추정치)'를 붙인다. 사업 설정에 `supplement_days_note`를 두고, 도청이 정하면 지운다.
- 자동 기한(`api/review.py:647`, A)은 `trigger == "submission"`일 때만 붙게 A가 고친다(계약).

### 2-4. API (api/officer.py)
`POST /api/officer/applications/{id}/supplement-request`
- 요청 본문: `{expected_revision: int, role: str, targets: [{slot_key: str, reason: str}]}` (`extra=forbid`)
- 처리
  1. 역할을 확인한다.
  2. 신청을 다시 읽고 확인한다(기준 버전 보완 허용, `trigger=officer`).
  3. 대상을 검증한다.
  4. 같은 쓰기 트랜잭션 안에서 `update_review`로 저장한다(revision +1).
     - 기한 = 지금 + `days`
     - 다시 요청하는 경우 앞 요청을 `supplement_history_json`에 덧붙이고, `supplement_submitted_at`을 비운다.
- 응답: `{application_id, revision, supplement}` — 아래 상세 블록과 같은 모양이다.

| 조건 | 응답 |
|---|---|
| 역할 값 오류 | 400 |
| 요청할 수 없는 역할(기본은 `city`만 허용, 도청 결정에 따라 바꿈) | 403 |
| 신청 없음·초안 | 404 |
| 기준 버전이 보완을 허용하지 않음 또는 `trigger != officer` | 409 `SUPPLEMENT_NOT_ALLOWED` |
| 이미 승인·반려됨 | 409 `SUPPLEMENT_AFTER_DECISION` |
| 진행 중인 요청 있음(`open`) | 409 `SUPPLEMENT_ALREADY_OPEN` |
| 대상 0개·11개 이상, 같은 서류 중복, 체크리스트에 없는 서류 칸, 사유 빈칸·300자 초과 | 400 (서버 문구) |
| `expected_revision` 없음 | 428, 형식 오류는 422 |
| 그사이 바뀜 | 409 `REVIEW_REVISION_CONFLICT` |

- 대상 서류 칸은 `checklist_for(app)`의 업로드 칸 기준이다. 올리지 않은 필수 서류도 대상이 될 수 있다.
- 조회 응답
  - 상세 `supplement`
    - 취업패키지(`submission`)는 지금 모양 그대로다(P5 시험 유지).
    - 두배적금(`officer`)은 요청이 없으면 null이다.
    - 요청이 있으면 `{days, deadline, days_left, hours_left, expired, notice, state, targets, requested_at, requested_role, submitted_at, days_note}`다.
    - `_supplement_view`는 현재 사업 설정이 아니라 신청 건의 기준 버전을 보도록 고친다.
  - 상세 `supplement_policy`: `{allowed, days, trigger, can_request, days_note}`. `can_request`는 역할·판단·진행 중 요청을 반영한다.
  - 목록 행: `supplement_state`, `supplement_deadline`.

### 2-5. 화면 (PR-3)
- 최종 판정 칸의 고정 경고(`ReviewDetail.tsx:162`)
  - `supplement_policy.allowed`가 거짓이면 그대로 둔다.
  - 참이면 보완 상태 줄로 바꾼다: '보완 요청 중 · D-3(12-20 14:00까지, 데모 추정치)', '보완 제출됨', '보완 기한 지남'.
- 담당자 처리 칸에 '보완 요청' 묶음(`can_request`일 때만)
  - 서류 칸 체크, 서류별 사유 입력, 기한 미리보기, '보완 요청 보내기' 버튼
  - 저장 오류(409·428)는 판단 저장과 같은 문구·처리(`review-save.ts`)를 쓴다.
  - 보낸 뒤 상세를 다시 읽는다.
- 목록(`ApplicationList.tsx`, `list-model.ts`)
  - 처리 상태 칩 옆에 보완 칩: 진행 중이면 'D-n', 그 밖에 '보완 제출', '기한 지남'.
  - 분류(4개 탭)는 바꾸지 않는다.
  - 목록 상단 필터에 '보완 진행 중만' 체크를 둘지는 PR-3에서 화면을 보고 정한다(선택).
- spec `officer-documents.md`에 보완 블록·칩·오류 표를 더한다. `access-control.md`에 새 경로가 담당자 보호 범위임을 적는다.

### 2-6. '시군 담당자 권한'의 한계
- 역할은 로그인 뒤 고르는 화면 범위이고 계정별 권한이 아니다(handoff/05 §1). 담당자 비밀번호를 아는 사람은 누구나 시군 역할을 고를 수 있다.
- 실제 권한 분리(RBAC)는 이 범위 밖이다. 문서와 회신에 이 한계를 적는다.
- 버튼은 기본으로 시군 역할에서만 보인다. 도청 주무관 요청('시군 담당자가 보완을 요청할 수 있는 권한')을 따른 것이다. 도청이 읍·면·동을 정하면 상수 하나를 바꾼다.

### 2-7. 기존 신청과 시연 데이터
- 기존 두배적금 신청(체험 링크 포함)은 보완 없는 기준 버전이라 버튼이 생기지 않는다. 기존 경고도 그대로 보인다.
- D2에 따라 켜게 되면, 시연 직전에 새 기준 버전을 만든다. 그 뒤 새로 만든 합성 신청으로 시연한다.
  - 끌 때는 `allowed=false`인 기준 버전을 하나 더 만든다. 이미 요청된 건은 기한까지 유지된다.
  - 기준 버전 행은 지울 수 없다(이력).
- 반영하면 체험 DB에 새 칸 5개가 생긴다. 기존 행은 NULL이고, 되돌린 옛 코드는 이 칸을 무시한다.

## 3. B3 엑셀 저장 (PR-4, 도청과 열·범위를 정한 뒤)

### 3-1. 방식 비교 (D3에서 xlsx로 정함)

| | xlsx ✅ | 클립보드 | CSV |
|---|---|---|---|
| 요청 충족 | 엑셀 파일 그대로 | 붙여 넣기 우회 | 서식 없는 파일 |
| P4 | 파일 2개 허용 목록 | 변경 없음 | 파일 2개 허용 목록 |
| 의존성 | 표준 라이브러리 | 없음 | 표준 라이브러리 |
| 한글·서식 | 머리글·열 너비 지정 가능 | 엑셀이 처리 | BOM 필요, 서식 없음 |

### 3-2. 구현
- `backend/xlsx_sheet.py`: 순수 xlsx 작성기
  - `zipfile` + XML로 한 시트를 만든다(`[Content_Types].xml`, `_rels/.rels`, `xl/workbook.xml`, `xl/_rels/workbook.xml.rels`, `xl/styles.xml`, `xl/worksheets/sheet1.xml`).
  - 글자는 inlineStr, 수는 n으로 쓰고 수식은 쓰지 않는다.
  - XML을 이스케이프하고, 제어문자는 지운다.
  - 금지 단어가 없다.
- `backend/api/officer_export.py` (P4 허용)
  - `GET /api/officer/application-sheet.xlsx?role=&region=&town=`
    - `/applications/{application_id}`(정수) 경로와 겹치지 않게 경로를 따로 둔다.
    - 담당자 보호 미들웨어(`officer_auth.py:140`, `/api/officer/` 전체)와 경로별 로그인 시험(`test_access_control.py:177`, 경로를 자동으로 셈)이 그대로 적용된다.
  - 목록 API와 같은 범위 계산(`_scope`)을 쓴다. 두배적금만 대상이다.
  - 열은 모듈 상수 `EXPORT_COLUMNS`(도청 결정)를 따른다.
  - 응답 헤더: `Content-Disposition: attachment; filename*=UTF-8''두배적금_신청목록_YYYYMMDD.xlsx`, `Cache-Control: private, no-store`
  - 허용 역할은 기본으로 시군·도(`can_bulk`)다. 도청이 정한다.
- `frontend/src/pages/officer/SheetExportButton.tsx` (P4 허용)
  - 목록 화면의 버튼이다. `fetch`로 받은 Blob을 파일로 저장한다.
  - `api.ts`에는 금지 단어 없이 `fetchOfficerSheet()`만 둔다.
- `tests/run_p4_scenarios.py`
  - `OFFICER_SHEET_ALLOWLIST`를 따로 둔다(파일 → 이유).
  - `_scan`이 두 목록을 모두 건너뛰게 한다.
  - 신청자 서식 목록(`APPLICANT_FORM_FILE_ALLOWLIST`)에 섞지 않는다. 섞으면 `_download_feature_imports`가 담당자 목록 화면의 import를 막는다.
  - [6] 심사 세션 inline 검사는 그대로 둔다.
- 기본 열 후보(도청 결정 전 제안): 신청번호, 시군, 읍면동, 접수일시, AI 판정, 점수, 미비 서류 수, 처리 상태, 보완 상태.
  - 성명·계좌·연락처 같은 입력값은 도청이 정하면 넣는다.
  - 원본 서류와 파일 주소는 넣지 않는다.
- 시험(`tests/test_officer_sheet_export.py`)
  - 범위별 행 수와 머리글을 본다.
  - 원본 파일 주소가 없음을 본다.
  - 허용되지 않은 역할은 403이다.
  - zip을 다시 열어 XML을 파싱할 수 있는지 본다.
  - P4가 통과하는지 본다.

## 4. B5
- 코드 수정 없음(원인은 S1 안전조치). 회신 문안은 `research/b5-cause.md` §4에 있다.
- 화면 개선은 1절 B2에 포함한다(D5).

## 5. 호환·되돌리기
- PR별로 되돌릴 수 있다. PR-1과 PR-3은 화면·응답에 필드를 더할 뿐이다.
- PR-2는 DB 칸을 더하는데, 되돌린 코드는 새 칸을 무시하므로 문제없다.
- 체험 링크 반영은 `apply.sh`로 한다. 실패하면 자동으로 되돌리고, DB 되돌림 사본을 만든다.
  - 반영 뒤 새 칸은 남는다.
  - 기준 버전을 켠 뒤 되돌릴 때는 `allowed=false` 버전을 하나 더 만든다.
- A 병합 전에는 신청자 화면이 바뀌지 않는다.
  - B1 백엔드만 반영되면 신청자 `/status`의 보완 블록은 지금처럼 null이다. 두배적금 기준 버전이 보완을 허용하지 않기 때문이다.
  - D2에 따라 A가 끝나기 전에는 켜지 않는다.
