# 설계 — 묶음 A (부모: 경계·계약·위험)

항목별 상세 설계는 각 자식 태스크의 `design.md`에 있다. 여기에는 여러 자식에 걸친 것만 적는다.
경로: FE = `apps/savings-applicant/demo/frontend/`, BE = `apps/savings-officer/demo/backend/`.

## 1. 바꾸는 파일과 주인

| 자식 | FE (A 주인) | BE (A 주인) | B·팀장 파일 (요청·알림 필요) |
|---|---|---|---|
| A1 | `src/forms/PdfFormsWorkspace.tsx`, 새 `src/forms/form-progress.ts`(+시험), 화면별 CSS | — | — |
| A2·A3 | `src/pages/applicant/ApplyFlow.tsx`, `IdentityCheck.tsx`, `ResumeApplication.tsx`, `src/api.ts`, 새 `src/lib/save-status.ts`(+시험) | `api/applications.py`(`verify_identity`), 새 `identity_match.py`(+시험) | `api/resume.py`·`owner_cookie.py`(PR #77, 주인 표에 없음 → **읽기만**, 필요하면 팀장에게 알림) |
| A4 | `src/pages/applicant/MyPage.tsx`, `my-page.css`, `src/api.ts`(타입), 새 `src/pages/applicant/resubmit-model.ts`(+시험) | 새 `rules/resubmission.py`, `api/documents.py`(`_require_writable`), `api/review.py`(`rejudge_submitted`, `/status` `resubmission`), 새 `tests/test_intake_resubmission.py` | `.github/ci/backend.py`(새 시험 등록 — 알림). 보완 파일(`api/supplements.py`, `rules/supplement.py`)·기존 시험은 **고치지 않음** |
| A5 | 새 `src/forms/SelfCheckWizard.tsx`·`self-check-wizard.css`·`self-check-flow.ts`(+시험), `PdfFormsWorkspace.tsx`(전환 버튼), 화면별 CSS | — | — |

- `models.py`는 고치지 않는다. A3는 `identity_json` 안에 키를 더하고, A4는 기존 `Document`·`Review` 칸만 쓴다.
- `main.py`(라우터 등록)는 고치지 않는다. 새 경로는 기존 신청자 라우터(`api/applications.py`, `api/documents.py`, `api/supplements.py`) 안에 둔다.
- 공용 디자인 파일 4개와 서식 좌표 JSON은 고치지 않는다.

## 2. A4 — 신청 기간 안 다시 올리기와 보완의 관계 (12-17 수정)

- 보완(계약 2-1~2-5)은 PR #77의 B 구현 그대로다: 담당자 요청 → 마이페이지 '보완 제출'(`SupplementFile`에 따로 저장, 판정 없음) → 담당자 '보완 원본 보기'. A는 손대지 않는다.
  12-16 계획의 "보완 파일로 교체·재판정"(계약 2-3 초안으로 돌아가기)은 철회했다.
- A4는 계약 4절의 미정 항목 "접수 기간 안에 신청자 스스로 고치기"를 연다. 두 흐름은 겹치지 않는다:
  다시 올리기는 **보완 요청이 없을 때만**(`supplement_state == none`) 열리고, 보완이 열리면 다시 올리기는 409다.

| 조건 | 다시 올리기 | 보완 제출(B) |
|---|---|---|
| 작성 중 | 일반 업로드 | — |
| 제출 + 기간 켬·진행 중 + 판단 전 + 보완 없음 | **열림**(새 서류가 최종, 이전 삭제, 신청 단위 재판정) | — |
| 기간 꺼짐·접수 전·마감 | 409 | — |
| 보완 요청 open | 409 | 열림(B) |
| 보류(`reviewing`)·승인·반려 | 409 | B 규칙 |

### 2-1. 재판정 규칙

- `review.py`의 `_run_review(app)`로 값만 계산하고(새 Review 행 없음), `update_review`로 기존 행의
  `final_status, stage1_status, stage2_status, score_json, total_score, tiebreak_json, review_payload_json`만 바꾼다(revision +1).
- 쓰지 않는 칸: 담당자 판단·메모, `supplement_*`, `Application.status`·`submitted_at`, 서식 보관본.
- 가구 중복 연결(`_link_overlapping_households`)은 제출 때만 돈다. 다시 올리기로 건강보험 서류가 바뀔 때 다시 돌릴지는 팀장 의견을 받는다(B 메모).

### 2-2. 지키는 것

- 기간 꺼짐 상태의 제출 뒤 서류 불변(I5)은 그대로다. `test_submitted_document_immutability.py`는 기간을 켜지 않으므로 기대값을 바꾸지 않는다.
- 업로드 순서(I1), 저널(I2), 새 문서 번호, 판독 격리(E1~E3)는 기존 업로드 경로를 그대로 써서 지킨다. 판독 전·후 두 번 확인해 그 사이 마감·판단되면 저장하지 않는다.
- 삭제·병합 업로드·근로유형·서식·동의는 제출 뒤 계속 409다.
- 신청자 응답에는 지금처럼 `UPLOADED`/`REUPLOAD_REQUIRED`와 공개 사유만 낸다.

## 3. 이어 쓰기와 같은 사람 찾기의 보안 (A3, D3)

| 위험 | 영향 | 막는 방법·남는 위험 |
|---|---|---|
| 데모 본인인증은 입력값을 그대로 인증 결과로 쓴다 | 남의 성명·생년월일·휴대폰 번호를 아는 사람이 다른 기기에서 그 사람의 작성 중 신청(주소·계좌번호)을 열 수 있다 | 체험 링크는 가상 값만 쓴다고 화면·문서에 둔다. 실서비스는 PASS·간편인증의 CI로 찾는다(`verify_identity` 한 곳만 바꾸면 되게). **남는 위험으로 PR 본문과 handoff에 적는다** |
| 이어 쓰기 때 소유자 토큰 | 원래 토큰은 해시만 저장돼 다시 줄 수 없다 | 새 토큰을 만들어 해시를 바꾼다 → **마지막으로 본인인증한 기기만** 쓸 수 있다. 앞 기기는 403 → "다른 기기에서 이어 쓰는 중입니다. 다시 본인 확인해 주세요" 안내 |
| 같은 사람 신청이 있다는 사실 자체 | 남에게 신청 여부가 드러남 | 안내는 본인인증을 통과한 사람에게만 나온다. 데모 인증이 약하다는 점은 위와 같은 남는 위험 |
| 전체 휴대폰 번호 저장 | 저장소 유출 시 번호 노출 | `identity_json`에는 지금처럼 가린 번호와, 성명·생년월일·번호를 묶은 SHA-256 해시(`match_key`)만 더한다. 신청자·담당자 응답에는 내지 않는다(`applicant_identity`에서 뺀다) |
| 브루트포스(번호 뒤 8자리 추측) | 이어 쓰기 탈취 | 데모 범위에서는 막지 않음(남는 위험). 실서비스는 CI라 해당 없음 |

## 4. B(팀장)와의 접점

- 상세는 `B_담당_메모.md`. 요약: models.py 변경 없음, 보완 코드는 그대로, 제출 뒤 서류 잠금(`documents.py`)에 신청 기간 예외를 두고 재판정(`review.py`)하는 것에 동의, 가구 중복 연결 재실행 의견, 담당자 화면에 "제출 뒤 다시 올림" 표시 여부, 리허설 순서.

## 5. 되돌리기

- 자식마다 커밋을 나누어 `git revert`로 되돌릴 수 있게 한다. DB 칸을 더하지 않으므로 코드만 되돌리면 된다.
- A4: 되돌리면 제출 뒤 서류가 다시 늘 잠긴다. 이미 다시 올려 교체·삭제된 서류는 돌아오지 않는다(D4-2).
- A3: 되돌려도 `identity_json.match_key`는 남지만 읽는 코드가 없어 영향이 없다.
