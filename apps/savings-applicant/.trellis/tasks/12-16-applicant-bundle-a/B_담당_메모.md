# B 담당(팀장)에게 — 묶음 A 계획 메모 (2026-12-16, A4는 12-17 수정)

묶음 A 신청자 화면 계획을 최신 main(`e38e02d`, PR #77 포함)으로 다시 세웠습니다. 확인 부탁드릴 것만 적습니다.

## 1. models.py — 바꿀 것 없음

- A3(같은 사람 찾기): 새 칸 없이 `Application.identity_json` 안에 `match_key`(성명·생년월일·휴대폰 전체 번호의 SHA-256)를 더합니다. 응답에는 내지 않습니다.
- A4(신청 기간 안 다시 올리기): 기존 `Document`·`Review` 칸만 씁니다. 보완(`SupplementFile`)은 그대로입니다.

## 2. 동의가 필요한 것 — 신청 기간 안 서류 다시 올리기 (A4, 12-17 수정)

**보완 기능은 PR #77 그대로 둡니다.** 12-16에 드린 "보완 파일로 교체·재판정" 제안은 철회합니다. `api/supplements.py`, `rules/supplement.py`, `test_officer_supplement_request.py`는 고치지 않습니다.

대신 A4는 계약 4절의 미정 항목 "접수 기간 안에 신청자 스스로 고치기"를 엽니다(사용자 결정 12-17).

| 바꾸는 곳 | 지금 | 바꾼 뒤 |
|---|---|---|
| `api/documents.py` 단일 칸 업로드 | 제출한 신청은 409 | **관리자가 켠 신청 기간이 진행 중**이고, 상태가 `submitted`(담당자 판단 전)이며, 보완 요청이 없을 때(`supplement_state == none`)만 받음. 판정·I1·I2·새 번호는 기존 업로드 그대로. 이전 서류는 기존 교체 경로대로 삭제 |
| 신청 단위 판정 | 제출 때 한 번 | 다시 올릴 때마다 `_run_review`로 값만 계산 → `update_review`로 같은 Review 행의 판정·점수·`review_payload_json`만 갱신(revision +1). **담당자 판단·메모·보완 칸·신청 상태는 그대로** |
| 신청자 `/status` | — | `resubmission: {open, ends_at}` 추가(하위 호환, 점수 없음) |
| 새 판단 함수 `rules/resubmission.py` | — | 위 조건을 한 곳에서 계산. `current_intake()`·`supplement_state()`를 import해 씀 |

- 그대로 409: 기간을 켜지 않은 경우(그래서 `test_submitted_document_immutability.py` 기대값은 안 바뀝니다), 접수 전·마감 뒤, 보류·승인·반려, 보완 요청 있음, 서류 삭제, 병합 업로드, 근로유형(`doc-context`), 서식·동의.
- 새 시험 `tests/test_intake_resubmission.py`를 CI 필수 목록(`apps/savings-officer/.github/ci/backend.py`, `test_intake` 옆)에 더했습니다.
- **요청 1**: 담당자 상세에 "제출 뒤 다시 올림" 표시가 필요하면 B에서 넣어 주세요(`uploaded_at > submitted_at`로 알 수 있습니다). 없어도 시연은 됩니다.
- **알림(요청 2였던 것)**: 재판정 때 가구 중복 확인(`_link_overlapping_households`)도 새 서류로 다시 돌립니다. 이 신청의 payload만 바뀌고 다른 신청·심사는 그대로입니다(spec review-integrity). 돌리지 않으면 제출 때 붙은 같은 가구 경고가 사라져서 이렇게 했습니다. 시험: `test_rejudge_keeps_household_links_and_leaves_other_reviews_alone`.
- 담당자가 상세를 열어 둔 사이 신청자가 다시 올리면 revision이 올라가 담당자 저장이 409가 됩니다(기존 CAS 규칙). 새로 읽으면 새 서류·판정이 보입니다.

## 3. 알려 드릴 것 — 이어 쓰기 (A3)

- 본인인증 때 같은 사람의 신청이 있으면 새로 만들지 않고, 작성 중이면 다른 기기에서도 이어 쓰게 합니다(제출했으면 마이페이지).
- 원래 소유자 토큰은 해시만 있어 다시 줄 수 없으므로 **새 토큰으로 바꿉니다.** 마지막으로 본인인증한 기기만 쓸 수 있고 앞 기기는 403이 됩니다.
  `owner_cookie.py`·`api/resume.py`(PR #77)는 읽기만 하고 고치지 않을 계획입니다. 바꿔야 하면 먼저 말씀드리겠습니다.
- 데모 본인인증은 아무 값이나 넣을 수 있어 남이 이어 쓰기로 신청을 열 수 있습니다. PR 본문·handoff에 남는 위험으로 적습니다.
- (12-17 구현) `owner_cookie.py`·`api/resume.py`는 고치지 않았습니다. 바뀐 B 쪽 파일은 `api/applications.py`(`verify_identity`, `applicant_identity`)와 새 `identity_match.py`, 새 시험 `tests/test_identity_resume.py`입니다.
  같은 사람 찾기용 해시는 `identity_json.match_key`에만 두고 신청자·담당자 응답에서 뺍니다. 지금 신청 쪽이 이미 무언가 쓴 신청이면 잇지 않고 예전처럼 따로 둡니다.
- 알림: 시험·시나리오에서 **같은 본인정보로 새 신청 여러 개**를 만들면 이제 두 번째부터 첫 신청으로 이어집니다.
  pytest 전체는 영향 없음(Windows 실패 목록이 A4 때와 같음). 수동 시나리오 p9·p19가 이 때문에 멈춰서, `tests/run_p9_identity_scenarios.py`의 `identify`만 신청마다 휴대폰 가운데 번호를 달리 하도록 고쳤습니다(뒤 네 자리 5678 그대로, 기대값 변경 없음). p15~p20은 이 함수를 가져다 쓰므로 함께 해결됩니다. 고친 뒤 p9·p19 결과는 main과 같습니다.

## 4. 일정

- PR-1(신청자 화면: A1 서식 오류, A2 동의 즉시 저장, A5 문답형 자가진단): 12-17 오전.
- PR-2(A4 신청 기간 안 다시 올리기, A3 이어 쓰기): 위 2절 동의를 받은 뒤. A3가 늦으면 A4만 먼저 냅니다.
- 리허설 순서: 센터 관리자로 신청 기간 켜기 → 신청 제출 → 마이페이지에서 서류 다시 올리기 → 담당자 상세에서 새 서류·판정 확인. 보완은 B 흐름 그대로 한 번 돌립니다.
