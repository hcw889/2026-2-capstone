# B4 적립금 미납자 명단 — 실행 순서

<wt> = `~/capstone/worktrees/26-2-capstone-arrears`, <app> = `<wt>/apps/savings-officer`,
<python> = `~/capstone/26-2-capstone/apps/savings-officer/.venv/bin/python`(그 venv에 설치하지 않는다. worktree 코드를 읽는다).

## 1. 순서와 목표 시각 (12-17, 오늘 밤 체험 링크 반영 기준)

| 시각 | 단계 | 끝난 표시 |
|---|---|---|
| ~14:40 | 계획 승인 | 사용자 답 |
| ~15:00 | 개발 환경: <app>/.env(담당자 비밀번호·서명 키는 python secrets로 만들고 출력하지 않음), 화면 `npm ci` | `.env` 권한 600, node_modules |
| ~16:30 | 백엔드: `arrears_files.py` → `rules/arrears.py` → `api/arrears.py` + `main.py` → `test_officer_arrears.py` | 새 시험 통과 |
| ~17:45 | 화면: `arrears-model.ts`(+시험) → `api.ts` → `ArrearsCheck.tsx`·`arrears.css` → `ArrearsSheetButton.tsx` → `OfficerConsole.tsx` 탭 | lint·build·시험 통과 |
| ~18:15 | 합성 생성기 `demo/fixtures/make_arrears_samples.py` → 개발 서버로 화면 확인(사용자) | 기대값과 같음 |
| ~19:00 | P4 새 허용 목록, CI 필수 목록, officer CI 필수 시험 전체·P4·시나리오 일부, spec·handoff·D19 | 모두 통과 |
| ~19:30 | 커밋·push·PR(사용자 허락 범위 안) → CI 8개 → 병합(12-16 위임 조건) | 병합 커밋 |
| ~20:30 | 사용자 확인 뒤 체험 링크 반영(`scheduled_apply.sh --now`, systemd) → 반영 뒤 점검 | 점검 실패 0 |
| ~21:30 | 덱 반영 메모, 합성 파일 경로, `~/CLAUDE.md`·`최근이슈.md`·README 기록, 개발 서버 끄기 | 기록 끝 |

늦어지면 자르는 순서: (1) 20일 기준 선택 → (2) 결과 표의 상태 칩 거르기 → (3) 명부 경고 일부. 엑셀·CSV 대조, 결과 화면, 엑셀 저장, 안내 문구는 자르지 않는다.

## 2. 확인 명령 (<app>에서)

```bash
# 백엔드 새 시험
<python> -m pytest -q demo/backend/tests/test_officer_arrears.py
# 관련 기존 시험(접근 제어·B3 엑셀·판독 차례)
<python> -m pytest -q demo/backend/tests/test_access_control.py demo/backend/tests/test_officer_sheet_export.py demo/backend/tests/test_ocr_gate.py
# CI 필수 시험 전체(통합 CI와 같은 목록)
CI_SYNTHETIC_ROOT=$(mktemp -d) <python> .github/ci/backend.py
# P4 시나리오
<python> -m demo.backend.tests.run_p4_scenarios
# 담당자 화면 (demo/frontend에서)
npm run lint && npm run build && node ../../.github/ci/frontend.mjs
```

- 원본 서식이 없어 실패하는 시험(handoff/17 RIGHTS_DEPENDENT)과 이번 변경 때문에 실패하는 시험을 나눠 적는다. 환경(이 VM: Ubuntu 24.04, Python 3.12.3, Node 24)도 함께 적는다.
- 판독이 많은 시험을 몰아 돌리지 않는다. 이번 기능 시험은 판독을 하지 않는다.

## 3. 개발 서버와 화면 확인

