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
- 화면은 이미 보여 준 revision만 보냅니다(클릭 순간 몰래 새로 받지 않음).
- 상세: [docs/review-revision.md](../apps/savings-officer/docs/review-revision.md),
  [review-integrity](../apps/savings-officer/.trellis/spec/backend/review-integrity.md).
  시험: `test_review_revision`, `test_review_bulk_revision_contract`, `test_review_write_guard`, `test_integrity_closure`.

## 4. DB 쓰기와 제출 뒤 불변

- SQLite, 쓰기는 `BEGIN IMMEDIATE` 트랜잭션. 커밋 대기 1초(넘으면 503).
- 제출한 신청의 서류·서식은 바꿀 수 없습니다(API 409 + DB 트리거). 시험: `test_submitted_document_immutability`.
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
- `GET /api/officer/application-sheet.xlsx`는 시군·도 역할에만 목록 범위의 신청 표를 xlsx 파일로 줍니다.
- 표에는 신청번호·시군·읍면동·접수일시·AI 판정·점수·미비 서류 수·처리 상태·보완 상태만 들어갑니다. 도청이 열을 정하기 전 기본값입니다.
- 원본 서류, 파일 주소, 성명·계좌·연락처 같은 신청서 입력값은 넣지 않습니다.
- P4 검사는 이 기능의 두 파일만 허용 목록(`OFFICER_SHEET_ALLOWLIST`)에 올리고, 원본 서류의 inline 응답 검사는 그대로 둡니다.
- 저장한 파일은 시군 PC에 남으므로, 넣을 열과 저장할 수 있는 사람은 기관이 정합니다.
- 설계: `apps/savings-officer/.trellis/spec/backend/officer-sheet-export.md`
