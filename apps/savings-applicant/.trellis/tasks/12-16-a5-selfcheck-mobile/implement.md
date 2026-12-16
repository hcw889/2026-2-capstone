# 실행 — A5 (12-17 오전, PR-1)

1. [x] `task.py start .trellis/tasks/12-16-a5-selfcheck-mobile`
2. [x] `self-check-flow.ts` + 시험 4 → 커밋
3. [x] `SelfCheckWizard.tsx`·`self-check-wizard.css`, `PdfFormsWorkspace.tsx` 전환(도구줄 '문답형으로 보기 / 서식으로 보기') → 커밋
4. [x] 확인(2026-12-17, 이 세션의 8001·5175, 가상 신청 DS-2026-000001, 390px)
   - 문답형 1/8에서 시작, 가로 넘침 없음. 키보드: '예'에 Space → 저장·aria-pressed, '아니오'에 Enter, Tab Tab Enter로 '다음 문항' → 다음 문항 제목에 초점
   - 다시 열면 첫 미답 문항(2번)부터. 3~6번 답 → '서식으로 보기'에 같은 칸 체크, 서식에서 7번 '예' → 문답형에 반영(7/8)
   - 8번까지 답하면 요약 + A1 완료 안내. 새로고침 뒤 요약부터. 작성 서식 미리보기 PNG에 답이 그려짐
5. [x] 모바일 점검 → `research/mobile-audit.md`(M1~M8) → '12-18 전' M1('내려받기' 두 줄)·M2(년월일의 '일' 줄바꿈) 수정, 전후 캡처 `research/captures/`
6. [x] spec `pdf-form-workspace.md`에 "Self-check opens as questions first" 절
7. [x] lint(기존 경고 1)·`tsc -b`·build·`node --test` 140 통과·공용 파일 동기화 같음
   - 하지 못한 것: 실제 휴대폰·화면 낭독기, 확인 및 제출 단계 모바일(서류 없음)
8. 되돌리기: `8d2bce8` 직전
