# 설계 — A4 보완 서류 교체

경로: FE = `apps/savings-applicant/demo/frontend/`, BE = `apps/savings-officer/demo/backend/`. 계약 변화 요약은 부모 `design.md` 2절.

## 1. 대상 서류 다시 올리기 (BE `api/documents.py`)

- `_require_draft(application_id)` 옆에 `_require_writable_slot(application_id, slot_key) -> Application`을 둔다.
  - 작성 중이면 지금과 같다.
  - 제출·심사 중이면, 같은 조회 안에서 Review를 읽어 `rules.supplement.supplement_state(review) == open`이고 두배적금이며
    `slot_key`가 `stored_targets(review)`에 있고 담당자 결정이 승인·반려가 아닐 때만 통과. 아니면 지금 문구로 409.
- `upload_document`와 `_assess_and_save`에서 `_require_draft`를 부르는 세 곳(403, 428, 485·493)만 `_require_writable_slot`으로 바꾼다.
  판독 전·후 두 번 확인하는 구조(I1·E3)는 그대로라 판독 중에 기한이 지나거나 제출되면 저장하지 않는다.
- `_upload_merged`, `delete_document`, `set_doc_context`, 서식·동의·서명 경로는 `_require_draft` 그대로(409).
- 교체: 기존 `_save_row` → `_replace_existing(keep=새 행)` 그대로. 이전 행과 파일은 기존 교체 경로대로 지운다(D4).
  저널(I2), 도착 순서(I1), 판독 격리(E1~E3)는 같은 함수를 쓰므로 그대로.
- 판정에 쓰는 입력(`assess_upload`의 identity·declared·checklist·uploaded_loader)은 처음 업로드와 같다. `upload_assessment.py`는 고치지 않는다.

## 2. 보완 제출 (BE `api/supplements.py` — 팀장 코드, 동의 뒤)

- `POST /api/applications/{id}/supplement` 본문을 `requested_at`(Form 또는 JSON) 하나로 바꾼다. 파일을 받지 않는다.
- `@transactional_write` 안에서:
  1. `_open_request`로 요청·기한·`requested_at` 일치 확인(지금 그대로).
  2. 대상 칸마다 지금 서류가 있고 `uploaded_at > supplement_requested_at`인지 확인. 하나라도 없으면 400 "요청받은 서류를 모두 다시 올려 주세요."
  3. `review.py`에 새 함수 `recompute_review_values(app) -> dict`를 둔다: `_run_review(app)`가 만든 Review 객체에서
     `final_status, stage1_status, stage2_status, score_json, total_score, tiebreak_json, review_payload_json`만 꺼낸다(`supplement_deadline`은 넣지 않음).
  4. `update_review(session, id, review.revision, **값, supplement_submitted_at=now, supplement_targets_json=[대상별 document_id를 새 번호로])`.
- 응답 `{state: "submitted"}`(지금 그대로).
- `SupplementFile` 저장과 `_validate_original`은 이 경로에서 쓰지 않는다. 표와 담당자 열람 경로(`view_supplement`)는 남긴다.
- 확인할 것(구현 첫 단계):
  - 업로드 뒤 보완 제출 전 사이에 담당자 상세가 지워진 옛 문서 번호를 담은 `review_payload_json`으로 깨지지 않는지. 깨지면 업로드마다 재심사하는 쪽으로 바꾸고 계획을 고친다.
  - `_link_overlapping_households` 재실행 필요 여부(팀장 의견, B 메모 요청 2).

## 3. 신청자 안내 문구

- `rules/supplement.py` `applicant_supplement_view`의 open 문구: "기한 안에 아래 서류를 모두 다시 올린 뒤 보완 제출을 눌러 주세요. 기한 안에 보완하지 않으면 서류 미비로 선발에서 제외됩니다."
  (B 파일이므로 팀장 답에 따라 A가 고치거나 B에 맡긴다.) '최초 제출 서류는 그대로 보관됩니다'는 D4와 맞지 않아 뺀다.

## 4. 마이페이지 (FE `src/pages/applicant/MyPage.tsx`)

- `SupplementPanel`을 바꾼다.
  - 대상 칸마다: 라벨, 담당자 사유, 지금 올린 서류 상태(요청 뒤 올렸는지, `UPLOADED`/`REUPLOAD_REQUIRED` 배지와 공개 안내), 파일 고르기와 '올리기'.
  - 업로드는 기존 `uploadDocumentWithProgress`(XHR, 120초, 진행률)와 같은 오류·재확인 규칙(spec `upload-queue.md`, `applicant-ux-contract.md` Uploads)을 따른다. 한 번에 하나씩.
  - 칸에 발급일 입력이 필요하면(체크리스트 응답 기준) 날짜 칸을 함께 보인다.
  - '보완 제출'은 모든 대상 칸에 요청 뒤 서류가 있을 때만 켠다. 누르면 확인 대화상자("제출하면 고칠 수 없습니다") → `submitSupplement(id, requested_at)`.
- 새 `src/pages/applicant/supplement-model.ts`: `targetRows(supplement, checklist)`, `canSubmitSupplement(rows)` — 요청 시각 비교, 다시 올려야 하는 상태 처리. 시험 `tests/supplement-model.test.ts`.
- `api.ts` `submitSupplement` 시그니처를 `(id, requestedAt)`으로 바꾼다.
- 체크리스트·문서 조회는 기존 `GET /required-documents`를 쓴다(제출 뒤에도 소유자는 읽을 수 있다 — 구현 때 확인).

## 5. 시험

- 새 BE `tests/test_supplement_replacement.py`(CI 필수 목록 `.github/ci/backend.py`에 추가 — 팀장 파일이면 알림):
  대상 칸 업로드 200·판정 저장·이전 행 삭제, 대상 아닌 칸 409, 기한 뒤 409, 제출 뒤 409, 승인 뒤 409, 삭제·병합·서식 409,
  요청 전 서류만 있는 칸 → 제출 400, 제출 뒤 Review 판정 갱신·담당자 판단·메모·기한 보존·revision +1, 두 번 제출 409, 신청자 응답에 점수 없음.
- 기존 `test_officer_supplement_request.py::test_only_requested_originals_can_be_submitted_after_intake_closes`: 파일 제출·`SupplementFile`·문서 불변 기대를
  새 정책에 맞게 고친다(접수 마감 뒤에도 보완은 된다는 부분은 유지). 이유: D4 정책 변경.
- `test_submitted_document_immutability.py`는 보완 요청 없는 신청이라 그대로 통과해야 한다(바꾸지 않는다).
