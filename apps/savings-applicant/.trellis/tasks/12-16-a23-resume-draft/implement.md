# 실행 — A2(PR-1)·A3(PR-2)

## A2 (12-16 밤, PR-1)
1. [ ] `task.py start .trellis/tasks/12-16-a23-resume-draft`
2. [ ] 재현: 임실군 증상. (a) fcb956d 신청자 화면: 작성 중 새 탭에서 같은 주소 열기 (b) main: 같은 절차 (c) 휴대폰 폭에서 다른 탭 다녀와 새로고침. 결과 `research/repro.md`
3. [ ] `save-status.ts` + 시험 → 커밋
4. [ ] `ApplyFlow.tsx` `saveConsents`·저장 상태 줄 → 커밋
5. [ ] spec `applicant-ux-contract.md` Saving에 "동의는 바뀌는 즉시 줄 세워 저장" 한 줄 → 커밋
6. [ ] 확인: lint·build·`node --test`, 브라우저(동의 즉시 저장, 새로고침 복원, 백엔드 끈 상태의 실패 표시)

## A3 (12-17 오후, PR-2 — A4 다음)
7. [ ] BE `identity_match.py` + `tests/test_identity_resume.py` 먼저 → 커밋
8. [ ] `verify_identity` 변경, `applicant_identity`에서 `match_key` 빼기 → 커밋
9. [ ] FE `api.ts` 응답 타입, `IdentityCheck`·`ApplyFlow` 이어 쓰기·403 안내 → 커밋
10. [ ] handoff(05 또는 새 31번)와 spec에 같은 사람 기준·데모 위험·CI 전환 → 커밋
11. [ ] 확인: BE 시험(WSL 또는 CI), `test_access_control`, 브라우저 두 개로 이어 쓰기·403
12. 되돌리기: 7번 커밋 직전. `identity_json.match_key`는 남아도 무해
