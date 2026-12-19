# 29 담당자 화면 추가 개발 — 묶음 B (2026-12-15~16)

[← START HERE](README.md)

2026-12-15~16에 두배적금 **담당자 화면**에 기능 네 가지를 더했습니다(PR #67~#71). 이 문서는 무엇이 생겼는지, 코드가 어디 있는지,
켜고 바꾸는 방법, 아직 정하지 않은 것을 한곳에 모읍니다. 상세 설계와 그렇게 만든 이유는 §2에 적은 spec에 있습니다.

- 담당자 요청과 신청자 재제출은 두배적금 공용 백엔드와 양쪽 화면에서 연결됩니다.
- 신청자 쪽 보완은 §6을 참고하세요.
- 작업 기록은 Trellis 부모 태스크 [`12-15-officer-bundle-b`](../apps/savings-officer/.trellis/tasks/12-15-officer-bundle-b/prd.md)(설계 `design.md`, 순서 `implement.md`)와
  보관한 자식 태스크(`apps/savings-officer/.trellis/tasks/archive/2026-12/`)에 있습니다.

## 1. 한눈에 보기

| 번호 | 기능 | 담당자가 보는 것 | 기본 상태 | PR |
|---|---|---|---|---|
| B2 | 신청서 입력 내용 | 상세 화면 오른쪽 2번 칸. 신청인이 서식에 입력한 값을 신청인·비상연락·가구·근로·계좌·기타 6묶음으로 보여 줍니다(날짜는 `YYYY-MM-DD`) | 늘 보임 | #67 |
| B5 | 판독 방식 · 판정일시 | 판독 결과 칸에 고른 서류를 무엇으로 읽었는지(PDF 글자층·자체 OCR·전북AI OCR·시연용 고정 판독·판독 안 함·읽지 못함)와 그 시각을 한 줄로 | 늘 보임 | #67 |
| B1 | 보완 요청 | 시군 담당자가 서류별 사유를 적어 보완을 요청하고 기한과 남은 날을 봅니다. 목록에는 `보완 D-n`·`보완 기한 지남`·`보완 제출`이 붙습니다 | **꺼짐**(기준 버전으로 켬, §4-1) | #68·#69 |
| B3 | 엑셀 저장 | 목록 위 역할 줄의 '엑셀 저장'. 지금 보는 목록과 같은 범위·순서의 xlsx 한 시트 | 시군·도 역할에서만 | #71 |

문서 정리는 #70(spec·Trellis)과 #72(Review 쓰기 경로, 기관 결정 D17·D18)입니다.

## 2. 코드 위치

백엔드 경로는 `apps/savings-officer/demo/backend/`, 화면 경로는 `apps/savings-officer/demo/frontend/` 기준입니다.

| 기능 | 백엔드 | 담당자 화면 | 시험 | 설계(spec) |
|---|---|---|---|---|
| B2 | `officer_form_view.py`(서식1 → 묶음), `api/officer.py` 상세 응답의 `application_form` | `src/pages/officer/ApplicationFormPanel.tsx`, `form-inputs.ts`, `ReviewDetail.tsx` | `tests/test_officer_application_form.py`, 화면 `tests/form-inputs.test.ts` | [officer-documents](../apps/savings-officer/.trellis/spec/frontend/officer-documents.md) |
| B5 | 새 코드 없음(서류에 저장된 판독 계층·엔진·시각을 씀) | `src/pages/officer/reading-source.ts`, `ReviewDetail.tsx` | 화면 `tests/reading-source.test.ts` | 같은 문서 |
| B1 | `rules/supplement.py`(상태·역할·한도), `api/officer.py`(요청 API, 상세·목록의 보완 정보), `models.py`(Review 칸), `rules/programs.py`·`rules/criteria.py`(보완 설정) | `src/pages/officer/SupplementRequest.tsx`, `supplement-model.ts`, `review-draft.ts`, `list-model.ts`, `ApplicationList.tsx`, `src/api.ts`, `src/lib/http-error.ts` | `tests/test_officer_supplement_request.py`, 화면 `tests/supplement-model.test.ts`·`tests/officer-supplement-draft.test.ts` | [officer-supplement](../apps/savings-officer/.trellis/spec/backend/officer-supplement.md) |
| B3 | `xlsx_sheet.py`(표준 라이브러리로 만드는 xlsx), `api/officer_export.py`, `main.py`(라우터 등록) | `src/pages/officer/SheetExportButton.tsx`, `sheet-file.ts`, `OfficerConsole.tsx`, `src/api.ts` | `tests/test_officer_sheet_export.py`, 화면 `tests/sheet-file.test.ts`, P4 시나리오 허용 목록(§5) | [officer-sheet-export](../apps/savings-officer/.trellis/spec/backend/officer-sheet-export.md) |

## 3. API와 DB

### 3-1. 신청서 입력 내용 (B2)

- `GET /api/officer/applications/{id}` 응답에 `application_form`이 더해졌습니다. 묶음마다 `label`과 `rows`(`key`·`label`·`value`) 목록입니다.
- 서식1에 저장된 값을 읽기만 합니다. 판정과 점수에는 쓰지 않습니다.
- 주소·휴대전화·계좌번호 같은 개인정보가 담당자에게 보입니다. 상세 응답과 같은 접근 확인을 거칩니다.

### 3-2. 보완 요청 (B1)

`POST /api/officer/applications/{id}/supplement-request`

```json
{"expected_revision": 3, "role": "city",
 "targets": [{"slot_key": "resident_abstract", "reason": "발급일이 보이도록 전체 쪽을 다시 올려 주세요"}]}
```

- 성공하면 Review의 보완 칸을 쓰고 revision이 1 늘어납니다. 기한은 요청 시각에 이 신청의 기준 버전 `days`를 더한 때입니다.
  응답은 `application_id`·`revision`·`supplement`입니다.
- 담당자 판단과 신청 상태는 바꾸지 않습니다. 앞선 요청이 있으면 `supplement_history_json`으로 옮겨 남깁니다.

| 경우 | 응답 |
|---|---|
| 모르는 역할 / 시군이 아닌 역할 | 400 / 403 |
| 고른 서류 0개 또는 11개 이상, 같은 칸 두 번, 이 신청의 업로드 칸이 아님, 사유 없음 또는 300자 초과 | 400 |
| 심사 결과(Review)가 아직 없음 | 400 |
| 없는 신청, 작성 중인 신청 | 404 |
| 이 신청의 기준 버전이 보완을 허용하지 않음 | 409 `SUPPLEMENT_NOT_ALLOWED` |
| 이미 승인·반려함 | 409 `SUPPLEMENT_AFTER_DECISION` |
| 진행 중인 요청이 있음 | 409 `SUPPLEMENT_ALREADY_OPEN` |
| `expected_revision`이 없음 / 낡음 | 428 / 409 (Review CAS, [05 §3](05-api-auth-and-integrity.md#3-담당자-결정-review-cas)) |

- 보완 상태는 저장하지 않고 계산합니다(`rules/supplement.py`의 `supplement_state`). 요청이 없으면 `none`, 요청 뒤에는 `open`,
  기한이 지나면 `expired`, 보완 제출 시각이 있으면 `submitted`입니다.
- 목록 응답의 행마다 `supplement_state`와 `supplement_deadline`이 붙습니다. 상세 응답에는 `supplement_policy`(허용 여부·일수·표시·요청할 수 있는 서류 칸)와
  `supplement`(진행 중인 요청)가 함께 옵니다.

### 3-3. DB 변경

- `review` 표에 칸 5개가 더해졌습니다: `supplement_targets_json`, `supplement_requested_at`, `supplement_requested_role`,
  `supplement_submitted_at`, `supplement_history_json`. 기한 칸 `supplement_deadline`은 전부터 있었습니다.
- 별도 이전 도구는 없습니다. 백엔드가 시작할 때 `models.py`의 `_add_missing_columns()`가 없는 칸을 더합니다. 기존 행의 값은 비어 있고, 보호 트리거 7개는 그대로입니다.
- 이전 코드로 되돌려도 칸은 남습니다. 이전 코드는 이 칸을 읽지 않으므로 동작에는 영향이 없습니다.

### 3-4. 엑셀 저장 (B3)

`POST /api/officer/application-sheet.xlsx?role=&region=&town=`

- 로그인이 없으면 401, 모르는 역할은 400, 읍·면·동 역할은 403입니다. 시군·도 역할만 받습니다(`SHEET_ROLES`).
- 화면은 탭과 검색어, 접수일 필터, 정렬을 적용한 행의 `application_id`와 `revision`만 순서대로 보냅니다. 일괄 처리용 체크박스는 저장 범위에 영향을 주지 않습니다.
- 서버는 목록 API로 관할을 다시 확인하고 요청받은 순서로 표를 만듭니다. 빈 목록은 머리글만 저장하며 관할 밖의 행, 중복 행, 변경된 심사 버전이 있으면 409로 저장을 중단합니다. 기존 GET은 해당 관할 전체 목록용입니다.
- 열(기관 결정 전 기본값): 신청번호, 시군, 읍면동, 접수일시, AI 판정, 점수, 미비 서류 수, 처리 상태, 보완 상태.
  원본 서류·파일 주소·성명·계좌·연락처는 넣지 않습니다.
- 파일은 `zipfile`과 XML로 직접 만듭니다(새 의존성 없음). 글자 칸은 inlineStr이라 '='로 시작해도 수식이 되지 않습니다. 머리글은 굵게 하고 틀을 고정합니다.
- 응답 머리는 `Content-Disposition: attachment`(파일 이름 `두배적금_신청목록_YYYYMMDD.xlsx`)와 `Cache-Control: private, no-store`입니다.
- '원본은 화면에서만 본다'는 원칙의 예외라 [05 §6](05-api-auth-and-integrity.md#6-외부로-나가는-데이터)에 적었습니다.

## 4. 켜고 바꾸는 방법

담당자 목록에서 접수 상태 옆 **☰ 사업 설정**을 엽니다. 신청 기간은 모든 역할에서 조회할 수 있으며 센터 관리자만 수정할 수 있습니다. 보완 설정은 도·청년허브센터 역할에서만 표시됩니다. 신청 상세에서는 두 설정을 숨깁니다. 로그아웃은 상단 ‘담당자님’ 옆 나가기 아이콘입니다.

검수할 때는 가상 목록에서 역할을 전환하며 표의 위치와 관할을 확인합니다. 시군과 도에서만 엑셀 저장 버튼이 보여야 합니다. 설정 메뉴는 바깥을 누르거나 Esc 키로 닫을 수 있습니다.

### 4-1. 보완 켜기·끄기

- 두배적금 공고문은 "서류 미비가 있는 경우 별도 추가(보충)서류를 요청하지 않고 선발에서 제외"라서 기본은 꺼져 있습니다(`rules/programs.py`의 `supplement_days=None`).
- 담당자 목록에서 도·청년허브센터 → ☰ 사업 설정 → 보완 설정 → 서류 보완 허용을 선택하고 기간을 입력한 뒤 설정 저장을 누릅니다.
- 화면은 도 역할로 심사 기준 새 버전을 만듭니다.
  1. `GET /api/officer/programs/double_savings/criteria?role=province`의 `current`를 받습니다.
  2. 그대로 두고 `supplement`만 `{"allowed": true, "days": 7}`처럼 바꿔 `PUT /api/officer/programs/double_savings/criteria?role=province`로 보냅니다. 버전이 1 오릅니다.
- 새 버전은 그 뒤에 만든 신청에만 적용됩니다(신청은 만들 때의 기준 버전을 씁니다). 이미 있는 신청에는 보완 요청 버튼이 생기지 않습니다.
- 기한이 시작되는 때(`trigger`, 두배적금은 담당자 요청 때)와 일수 옆 표시(`days_note`, 지금 '데모 추정치')는 기준 버전이 아니라 사업 설정을 따릅니다
  (`rules/programs.py`, `rules/criteria.py`의 `read_criteria`). 기관이 일수를 정하면 `supplement_days_note`를 비웁니다.
- 끄려면 `allowed: false`인 새 버전을 만듭니다. 이미 보낸 요청은 기한까지 남습니다.
- 요청할 수 있는 역할은 `rules/supplement.py`의 `SUPPLEMENT_REQUEST_ROLES`(지금 시군)입니다. 화면은 백엔드가 주는 요청 가능 여부를 따릅니다.

### 4-2. 엑셀 열·역할 바꾸기

- 열은 `api/officer_export.py`의 `SHEET_COLUMNS`(머리글과 값을 꺼내는 함수의 쌍)입니다.
- 역할은 같은 파일의 `SHEET_ROLES`와 화면 `sheet-file.ts`의 `SHEET_ROLES`를 함께 바꿉니다.
- 성명·계좌·연락처를 넣기로 하면 개인정보가 담당자 PC에 파일로 남습니다. D18의 보관·파기 결정과 함께 바꾸고,
  `test_officer_sheet_export.py`의 '성명·파일 주소 없음' 검사도 결정에 맞게 고칩니다.

## 5. 지킨 규칙

- 신청자에게는 요청받은 대상 서류, 공개 사유와 보완 일정만 안내합니다. 심사 메모와 판독 정보는 공개하지 않습니다.
  신청자에게 점수·내부 사유·엔진 정보를 보이지 않는 규칙([04](04-safety-and-invariants.md))은 그대로입니다.
- 보완 요청은 Review CAS(`review_revision.update_review`)로만 씁니다. 담당자 판단 저장·일괄 처리와 같은 규칙입니다([05 §3](05-api-auth-and-integrity.md#3-담당자-결정-review-cas)).
- 원본 서류는 여전히 화면 안에서만 봅니다. 심사 화면의 inline 검사는 그대로이고, 파일로 저장되는 것은 B3의 표 하나입니다.
- P4 시나리오(`demo/backend/tests/run_p4_scenarios.py`)의 소스 검사는 `demo/` 아래 코드에 'download'·'attachment'를 쓰지 못하게 합니다.
  예외는 허용 목록에 이유와 함께 올린 파일뿐이고, B3가 `OFFICER_SHEET_ALLOWLIST`에 2개(`backend/api/officer_export.py`, `frontend/src/pages/officer/SheetExportButton.tsx`)를 더했습니다.
  신청자 서식 허용 목록과는 섞지 않습니다. 섞으면 담당자 코드가 신청자 서식 기능을 import하는지 보는 검사가 막습니다.

## 6. 신청자 보완 제출

- 보완 허용은 요청 기능만 켭니다. 시군 담당자가 보완 요청을 보낸 뒤에만 마이페이지에 대상별 파일 입력 칸과 제출 버튼이 나타납니다.
- 신청자 본인이 `POST /api/applications/{id}/supplement`로 요청 시각과 서류별 파일을 함께 보냅니다. 일반 접수가 마감돼도 보완 기한까지 제출할 수 있습니다.
- 서버는 저장 직전에 해당 요청이 유효한지 다시 확인합니다. 보완 파일과 제출 시각은 한 트랜잭션에서 저장하고 심사 버전만 올립니다. 기존 서류와 담당자 판단은 유지합니다.
- 심사 상세의 ‘보완 원본 보기’로 제출된 파일을 열 수 있습니다. 제출 또는 만료 후 다시 요청하면 이전 요청 기록을 보관합니다.

## 7. 기관 결정 대기

| 항목 | 정할 것 | 정하면 바꿀 곳 |
|---|---|---|
| D17 보완 | 보완을 허용할지(공고문 문구와 맞추기), 기한 일수, 요청 주체(지금 시군) | 기준 버전(§4-1), `SUPPLEMENT_REQUEST_ROLES`, `supplement_days_note` |
| D18 엑셀 | 넣을 열(성명·계좌번호·연락처 포함 여부), 저장할 수 있는 역할·범위, 담당자 PC에 남는 파일의 보관·파기 | `SHEET_COLUMNS`, `SHEET_ROLES`(백엔드·화면), 시험(§4-2) |

기관 회신 양식에는 [12](12-institution-decisions.md)·[21](21-institution-decision-request.md)의 D17·D18로 올렸습니다(PR #72).

## 8. 시험과 확인

- 새 백엔드 시험 3개를 CI 필수 목록(`apps/savings-officer/.github/ci/backend.py`)에 넣었습니다: `test_officer_application_form`,
  `test_officer_supplement_request`, `test_officer_sheet_export`.
- 새 화면 시험은 `demo/frontend/tests/`의 `form-inputs`, `reading-source`, `supplement-model`, `officer-supplement-draft`, `sheet-file` 5개입니다.
- 접근 제어 시험(`test_access_control.py`)은 라우트를 모아 확인하므로 새 경로도 자동으로 포함합니다.
- #67~#71은 모두 통합 CI 8개가 통과한 뒤 병합했습니다.
- 알려진 간헐 실패: P4 시나리오의 '총점 숫자(99) 없음' 검사가 응답의 `document_version` 해시 속 '99'에 가끔 걸립니다.
  묶음 B 전의 main에서도 나는 오탐이고, 응답에 점수 항목은 없습니다.

## 9. B5 조사 — 같은 견본인데 판정이 달랐던 이유

- 기관 의견: 같은 체험용 견본으로 낸 두 신청의 담당자 확인 사유 수가 달랐습니다.
- 원인: 두 신청 사이(2026-11-26 저녁)에 '시연용 고정 판독'을 끄고 견본도 실제로 판독하게 바꿨습니다. 두 신청은 서로 다른 판독 방식으로 판정됐습니다.
  코드 결함이 아니어서 고치지 않았습니다.
- 다시 헷갈리지 않도록 B5의 '판독 방식 · 판정일시' 줄을 넣었습니다. 상세: [research/b5-cause.md](../apps/savings-officer/.trellis/tasks/12-15-officer-bundle-b/research/b5-cause.md).

## 10. 자주 받는 질문: 실제 발급 PDF가 모두 '원본 확인 필요'로 나옵니다

2026-12-16부터 신청자 화면(두배적금·청년정책)에는 이 안내가 나오지 않습니다(`업로드됨`과 `다시 올려 주세요`만 보입니다).
2026-12-17부터 새로 판독한 PDF는 [자체 OCR 대조](33-pdf-render-match.md)를 거칩니다. 담당자 상세의 ‘판독 방식’에서 대조 여부를 확인할 수 있습니다.

- 초본은 신청인·본인·발급일·주소이력과 끝 표시를 대조합니다. 쪽표기가 있으면 전체 쪽 수도 확인합니다. 대조를 마치지 못하면 판독 결과의 메모에서 해당 항목과 식별 가능한 쪽 번호를 확인합니다. 스캔 초본과 대조가 끝나지 않은 초본은 확인이 필요합니다.
- 다른 지원 PDF도 화면과 글자층의 판독값이 일치하면 글자층을 이유로 보류하지 않습니다. 이전 판독 결과는 소급 변경하지 않습니다.
- 건강보험료 납부확인서·자격확인서: 가입자 명의를 담당자가 대조합니다(`NHIS_SUBSCRIBER_IDENTITY_REVIEW`, 피부양자는 명의가 다를 수 있음).
- 글자가 그림뿐인 PDF: 자체 OCR로 읽습니다. 금액 합계·날짜 순서·표 칸 같은 판독 검증이 실패하면 신뢰도를 낮춰 담당자 확인으로 보냅니다.

설계 근거는 [27](27-final-submission-guidance-and-performance.md)("읽기 불확실성은 원본 확인 필요로 표시하고 제출을 허용한다")과
신청자 spec [applicant-ux-contract](../apps/savings-applicant/.trellis/spec/frontend/applicant-ux-contract.md)입니다.
안내가 오류처럼 읽힌다는 의견이 있으면, 안내 문장은 `apps/savings-officer/demo/backend/api/common.py`의 `_READING_NOTICES`에서,
배지 이름은 신청자 화면 `apps/savings-applicant/demo/frontend/src/lib/document-status.ts`에서 바꿉니다(신청자 화면 담당과 함께).
