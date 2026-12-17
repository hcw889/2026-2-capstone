# 05 API·권한·CAS·DB·파일 무결성

[← START HERE](README.md)

API 목록은 서버를 띄운 뒤 `http://127.0.0.1:8000/docs`(youth 8010)에서 봅니다. 여기서는 바꿀 때 깨면 안 되는 규칙만 정리합니다.

## 1. 두 종류의 사용자

| 사용자 | 인증 | 볼 수 있는 것 |
|---|---|---|
| 신청자 | 본인인증 **데모**(실제 본인확인 연동 아님) 뒤 신청 소유 쿠키. 쿠키 해시를 신청 행과 대조 | 자기 신청·원본, 허용된 상태·재업로드 사유. 내부 판정·신뢰도·담당자 사유·대체 사유는 보이지 않음 |
| 담당자 | `OFFICER_PASSWORD` 로그인 → 서명된 세션 쿠키(`/api` 경로, HttpOnly, SameSite=Lax, 8시간). `OFFICER_SESSION_SECRET`이 서명 키 | 신청 목록·원본·판독 근거·사유, 메모·결정 |

- 두 값 중 하나라도 없으면 담당자 API는 503으로 막힙니다. 프런트에 비밀값을 넣지 않습니다.
- 읍면동/시군/도 역할 선택은 **화면 범위**입니다. 담당자별 계정·권한(RBAC)은 구현돼 있지 않습니다.
- 세션은 단일 프로세스를 가정합니다. 여러 worker 프로세스로 띄우는 구성은 검증되지 않았습니다.
- 상세: officer [access-control](../apps/savings-officer/.trellis/spec/backend/access-control.md),
  youth [generic-access 관련 spec 목록](../apps/youth/.trellis/spec/backend/index.md).

### 같은 호스트에서 두 사업 함께 쓰기

- 포트가 달라도 같은 호스트의 브라우저 쿠키는 공유됩니다. 담당자 로그인은 두배적금 `savings_officer_session`, 취업지원 `youth_officer_session`을 사용합니다. 서명에 사업별 쿠키 이름을 포함하고 로그아웃은 해당 세션만 종료합니다.
- 이전 공용 `officer_session` 쿠키는 어느 사업에서 발급했는지 구분할 수 없어 사용하지 않습니다. 변경 전에 로그인한 담당자는 사업별로 다시 로그인하세요.

### 제출한 신청 다시 열기

