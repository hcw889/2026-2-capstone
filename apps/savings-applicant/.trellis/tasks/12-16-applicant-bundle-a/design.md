# 설계 — 묶음 A (부모: 경계·계약·위험)

항목별 상세 설계는 각 자식 태스크의 `design.md`에 있다. 여기에는 여러 자식에 걸친 것만 적는다.
경로: FE = `apps/savings-applicant/demo/frontend/`, BE = `apps/savings-officer/demo/backend/`.

## 1. 바꾸는 파일과 주인

| 자식 | FE (A 주인) | BE (A 주인) | B·팀장 파일 (요청·알림 필요) |
|---|---|---|---|
| A1 | `src/forms/PdfFormsWorkspace.tsx`, 새 `src/forms/form-progress.ts`(+시험), 화면별 CSS | — | — |
| A2·A3 | `src/pages/applicant/ApplyFlow.tsx`, `IdentityCheck.tsx`, `ResumeApplication.tsx`, `src/api.ts`, 새 `src/lib/save-status.ts`(+시험) | `api/applications.py`(`verify_identity`), 새 `identity_match.py`(+시험) | `api/resume.py`·`owner_cookie.py`(PR #77, 주인 표에 없음 → **읽기만**, 필요하면 팀장에게 알림) |
| A4 | `src/pages/applicant/MyPage.tsx`, `src/api.ts`, 새 `src/pages/applicant/supplement-model.ts`(+시험) | `api/documents.py`(`_require_draft` 예외), `api/review.py`(재심사 함수) | **`api/supplements.py`**(PR #77, 팀장 코드), `tests/test_officer_supplement_request.py`(기대값 변경) |
| A5 | 새 `src/forms/SelfCheckWizard.tsx`·`self-check-wizard.css`·`self-check-flow.ts`(+시험), `PdfFormsWorkspace.tsx`(전환 버튼), 화면별 CSS | — | — |

- `models.py`는 고치지 않는다. A3는 `identity_json` 안에 키를 더하고, A4는 기존 `Document`·`Review` 칸만 쓴다.
- `main.py`(라우터 등록)는 고치지 않는다. 새 경로는 기존 신청자 라우터(`api/applications.py`, `api/documents.py`, `api/supplements.py`) 안에 둔다.
- 공용 디자인 파일 4개와 서식 좌표 JSON은 고치지 않는다.

## 2. 보완 계약에서 바뀌는 것 (A4, D4)

`보완_계약.md`(12-15 초안)와 PR #77 구현, 이번 결정의 관계.

| 계약 항목 | 계약 초안 | PR #77 구현 | 이번 계획(D4) |
|---|---|---|---|
| 2-1 자동 기한 끄기 | 제출 때 trigger=submission일 때만 | 됨(`review.py:649`, 시험 고침) | 그대로 |
| 2-2 `/status` 보완 블록 | `{days, deadline, days_left, hours_left, expired, targets, notice}` + `submitted_at` | 됨(`applicant_supplement_view`, `state`·`requested_at`·`days_note` 추가) | 안내 문구만 고침(2-5) |
| 2-3 대상 서류 다시 올리기 | `documents.py` `_require_draft` 예외, 업로드 판정·I1·I2·새 번호 | **따로 저장**(`SupplementFile`, 판정 없음), 문서 업로드는 409 유지 | **계약 초안으로 돌아감**: open + 대상 칸이면 `POST /documents`를 받는다. 처음 업로드와 같은 판정, 같은 칸의 이전 서류는 새 행 커밋 뒤 삭제(`_replace_existing`) |
| 2-4 보완 제출 | `update_review(..., supplement_submitted_at=지금)`, 재심사는 A가 정함 | 파일과 제출 시각을 한 트랜잭션, 재심사 없음 | 파일 없이 제출(`requested_at`만). 같은 트랜잭션에서 모든 대상 칸에 **이 요청 뒤에 올린** 서류가 있는지 확인 → 같은 Review 행 재심사 + `supplement_submitted_at` → revision +1 |
| 2-5 안내 문구 | "기한 안에 보완하지 않으면 서류 미비로 선발에서 제외됩니다" + '(데모 추정치)' | 신청자 문구에 제외 경고 없음, '(데모 추정치)'는 표시 | 신청자 open 문구에 제외 경고를 더한다 |

### 2-1. 재심사 규칙

- `review.py`의 `_run_review(app)`로 새 값만 계산하고(새 Review 행을 만들지 않는다), `update_review`로 기존 행에
  `final_status, stage1_status, stage2_status, score_json, total_score, tiebreak_json, review_payload_json`과
  `supplement_submitted_at`, 갱신한 `supplement_targets_json`(대상별 새 `document_id`)을 한 번에 쓴다.
- 쓰지 않는 칸: `officer_decision`, 담당자 메모, `supplement_deadline`, `supplement_requested_*`, `supplement_history_json`, `Application.status`.
- 가구 중복 연결(`_link_overlapping_households`)은 제출 때만 돈다. 보완으로 건강보험 서류가 바뀌면 다시 돌려야 하는지 구현 때 확인하고, 바꾸지 않으면 위험으로 적는다.

### 2-2. 지키는 것

- 보완 중이 아닌 경로(대상이 아닌 칸, 기한 지남, 보완 제출 뒤, 승인·반려 뒤, 서식·동의·삭제·병합 업로드)는 지금처럼 409. 시험으로 확인한다.
- 업로드 순서(I1), 저널(I2), 새 문서 번호 규칙, 판독 격리(E1~E3)는 기존 업로드 경로를 그대로 써서 지킨다.
- 이전 서류 삭제는 되돌릴 수 없다(D4 결정). 삭제는 기존 교체 경로와 같은 방식(새 행 먼저, 커밋 뒤 파일 정리)이다.
- 신청자 응답에는 판정 결과를 지금처럼 `UPLOADED`/`REUPLOAD_REQUIRED`와 공개 사유만 낸다.

### 2-3. 남는 것과 호환

- `SupplementFile` 표와 담당자 `.../supplement-files/{id}` 열람은 남긴다(이미 PR #77로 받은 보완 기록을 열 수 있게). 새 보완 제출은 이 표에 쓰지 않는다.
- `officer_supplement_view`는 `file_id`가 없으면 링크를 만들지 않으므로 담당자 화면은 고치지 않아도 깨지지 않는다. 담당자는 서류 목록에서 새 서류를 본다.
  "보완으로 바뀐 서류" 표시가 필요하면 팀장에게 요청한다(B 메모).

## 3. 이어 쓰기와 같은 사람 찾기의 보안 (A3, D3)

| 위험 | 영향 | 막는 방법·남는 위험 |
|---|---|---|
| 데모 본인인증은 입력값을 그대로 인증 결과로 쓴다 | 남의 성명·생년월일·휴대폰 번호를 아는 사람이 다른 기기에서 그 사람의 작성 중 신청(주소·계좌번호)을 열 수 있다 | 체험 링크는 가상 값만 쓴다고 화면·문서에 둔다. 실서비스는 PASS·간편인증의 CI로 찾는다(`verify_identity` 한 곳만 바꾸면 되게). **남는 위험으로 PR 본문과 handoff에 적는다** |
| 이어 쓰기 때 소유자 토큰 | 원래 토큰은 해시만 저장돼 다시 줄 수 없다 | 새 토큰을 만들어 해시를 바꾼다 → **마지막으로 본인인증한 기기만** 쓸 수 있다. 앞 기기는 403 → "다른 기기에서 이어 쓰는 중입니다. 다시 본인 확인해 주세요" 안내 |
| 같은 사람 신청이 있다는 사실 자체 | 남에게 신청 여부가 드러남 | 안내는 본인인증을 통과한 사람에게만 나온다. 데모 인증이 약하다는 점은 위와 같은 남는 위험 |
| 전체 휴대폰 번호 저장 | 저장소 유출 시 번호 노출 | `identity_json`에는 지금처럼 가린 번호와, 성명·생년월일·번호를 묶은 SHA-256 해시(`match_key`)만 더한다. 신청자·담당자 응답에는 내지 않는다(`applicant_identity`에서 뺀다) |
| 브루트포스(번호 뒤 8자리 추측) | 이어 쓰기 탈취 | 데모 범위에서는 막지 않음(남는 위험). 실서비스는 CI라 해당 없음 |

## 4. B(팀장)와의 접점

- 상세는 `B_담당_메모.md`. 요약: models.py 변경 없음, `api/supplements.py` 수정과 시험 기대값 변경 동의, 담당자 화면에 "보완으로 바뀐 서류" 표시 여부, 12-17 리허설 순서.

## 5. 되돌리기

- 자식마다 커밋을 나누어 `git revert`로 되돌릴 수 있게 한다. DB 칸을 더하지 않으므로 코드만 되돌리면 된다.
- A4: 되돌리면 PR #77 방식(따로 저장)으로 돌아간다. 이미 교체·삭제된 서류는 돌아오지 않는다(D4).
- A3: 되돌려도 `identity_json.match_key`는 남지만 읽는 코드가 없어 영향이 없다.
