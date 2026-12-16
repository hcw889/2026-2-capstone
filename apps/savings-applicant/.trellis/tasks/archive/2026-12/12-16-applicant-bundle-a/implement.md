# 실행 계획 — 묶음 A (부모)

- 기호: `<repo>` = `D:\2026\study\2학기\캡스톤\capstone\26-2-capstone`, `<fe>` = `<repo>/apps/savings-applicant/demo/frontend`,
  `<officer>` = `<repo>/apps/savings-officer`, `<python>` = `<officer>/.venv/Scripts/python`(Windows).
- 환경: Windows 11, Python 3.14, Node 22. CI는 Python 3.14, Node 26. 결과를 적을 때 환경을 함께 적는다.
- Trellis 명령은 `apps/savings-applicant`에서 `TRELLIS_DEVELOPER=rlawlqls`로 실행한다.

## 0. 먼저 할 것

- [x] 사용자 승인(이 계획) 뒤 자식 태스크를 차례로 `task.py start`(부모는 start하지 않는다)
- [ ] **팀장에게 `B_담당_메모.md` 전달(사용자)** — A4는 제출 뒤 서류 잠금(`api/documents.py`)과 재판정(`api/review.py`)을 바꾸므로 동의를 받은 뒤 구현한다. 보완 코드·기존 시험 기대값은 바꾸지 않는다 (12-17: 메모와 같은 내용을 PR #80 본문에 적고 병합함. 팀장 동의를 따로 받았는지는 이 기록에 없음)
- [x] 브랜치: `feat/applicant-bundle-a`(이미 만듦, main `e38e02d`에서)

## 1. PR 묶음과 날짜 (D0: PR은 적게, 커밋은 자주)

| PR | 브랜치 | 담는 자식 | 성격 | 목표 |
|---|---|---|---|---|
| PR-1 | `feat/applicant-bundle-a` | 태스크 문서, A1, A2(동의 즉시 저장·저장 표시), A5(문답형·작은 모바일 수정) | 신청자 화면 위주, 백엔드 변경 없음 | 12-17 오전 병합 |
| PR-2 | `feat/applicant-supplement-resume`(PR-1 병합 뒤 main에서) | A4(신청 기간 안 다시 올리기·재판정), A3(같은 사람 찾기·이어 쓰기) | 백엔드 포함, 팀장 동의 필요 | A4는 12-17 오후 리허설 전 병합. A3가 늦으면 A4만 먼저 내고 A3는 보고회 뒤 |

- 커밋은 확인 단위마다(예: "판정 로직 분리+시험" → "화면 연결" → "spec 고침"). 커밋 메시지는 한국어, 무엇을 왜 바꿨는지.
- 하루 한 번 `git fetch && git merge origin/main`. 충돌하면 최신 main을 기준으로 다시 확인한다.
- main에 직접 push하지 않는다. push·PR 생성은 사용자 확인 뒤.
- B가 주인인 파일을 고쳤으면(PR-2) 병합 전에 팀장에게 알린다.

## 2. 작업 순서

| 순서 | 날짜 | 일 | 확인 |
|---|---|---|---|
| 1 | 12-16 밤 | A1 재현(배포판 fcb956d 동작과 main 동작) → 로직 분리·시험 → 자동 넘김 제거·완료 안내·잠긴 칸 이유 → spec 고침 | `<fe>` 확인 명령, 브라우저 PC·390px |
| 2 | 12-16 밤 | A2 재현(임실군 증상) → 동의 즉시 저장·저장 표시 | 같음 + 새로고침 복원 |
| 3 | 12-17 오전 | A5 문답형 자가진단 → 모바일 점검 목록·작은 수정 | 같음 + 작성 서식 PDF에 답이 그려지는지 |
| 4 | 12-17 오전 | PR-1 열기 → CI 8개 확인 → 병합(사용자) | |
| 5 | 12-17 오전~오후 | A4 백엔드(기간 안 업로드 예외·재판정) → 마이페이지 다시 올리기 → 시험 | 백엔드 시험(Linux), 리허설 흐름 |
| 6 | 12-17 오후 | A3 같은 사람 찾기·이어 쓰기 | 백엔드 시험, 두 브라우저로 이어 쓰기 |
| 7 | 12-17 오후 | PR-2 열기 → CI → 병합 → 팀장 VM 반영·리허설 | 리허설 체크(부모 prd 공통 완료 기준) |
| — | 12-18 | 코드·체험 링크를 바꾸지 않는다 | |

## 3. 확인 명령

```text
# 신청자 화면 (<fe>)
npm run lint
npm run build
node --test tests/*.test.ts src/forms/*.test.ts        # 기준선 12-16: 121 통과

# 공용 디자인 파일 (<repo>/apps/youth/demo/frontend)
node scripts/sync-shared-styles.mjs --check ../../../savings-applicant/demo/frontend

# 백엔드 (<officer>) — Windows에서는 fcntl 때문에 CI 스크립트가 실패한다. WSL(handoff/30) 또는 CI 결과로 확인한다
python .github/ci/backend.py            # PYTHONPATH, CI_SYNTHETIC_ROOT는 monorepo-ci.yml 참고
python -m pytest demo/backend/tests/<바꾼 시험>.py
python -m demo.backend.tests.run_p4_scenarios
```

- Windows에서 백엔드 시험을 돌리지 못하면 "Windows에서 실행 못 함, CI로 확인"이라고 적는다. Windows 전용 실패를 회귀로 보지 않는다.
- P4 '총점 숫자(99) 없음' 검사는 문서 해시 때문에 가끔 오탐한다(handoff/29 §8). 다시 돌려 확인하고 결과를 그대로 적는다.

## 4. 화면 확인 절차 (PC 1280px, 휴대폰 390px)

1. 백엔드(8000)·신청자(5173)·담당자(5174)를 켠다(Windows는 수동, `windows-dev-env` 메모·handoff/06).
2. 신청 → 본인인증(가상 값) → 서식 5종 작성(A1·A2·A5 확인) → 서류 업로드(합성 견본) → 제출 → 마이페이지.
3. A4: 센터 관리자로 신청 기간 켜기(지금 시각이 기간 안) → 새 신청 제출 → 마이페이지에서 서류 하나 다시 올리기 → 담당자 상세에서 새 서류·새 판정 확인 → 기간을 마감으로 바꾸면 '다시 올리기'가 사라지는지 확인. 보완은 B 흐름 그대로 한 번 돌려 깨지지 않았는지 본다.
4. A3: 브라우저 A에서 작성 중 → 브라우저 B(시크릿 창)에서 같은 본인정보로 본인인증 → 이어 쓰기 → A에서 403 안내 확인.
5. 각 단계 화면을 캡처해 PR 본문에 붙인다.

## 5. 되돌릴 지점

- 자식별 커밋 묶음의 첫 커밋 직전. PR-1과 PR-2는 독립적으로 되돌릴 수 있다.
- VM 반영 뒤 문제면 팀장의 `rollback/<시각>` 태그로 돌아간다(팀장).
