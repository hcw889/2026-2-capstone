# 실행 — A4 (PR-2)

**12-17 사용자 요청으로 팀장 동의 전에 먼저 구현했다(브랜치 `feat/applicant-resubmit`, PR은 동의 뒤).**

1. [x] 확인(코드 읽기만): 제출 뒤 `GET /required-documents` 소유자 읽기, `_save_row`의 `_require_draft`가 업로드 트랜잭션 안인지, `_run_review`가 저장 없이 값만 계산되는지
2. [x] BE `rules/resubmission.py` + 단위 시험 → 커밋
3. [x] BE `documents.py` `_require_writable`, `review.py` `rejudge_submitted`, `/status` `resubmission` + `tests/test_intake_resubmission.py` → 커밋
4. [x] FE `resubmit-model.ts` + 시험 → 커밋
5. [x] FE 마이페이지 다시 올리기(안내, 칸별 펼침, 바꾸기 전 경고·확인, 진행률·결과) + `my-page.css` → 커밋
6. [x] spec: 신청자 `applicant-ux-contract.md`, 백엔드 `applicant-submission.md`(I5 예외·재판정) → 커밋
7. [x] 확인: BE 새 시험·관련 시험 Windows 통과(전체 실행 실패는 main과 같은 Windows 환경 실패뿐 — 하나는 D: 드라이브 relpath 때문, main 비교본이 C:에 있어서 생긴 차이), 브라우저(가상 신청 DS-2026-000001: 마이페이지 다시 올리기 → DB에서 새 서류·revision 확인), 375px. Linux CI는 PR #80·main(1fe57ea)에서 8개 모두 통과. 담당자 화면 눈으로 확인은 하지 않음(비밀번호 입력 안 함)
8. 되돌리기: 2번 커밋 직전. 데이터 변경 없음(새 칸 없음)
