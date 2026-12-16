# 실행 — A4 (PR-2, 12-17 오전~오후)

0. [ ] **팀장 동의 확인**(B_담당_메모 2절). 동의 전에는 1~2번(조사·시험 초안)만 한다
1. [ ] `task.py start .trellis/tasks/12-16-a4-supplement-gap`, PR-1 병합 뒤 main에서 `feat/applicant-supplement-resume`
2. [ ] 확인: 업로드 뒤·보완 제출 전 담당자 상세가 깨지지 않는지(design 2절), 제출 뒤 신청자가 `/required-documents`를 읽을 수 있는지
3. [ ] BE 시험 `test_supplement_replacement.py` 먼저(지금 동작에서 실패 확인) → 커밋
4. [ ] `documents.py` `_require_writable_slot` → 커밋
5. [ ] `review.py` `recompute_review_values`, `supplements.py` 제출 변경, 기존 시험 기대값 고침 → 커밋
6. [ ] 안내 문구(팀장 답에 따라) → 커밋
7. [ ] FE `supplement-model.ts`+시험, `MyPage.tsx`, `api.ts` → 커밋
8. [ ] spec: officer `officer-supplement.md` 3절(Contracts)·6절(Tests), `handoff/29` §6을 새 흐름으로(팀장 확인), 신청자 spec에 마이페이지 보완 흐름 → 커밋
9. [ ] 확인: Linux에서 `python .github/ci/backend.py`, `pytest test_supplement_replacement.py test_officer_supplement_request.py test_submitted_document_immutability.py`, P4 시나리오, FE lint·build·`node --test`, 브라우저 리허설 흐름(부모 implement 4절 3번)
10. 되돌리기: 3번 커밋 직전(이미 교체된 서류는 돌아오지 않음)
