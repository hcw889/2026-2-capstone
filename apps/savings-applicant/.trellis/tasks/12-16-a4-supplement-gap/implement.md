# 실행 — A4 (PR-2)

**팀장 동의(B_담당_메모 2절) 전에는 1번만 한다.**

1. [ ] 확인(코드 읽기만): 제출 뒤 `GET /required-documents` 소유자 읽기, `_save_row`의 `_require_draft`가 업로드 트랜잭션 안인지, `_run_review`가 저장 없이 값만 계산되는지
2. [ ] BE `rules/resubmission.py` + 단위 시험 → 커밋
3. [ ] BE `documents.py` `_require_writable`, `review.py` `rejudge_submitted`, `/status` `resubmission` + `tests/test_intake_resubmission.py` → 커밋
4. [ ] FE `resubmit-model.ts` + 시험 → 커밋
5. [ ] FE 마이페이지 다시 올리기(안내, 칸별 펼침, 확인 대화상자, 진행률·결과) + `my-page.css` → 커밋
6. [ ] spec: 신청자 `applicant-ux-contract.md`(마이페이지 다시 올리기), 백엔드 `access-control.md`·문서 불변 규칙(I5 예외) → 커밋
7. [ ] 확인: BE 시험(WSL 또는 CI), 브라우저 리허설(기간 켜기 → 제출 → 다시 올리기 → 담당자 상세), 360·390px
8. 되돌리기: 2번 커밋 직전. 데이터 변경 없음(새 칸 없음)
