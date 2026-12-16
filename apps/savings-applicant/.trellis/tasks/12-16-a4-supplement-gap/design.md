# 설계 — A4 신청 기간 안에 제출한 서류 다시 올리기

경로: FE = `apps/savings-applicant/demo/frontend/`, BE = `apps/savings-officer/demo/backend/`.
보완(B, PR #77)은 바꾸지 않는다.

## 1. 다시 올릴 수 있는가 — 한 곳에서 판단 (BE 새 `rules/resubmission.py`)

```python
def resubmission_window(app: Application, review: Review | None, intake: dict, now: datetime) -> dict:
    """{open: bool, ends_at: str | None, reason: str | None}. reason은 신청자에게 보일 수 있는 문장만."""
```

- `open`은 모두 참일 때: 두배적금 · `app.status == submitted` · `intake["enabled"]` · `intake["phase"] == "open"` · `supplement_state(review, now) == none` · 담당자 판단 없음.
- `intake`는 `api/intake.py` `current_intake()`를 그대로 쓴다(새로 계산하지 않음). `supplement_state`는 `rules/supplement.py`에서 import.
- 순수 함수라 시험이 쉽다. 신청자 `/status`(마이페이지)와 업로드 경로가 같은 함수를 쓴다.

## 2. 업로드 경로 (BE `api/documents.py`)

- `_require_draft(application_id)` 옆에 `_require_writable(application_id) -> Application`:
  작성 중이면 지금과 같다. 제출했으면 같은 조회 안에서 Review를 읽고 `resubmission_window(...).open`일 때만 통과, 아니면 지금 문구로 409.
- 바꾸는 곳은 **단일 칸 업로드 경로만**: `upload_document`의 확인(403행), `_assess_and_save`의 판독 전·후 확인(428·485·493행),
  `_replace_existing`(358행)과 `_refresh_nhis_identity`(336행) — 둘은 같은 업로드 트랜잭션 안에서 불린다.
- 그대로 `_require_draft`(409): `delete_document`, `_upload_merged`, `set_doc_context`, `_save_row`(310행 — 확인 필요: 업로드에서 불리면 `_require_writable`로), 서식·동의·서명(`api/applications.py`, `api/forms.py`).
- 교체: 기존 `_save_row` → `_replace_existing(keep=새 행)`. 이전 행·파일 정리, 새 문서 번호(I1), 저널(I2), 판독 격리(E1~E3)는 같은 함수라 그대로.
- 저널 복구: `upload_journal`은 작성 중이 아닌 신청의 남은 파일을 지우지 않고 `kept_for_audit`로 둔다. 제출 뒤 다시 올리기 중 서버가 죽으면 고아 파일이 감사용으로 남는다 — 안전한 쪽이라 바꾸지 않고 위험으로 적는다.

## 3. 신청 단위 재판정 (BE `api/review.py`)

- 새 함수 `rejudge_submitted(application_id) -> None`(업로드 저장과 같은 `serialized_application_write` 안, 새 행 저장 직후):
  1. `_run_review(app)`로 새 Review 객체를 계산만 한다(저장하지 않음).
  2. 지금 행을 읽어 `update_review(session, id, row.revision, final_status, stage1_status, stage2_status, score_json, total_score, tiebreak_json, review_payload_json)`.
  3. 쓰지 않는 칸: `officer_decision`·메모·판단 시각, `supplement_*`, `Application.status`·`submitted_at`, 서식 보관본(`written_forms_archive_*`).
- revision +1이므로 담당자가 열어 둔 상세에서 저장하면 409(기존 CAS 규칙)로 새로 읽게 된다.
- 가구 중복 확인(`_link_overlapping_households`)도 재판정 때 새 서류로 다시 돌린다(구현 중 확인). 이 신청의 payload만 바꾸고 다른 신청·심사는 건드리지 않는다(spec review-integrity). 돌리지 않으면 제출 때 붙은 같은 가구 경고가 새 payload에서 사라진다.
- `upload_assessment.py`·`engine*`·`ocr`는 고치지 않는다. 판정 입력은 처음 업로드와 같다.

## 4. 신청자 응답 (BE `/status`)

- `resubmission: {open: bool, ends_at: "YYYY-MM-DDTHH:MM" | null}`을 더한다(하위 호환). 점수·판정 이유는 넣지 않는다.
- 서류 목록은 지금 `document_dict` 그대로(`slot_key`, 상태, 공개 사유).
- 다시 올리기 화면은 기존 `GET /required-documents`(제출 뒤 소유자 읽기 가능 — 구현 첫 단계에서 확인)로 칸 이름·발급일 필요 여부를 읽는다.

## 5. 마이페이지 (FE `src/pages/applicant/MyPage.tsx`)

- `resubmission.open`이면 '제출한 서류' 위에 안내: "신청 기간(○월 ○일 ○시) 안에는 서류를 다시 올릴 수 있습니다. 다시 올린 서류가 최종 제출 서류가 되고, 이전 서류는 지워집니다."
- 서류 줄마다 '다시 올리기' → 그 자리에서 펼침: (필요하면) 발급일, 파일 고르기, 진행률, 결과 배지. 한 번에 한 칸.
  - 업로드는 `uploadDocumentWithProgress`. 오류·시간 초과·응답 놓침 재확인은 `DocumentUpload`와 같은 규칙(spec `upload-queue.md`, `applicant-ux-contract.md` Uploads).
  - 이전 서류가 지워진다는 확인 대화상자를 업로드 전에 한 번 보인다.
  - 끝나면 `/status`를 다시 읽어 목록·배지를 갱신한다.
- 새 `src/pages/applicant/resubmit-model.ts`: `canResubmit(status)`, `deadlineText(ends_at)`, `resubmitRows(documents, checklist)`. 시험 `tests/resubmit-model.test.ts`.
- `api.ts`: `ApplicationStatus.resubmission` 타입. 새 호출은 없다.
- 스타일은 `my-page.css`. 공용 4파일은 읽기만.

## 6. 시험

- 새 BE `tests/test_intake_resubmission.py`(CI 필수 목록 `apps/savings-officer/.github/ci/backend.py`에 `test_intake` 옆으로 추가 — 팀장 파일이라 알림):
  - 허용: 기간 켬+open+submitted+보완 없음 → 200, 판정 저장, 이전 행·파일 삭제, 새 번호, Review 재계산(판정 칸 변경, 담당자 판단·메모·보완 칸 보존, revision +1)
  - 막힘 409: 기간 끔, upcoming, closed, reviewing, decided, 보완 open/expired/submitted, 삭제, 병합, doc-context, 서식 PATCH, 동의 POST
  - 경쟁: 판독 중 마감·담당자 판단 → 저장 안 함, 파일 정리
  - 신청자 `/status`에 점수 없음, `resubmission` 모양
- 기존 시험은 **기대값을 바꾸지 않는다**. 특히 `test_submitted_document_immutability.py`(기간 꺼짐 → 409), `test_officer_supplement_request.py`.
- FE `tests/resubmit-model.test.ts`.