- 두배적금 신청 화면 또는 취업지원 마이페이지를 새 탭에서 열면 `GET /api/applicant/resume`으로 그 브라우저에 조회 가능한 제출 건이 있는지 확인합니다. 접수 마감은 신규 신청에 적용하며 기존 신청 조회와 요청받은 보완은 계속 허용합니다.
- `POST /api/applicant/resume`은 신청별 쿠키 해시와 본인인증 당시 성명·생년월일·휴대폰 번호 뒤 네 자리가 모두 일치하는 제출 건만 반환합니다. 한 건이면 마이페이지로 이동하며 여러 건이면 신청번호와 접수일시로 선택합니다. 이 과정은 초안이나 새 인증 정보를 만들지 않습니다.
- 두배적금은 `savings_access_{id}`, 취업지원과 범용 청년사업은 `youth_access_{id}`를 씁니다. 내부 번호가 같아도 한쪽 신청을 만들 때 다른 사업의 소유 정보를 덮어쓰지 않습니다.
- 이전 공용 `applicant_access_{id}`는 해당 신청의 소유자 해시와 일치할 때만 인정합니다. 신청을 불러오거나 본인정보가 일치하는 제출 건을 조회하면 같은 토큰을 사업별 이름으로 옮깁니다. 공용 쿠키가 이미 사라졌거나 다른 값으로 덮어써졌다면 자동으로 복구할 수 없습니다.
- 위 조회 기능(`/api/applicant/resume`)은 같은 브라우저에서 소유 쿠키가 유지되는 경우에만 동작합니다.
- 다른 기기에서 다시 열기(12-17, 묶음 A3):
  - 두배적금 본인인증에서 성명(공백 무시)·생년월일·휴대폰 11자리가 같은 신청이 이미 있으면 새 신청을 만들지 않습니다.
  - 그 신청에 **새 소유자 토큰**을 줍니다. 작성 중이면 서식 작성, 제출했으면 마이페이지로 엽니다.
  - 앞 기기의 쿠키는 그때부터 403입니다. 같은 사람 키 `identity_json.match_key`는 응답에 나오지 않습니다.
  - 데모 본인인증은 아무 값이나 받으므로, 이 정보를 아는 사람은 그 사람의 신청을 열 수 있습니다. 운영에서는 인증기관 연계정보(CI)로 바꿔야 합니다([31 §7](31-applicant-bundle-a.md#7-남은-위험과-기관-결정)).

### 신청 취소 (12-17)

- 신청자는 마이페이지 맨 아래 '신청 취소'에서 자기 신청을 취소합니다(두배적금·취업지원·범용 청년사업). `POST /api/applications/{id}/cancel`은 소유자 쿠키가 있어야 하고, 제출과 같은 신청별 쓰기 잠금과 `BEGIN IMMEDIATE` 안에서 상태를 확인합니다.
- 취소할 수 있는 때: 작성 중(`draft`), 제출(`submitted`), 보류(`reviewing`), 보완 요청 중. 담당자가 승인·반려를 저장한 뒤(`decided`)에는 409입니다. 신청 기간과는 관계없습니다. 이미 취소한 신청에 다시 보내면 같은 결과를 돌려줍니다.
- **지우지 않습니다.** 상태를 `cancelled`로 바꾸고 `application.cancelled_at`을 남깁니다. 서류·동의·서식·파일과 심사 기록(Review, 보호 트리거)은 그대로입니다. 취소한 신청에는 서식·서류·동의·제출·보완 쓰기가 모두 409입니다.
- 담당자 화면에서는 숨깁니다(사용자 결정): 목록·엑셀·AI 종합의견 미리 만들기·가구 중복 대조·선착순 순번에서 빠지고, 상세·판단·일괄 판단·보완 요청·판독값 수정·서식 열람·원본 파일 열람은 404 "신청자가 취소한 신청입니다"입니다(신청자 본인은 마이페이지에서 자기 원본을 계속 봅니다). 담당자 판단도 같은 쓰기 트랜잭션에서 상태를 확인하므로, 신청자 취소와 겹쳐도 취소한 신청에 판단을 덮어쓰지 않습니다. 구현은 `models.SUBMITTED_STATUSES`(담당자에게 보이는 상태)와 `CANCELLABLE_STATUSES`입니다.
- 같은 사람이 다시 본인인증하면 취소한 신청으로 잇지 않고 새 신청을 만듭니다(A3의 `identity_match`가 `cancelled`를 건너뜀). 제출한 신청 다시 열기(`/api/applicant/resume`)도 취소한 신청은 보이지 않습니다.
- 이미 저장된 다른 신청의 가구 연관 기록(`related_applications`)은 고쳐 쓰지 않습니다. 그 신청 상세에 취소한 신청 번호가 남아 있을 수 있고, 그 번호를 열면 위 404가 납니다.
- 신청자 화면에는 취소를 되돌리는 기능이 없습니다. 운영자가 되돌려야 하면 DB에서 `status`를 원래 값으로 바꾸고 `cancelled_at`을 비웁니다. 원래 값은 `submitted_at`이 비었으면 `draft`, Review의 `officer_decision`이 `hold`이면 `reviewing`, 그 밖에는 `submitted`입니다.
- 데모 본인인증은 아무 값이나 받으므로, 남의 성명·생년월일·휴대폰 번호를 아는 사람은 A3로 그 사람의 두배적금 신청을 이어 열어 취소할 수도 있습니다. 운영에서는 인증기관 연계정보(CI)가 필요합니다([31 §7](31-applicant-bundle-a.md#7-남은-위험과-기관-결정)).
- 취소한 신청의 보관·파기 기간, 담당자에게 취소 사실을 알릴지, 선정 뒤 포기 절차는 기관 결정입니다([12 D21](12-institution-decisions.md)).
- 시험: 두 앱의 `test_applicant_cancel`(CI 필수). 상세 규격: `apps/savings-officer/.trellis/spec/backend/applicant-cancel.md`, `apps/youth/.trellis/spec/backend/applicant-cancel.md`.

## 2. 원본 파일 접근과 문서 번호 재사용

`Document.id`는 SQLite rowid라 **가장 최근 문서를 지우면 같은 번호가 다시 쓰입니다.** 그래서 소유 확인과 파일 조회를 다른 단계에서
하면 그 사이에 번호가 다른 신청자의 문서로 바뀔 수 있습니다(11-29 실서버 재현, 수정됨).

불변식: **문서 번호로 다시 찾아 파일을 내주는 모든 경로는 같은 조회 안에서 소유를 다시 확인합니다.** `GET /api/files/{id}`는
미들웨어가 확인한 신청을 요청 상태(`api.files.AUTHORIZED_APPLICATION`)에 두고, 처리기가 찾은 문서의 신청이 다르면 403입니다.
교체 업로드는 항상 새 문서 번호를 받습니다(옛 번호는 403). 시험: `test_file_owner_recheck`, `test_upload_replacement_ids`.
상세: [upload-recovery '문서 번호 재사용 (11-29)'](../apps/savings-officer/.trellis/spec/backend/upload-recovery.md),
[stored-path-exposure](../apps/savings-officer/.trellis/spec/backend/stored-path-exposure.md)(응답에 서버 저장 경로를 싣지 않음).

### 문서 버전과 삭제 조건 (PR #58)

문서 응답·목록·체크리스트는 같은 `document_version`과 `?version=...` 원본 URL을 제공합니다.
`DELETE /api/applications/{application_id}/documents/{document_id}`는 사용자가 확인한 버전을
`If-Match: "<document_version>"`으로 보내야 합니다. 소유권·신청 소속·초안 여부 확인 뒤,
기존 쓰기 트랜잭션 안에서 버전을 검사하고 저널·파일·행을 변경합니다.

| 결과 | 의미와 화면 처리 |
|---|---|
| 428 | 조건 누락. 현재 목록·원본을 다시 확인하도록 안내 |
| 412 | 오래되거나 잘못된 조건. 입력·파일을 유지하고 새 버전으로 자동 삭제 재시도 금지 |
| 200 | 현재 원본을 명시적으로 확인한 뒤 해당 버전 삭제 |

옛 버전 원본 URL은 문서 번호가 재사용돼도 404이며 새 원본을 열지 않습니다. 버전은 권한 토큰이 아니므로
기존 인증·소유권 검사도 필요합니다. 업로드 응답 유실 뒤에는 ID와 버전을 함께 재조회하고 중복 POST를 피합니다.
시험: 두 앱의 `test_document_version`, 프런트 `document-version-delete.test.ts`.
실제 두 탭 검증과 응답 지연 주입의 범위는 [24](24-service-completeness-audit.md)에 있습니다.

## 3. 담당자 결정: Review CAS

- 신청마다 Review 한 행, `revision`은 1부터 시작해 담당자 쓰기가 성공할 때마다 1 증가.
- `POST /api/officer/applications/{id}/decision`은 `expected_revision`이 필수: 없으면 **428** `REVIEW_REVISION_REQUIRED`,
  형식 오류 **422**, 다른 담당자가 먼저 바꿨으면 **409** `REVIEW_REVISION_CONFLICT`(덮어쓰지 않음).
- 일괄 `POST /api/officer/applications/decisions`는 선택한 모든 신청의 `expected_revisions`가 필요하고, 하나라도 충돌하면 전부 되돌립니다.
- 두배적금 보완 요청 `POST /api/officer/applications/{id}/supplement-request`(12-15, 묶음 B)도 같은 규칙으로 Review를 씁니다.
  `expected_revision`이 필수이고(428·422·409 같음), 성공하면 revision이 1 늘고 새 `revision`을 돌려줍니다.
  역할(기본은 시군만, 아니면 403)·기준 버전의 보완 허용·최종 결정 여부는 쓰기 전에 확인합니다(409 `SUPPLEMENT_*`).
  상세: [officer-supplement](../apps/savings-officer/.trellis/spec/backend/officer-supplement.md). 시험: `test_officer_supplement_request`.
- 두배적금 판독값 수정 `POST /api/officer/applications/{id}/field-correction`(12-17, 도청 회의 요청)도 같은 규칙으로 Review를 씁니다.
  `expected_revision`이 필수이고(428·422·409 같음), 성공하면 revision이 1 늘어납니다. 고친 값은 `Review.field_corrections_json`에
  덧붙이기만 하고(역할·시각, 고치기 전 판독값을 함께 남김, `value: null`은 되돌림), 원래 판독값(`Document.ocr_json`)·서류 판정·점수는
  바꾸지도 다시 계산하지도 않습니다. 글자 한 줄 값만 고칠 수 있고(표·목록은 400), 주민등록번호 모양은 가려서 저장합니다.
  담당자 상세 응답의 `documents[].corrections`로 보입니다. 모든 담당자 역할이 쓸 수 있습니다. 시험: `test_officer_field_correction`.
- 화면은 이미 보여 준 revision만 보냅니다(클릭 순간 몰래 새로 받지 않음).
- 상세: [docs/review-revision.md](../apps/savings-officer/docs/review-revision.md),
  [review-integrity](../apps/savings-officer/.trellis/spec/backend/review-integrity.md).
  시험: `test_review_revision`, `test_review_bulk_revision_contract`, `test_review_write_guard`, `test_integrity_closure`.

## 4. DB 쓰기와 제출 뒤 불변

- SQLite, 쓰기는 `BEGIN IMMEDIATE` 트랜잭션. 커밋 대기 1초(넘으면 503).
- 제출한 신청의 서류·서식은 바꿀 수 없습니다(API 409 + DB 트리거). 시험: `test_submitted_document_immutability`.
- 예외(12-17, 묶음 A4): 두배적금 신청 기간이 켜져 열려 있고, 담당자 결정·보완 요청이 없는 제출 건은 서류 한 칸 업로드만 받습니다. 그 신청의 판정을 같은 쓰기 안에서 다시 계산해 Review CAS로 저장합니다(revision +1). 삭제·서식·동의는 그대로 409입니다. 시험: `test_intake_resubmission`([31 §3-1](31-applicant-bundle-a.md#3-1-신청-기간-안-다시-올리기-a4)).
- 기존 DB에 없는 열은 기동 시 `models._add_missing_columns`가 추가합니다. 별도 migration 도구는 없습니다.
  **운영 DB migration은 이 인수인계 범위가 아닙니다.**
- 상세: [docs/db-transaction-locking.md](../apps/savings-officer/docs/db-transaction-locking.md).

## 5. 업로드 쓰기 순서와 강제 종료

| 규칙 | 왜 | 시험 |
|---|---|---|
| 판독은 DB 쓰기 예약 밖에서 | 판독 동안 쓰기를 쥐면 다른 요청이 503 | `test_ocr_gate` |
| 같은 신청의 업로드는 **도착 순서대로** 저장(프로세스 사이도 `.line/` 파일 순번) | 늦게 도착한 옛 업로드가 새 업로드를 덮던 실서버 재현(11-28·11-29) | `test_application_write_order` |
| 교체는 새 행을 먼저 넣고 옛 행을 지움, 새 번호 | 번호 재사용·교체 중 종료 | `test_upload_replacement_ids` |
| 저널 기록 → 원본 fsync → DB 커밋(저널 항목 삭제를 같은 커밋 안에서) | 강제 종료 뒤 고아 파일·사라진 원본 | `test_upload_journal` |
| 삭제는 이름 바꾸기 → 커밋 → 실제 삭제 | 커밋 전 종료 시 원본 보존 | `test_upload_journal` |

상세: [ocr-execution '프로세스별 한도와 여러 프로세스'](../apps/savings-officer/.trellis/spec/backend/ocr-execution.md),
[upload-recovery](../apps/savings-officer/.trellis/spec/backend/upload-recovery.md).
복구 명령은 [07 §4](07-diagnostics-and-recovery.md#4-강제-종료-뒤-복구).

## 6. 외부로 나가는 데이터

기본 설정에서는 없습니다. 바깥으로 나갈 수 있는 기능은 모두 기본 꺼짐입니다: 전북AI OCR(`JBAI_API_KEY` + `JBAI_ALLOW_REAL_DOCS`,
문서 이미지 전송), 담당자 AI 종합의견·공고문 분석(LLM 설정). 켜기 전에 기관의 외부 전송 승인이 필요합니다.

인라인 원본 응답과 `no-store`, 저장 버튼이 없는 화면은 브라우저에서 검토하도록 하는 구현입니다.
원본 바이트는 렌더링을 위해 기기로 전송됩니다. 이를 사용자의 보관이나 화면 캡처를 기술적으로 완전히 막는 보장으로 설명하지 않습니다.
기관의 접근·보관·파기 정책은 [12](12-institution-decisions.md)에 남아 있습니다.

2026-12-15부터 예외가 하나 있습니다. 담당자 목록 화면에 '엑셀로 저장'(묶음 B3)이 생겼습니다.
- `/api/officer/application-sheet.xlsx`는 시군·도 역할에만 신청 표를 제공합니다. 화면의 POST는 현재 표시된 신청 건을 화면 순서대로, 기존 GET은 해당 관할 전체를 저장합니다.
- 표에는 신청번호·시군·읍면동·접수일시·AI 판정·점수·미비 서류 수·처리 상태·보완 상태만 들어갑니다. 도청이 열을 정하기 전 기본값입니다.
- 원본 서류, 파일 주소, 성명·계좌·연락처 같은 신청서 입력값은 넣지 않습니다.
- P4 검사는 이 기능의 두 파일만 허용 목록(`OFFICER_SHEET_ALLOWLIST`)에 올리고, 원본 서류의 inline 응답 검사는 그대로 둡니다.
- 저장한 파일은 시군 PC에 남으므로, 넣을 열과 저장할 수 있는 사람은 기관이 정합니다.
- 설계: `apps/savings-officer/.trellis/spec/backend/officer-sheet-export.md`

2026-12-17부터 두 번째 예외가 있습니다. 담당자 화면의 '적립금 납입 확인'(B4, [32](32-officer-arrears-list.md))은 담당자가 올린 참여자 명부와 은행 입금 내역 파일을 대조한 결과 표를 엑셀로 저장합니다.
- `POST /api/officer/arrears/check`(시군·도 역할)는 결과 JSON에 xlsx를 base64로 함께 싣습니다. 올린 파일과 결과는 DB·storage·임시 파일에 남기지 않고, 응답은 `no-store`입니다.
- 표에는 상태·성명·생년월일·시군·읍면동·명부 번호·대상 월·입금액·차이·맞춘 근거·확인할 점만 들어갑니다. 연락처·계좌번호와 원본 파일은 넣지 않습니다(응답에도 계좌번호는 뒤 4자리만).
- 미납 안내에 성명이 필요해 B3와 달리 성명·생년월일이 들어갑니다. 저장한 파일은 시군 PC에 남으므로 넣을 열과 보관·파기는 기관이 정합니다(D19).
- P4 검사는 저장 버튼 파일 하나만 새 목록(`OFFICER_ARREARS_ALLOWLIST`)에 올립니다.
- 설계: `apps/savings-officer/.trellis/spec/backend/officer-arrears.md`

2026-12-17부터 세 번째 예외가 있습니다. 두배적금·청년정책 담당자 원본 뷰어 도구줄에 '내려받기' 링크가 생겼습니다(사용자 결정, 기관 결정 [D20](12-institution-decisions.md) 전 기본값).
- 서버는 바뀌지 않았습니다. 링크는 뷰어가 보는 권한 검사된 inline 주소(`documents[].file_url`)를 브라우저가 저장하게 할 뿐이고, 원본 응답은 그대로 `inline`·`no-store`입니다. 담당자는 역할과 관계없이 열람할 수 있는 원본을 내려받을 수 있습니다.
- Chrome·Edge는 바로 저장하고, inline을 앞세우는 브라우저(Firefox 등)는 새 탭에서 열어 그 창에서 저장합니다.
- 누가 언제 내려받았는지는 기록하지 않습니다(D6·D11 감사 기록 미정). 담당자 PC에 남는 원본의 보관·파기, 내려받을 수 있는 역할은 기관이 정합니다(D20).
- P4 검사는 뷰어 파일 하나만 새 목록(`OFFICER_ORIGINAL_DOWNLOAD_ALLOWLIST`)에 올리고, 원본 응답의 inline 검사는 그대로 둡니다.
