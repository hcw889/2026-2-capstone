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
   - 추가 확인(12-17 0시, 사용자 요청): 이 세션의 백엔드(8001)·화면(5175)을 따로 띄워(프록시만 바꾼 임시 vite 설정, 저장소 밖)
     - 백엔드를 실제로 끄고 서식3 '동의함' → "저장하지 못했습니다…"·오류 알림, 체크는 남음 → 백엔드를 켜고 '저장' → "저장됨", 서버에 unique_id=true
     - 서식5 '동의함'(화면 서명 있음) → 바로 admin_info=electronic 저장. '서명 파일 올리기'로 바꾸기 → 오류 없이 "아직 저장하지 않은 변경이 있습니다."
       → 가상 서명 PNG 올리기 → 바로 "저장됨", admin_info=handwritten·서명 저장. 새로고침 뒤 동의·방식·서명 이미지 유지
     - 하지 못한 것: 실제 휴대폰

## A3 (12-17 오후, PR-2 — A4 다음)
7. [x] BE `identity_match.py` + `tests/test_identity_resume.py` 먼저 → 커밋
8. [x] `verify_identity` 변경, `applicant_identity`에서 `match_key` 빼기 → 커밋
9. [x] FE `api.ts` 응답 타입, `IdentityCheck`·`ApplyFlow` 이어 쓰기·403 안내 → 커밋
10. [x] spec(`applicant-submission.md`, `applicant-ux-contract.md`)·B 메모·PR 본문에 (05/31번 handoff 문서는 저장소에 없어 spec으로 대신) 같은 사람 기준·데모 위험·CI 전환 → 커밋
11. [x] 확인: BE 시험(WSL 또는 CI), `test_access_control`, 브라우저 두 개로 이어 쓰기·403
12. 되돌리기: 7번 커밋 직전. `identity_json.match_key`는 남아도 무해

### A3 확인 기록 (12-17)
- BE `tests/test_identity_resume.py` 6개 통과(Windows): 다른 기기 이어 쓰기·빈 신청 삭제·쿠키 교체·앞 기기 403, 제출 신청은 상태 반환, 다른 사람/생일/번호는 새 신청, 예전 행(키 없음) 가린 번호로 찾기, 쓰던 신청은 지우지 않음, `match_key` 응답 미노출(신청자·담당자).
- FE tsc·oxlint(기존 경고 1개)·node --test 146 통과.
- 브라우저(가짜 정보, 8001/5175): `[::1]` 창에서 제출된 1번과 같은 사람 → 마이페이지 + 안내. `localhost` 창에서 새 사람 작성 중(2번) → `[::1]` 창에서 같은 사람(이름에 띄어쓰기) → 서식 작성으로 이어짐(2번, 답 유지) → `localhost` 창에서 답 저장 시 "다른 기기" 경고 → "다시 본인 확인"으로 본인인증 화면. DB에는 1·2번만 남음.
- 백엔드 전체(Windows): 162 실패·6 오류, 실패 목록이 A4 브랜치와 똑같음(새로 깨진 것 없음).
- 수동 시나리오: p9·p19가 같은 본인정보로 여러 신청을 만들어 A3로 이어지며 멈춤 → 사용자 승인 뒤 p9 `identify`의 휴대폰 가운데 번호를 신청마다 달리 함(기대값 변경 없음). 고친 뒤 p9(OK 32·FAIL 1)·p19(OK 26) main과 같음. p15·p16·p18·p20 main과 같음. p17은 [5] 실제 추론까지 모두 OK, Windows 임시 폴더 잠금으로 정리 단계만 오류.
- Linux CI: PR #80과 병합 뒤 main(1fe57ea)에서 8개 모두 통과(full pytest 포함).
