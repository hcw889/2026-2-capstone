# 실행 — A2(PR-1)·A3(PR-2)

## A2 (12-16 밤, PR-1)
1. [x] `task.py start .trellis/tasks/12-16-a23-resume-draft`
2. [x] 재현: `research/repro.md`. fcb956d는 코드로(새 탭 → 빈 신청 새로 만듦), main은 브라우저로(새 탭 → 본인인증부터, 작성 중 신청은 못 엶).
   동의만 고르고 새로고침하면 동의가 비던 것은 두 판 모두 코드로 확인
3. [x] `lib/save-status.ts` + 시험 4, `forms/consent-payload.ts` + 시험 4(flush와 즉시 저장이 같은 본문)
4. [x] `ApplyFlow.tsx` `enqueue`·`saveConsents`(세대 번호로 늦게 끝난 저장이 새 변경을 지우지 않게), 저장 시각.
   `SaveStatus`는 문구를 `save-status.ts`에서 받음. `PdfFormsWorkspace`는 `consentDirty`를 받아 이탈 경고에 씀
5. [x] spec `applicant-ux-contract.md`(Saving에 즉시 저장 규칙), `pdf-form-workspace.md`(onFlush 문장)
6. [x] 확인(2026-12-16, Windows 11, Node 22)
   - lint: 기존 경고 1(`FinalCheck.tsx:96`)만. `tsc -b`·build 통과. `node --test` 136 통과(128 + 새 8). 공용 파일 같음
   - 브라우저(가상 신청 DS-2026-000001): 서식3 '동의함' → 저장 중 → "저장됨 23:57", 서버 동의에 privacy=true →
     새로고침 뒤 체크 유지. 두 번 빠르게 바꾸면 마지막 값이 저장됨. 동의 POST를 500으로 바꿔치기하면 실패 문구·오류 알림,
     체크는 화면에 남음 → '저장'을 누르면 "저장됨"으로 돌아옴
   - 하지 못한 것: 백엔드를 실제로 끈 시험(다른 세션의 서버라 끄지 않음 — fetch 바꿔치기로 대신),
     서식5 '서명 이미지 올리기' 대기 동작(화면에 서명이 있어 지우지 않음 — 단위 시험으로 확인), 실제 휴대폰

## A3 (12-17 오후, PR-2 — A4 다음)
7. [ ] BE `identity_match.py` + `tests/test_identity_resume.py` 먼저 → 커밋
8. [ ] `verify_identity` 변경, `applicant_identity`에서 `match_key` 빼기 → 커밋
9. [ ] FE `api.ts` 응답 타입, `IdentityCheck`·`ApplyFlow` 이어 쓰기·403 안내 → 커밋
10. [ ] handoff(05 또는 새 31번)와 spec에 같은 사람 기준·데모 위험·CI 전환 → 커밋
11. [ ] 확인: BE 시험(WSL 또는 CI), `test_access_control`, 브라우저 두 개로 이어 쓰기·403
12. 되돌리기: 7번 커밋 직전. `identity_json.match_key`는 남아도 무해