- 띄우기 전 `ss -ltnp | grep -E ':(80|51)[0-9]{2}\b'`. 8100·8200·8181~8183(체험 링크), 8210·8211(리허설)은 쓰지 않는다.
- 백엔드: `cd <app> && mkdir -p <wt>/.run/tmp && TMPDIR=<wt>/.run/tmp <python> -m uvicorn demo.backend.main:app --env-file .env --host 127.0.0.1 --port 8000`
  (TMPDIR을 따로 줘서 판독 차례 잠금이 체험 링크와 섞이지 않는다. 이 기능은 판독을 하지 않지만 서버의 다른 경로를 위해 지킨다.)
- 화면: `cd <app>/demo/frontend && npm run dev -- --port 5174 --strictPort --host 127.0.0.1`
- 사용자(팀장 PC):
  1. `ssh -L 5174:127.0.0.1:5174 -L 8000:127.0.0.1:8000 test`
  2. 합성 파일 받기: `scp 'test:<app>/demo/fixtures/samples/arrears/*' .`
  3. http://localhost:5174/officer 열기. 비밀번호는 VM 터미널에서 `grep '^OFFICER_PASSWORD=' <app>/.env`로 직접 본다(세션은 출력하지 않음).
  4. 도·청년허브센터 → '적립금 납입 확인' → 명부·입금 내역 xlsx → 대조하기 → 요약·표·경고 확인 → 엑셀로 저장.
  5. 같은 일을 CSV로, 시군(전주시)으로 한 번 더. PDF·사진을 올려 '개발 중' 안내 확인.
- 개발 DB(<app>/demo/demo.db)만 쓴다. 대조는 DB를 쓰지 않으므로 시드가 필요 없다(목록 화면이 비어 있어도 된다).

## 4. 커밋·PR

- 커밋·push는 사용자가 이 작업에서 허락할 때만 세션이 한다(작성자 hcw889, 한국어 메시지, Claude 흔적 없음). 허락이 없으면 `git add` 목록·메시지·push 명령만 알린다.
- 커밋 전 `git status`: `.env`·`demo.db`·`storage/`·모델·`demo/fixtures/samples/`·`.trellis/.developer`가 없는지 본다.
- PR: 기준 `main`, 제목 `feat(savings-officer): 담당자 화면 적립금 미납자 명단(B4, 엑셀·CSV 대조)`. 본문에 바뀐 파일·시험 결과(환경)·남은 일·기관 결정 D19.
- 병합: `~/CLAUDE.md` 12-16 위임 조건(이 세션이 연 PR, CI 8개 모두 끝나고 실패 0, mergeable, 변경 요청 없음). 병합해도 체험 링크는 바뀌지 않는다.

## 5. 체험 링크 반영 (사용자 확인 뒤)

1. main CI 8개 통과 확인 → 보류 대상 파일(requirements·models.py·.env.example·서식·칸 좌표)이 바뀌지 않았는지 확인(이 PR은 건드리지 않음).
2. `~/demo-deploy/README.md` '바로 반영': `scheduled_apply.sh --now`를 systemd 아래에서 돌린다(사본 빌드 → 리허설 → `apply.sh` → 반영 뒤 점검).
3. 반영 뒤: health 200, 담당자 화면 JS에 '적립금 납입 확인' 글자, 로그인 없이 `POST /api/officer/arrears/check` 401, DB 비교 6개.
4. 로그인한 공개 링크 점검(`smoke_check.py`)과 공개 링크에서 합성 파일 대조는 따로 묻는다(배포 `.env`를 스크립트 안에서만 읽게 됨).
5. 12-18에는 반영하지 않는다. 기록은 `~/CLAUDE.md`(임시 배포·pull 기록), `~/최근이슈.md`, `~/demo-deploy/README.md`.

## 6. 되돌릴 지점

- 병합 전: PR을 닫는다(main·링크 영향 없음).
- 병합 뒤·반영 전: 링크는 그대로다. 필요하면 되돌림 PR.
- 반영 중 실패: `apply.sh`가 스스로 되돌린다. DB 표·칸 변경이 없어 코드만 되돌리면 된다.
- 반영 뒤: README '되돌리기'와 `rollback/<시각>` 기록으로 이전 커밋(`da7b2a5`)으로 되돌린다.
