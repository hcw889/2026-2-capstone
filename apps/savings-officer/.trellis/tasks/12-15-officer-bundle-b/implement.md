# 실행 계획 — 두배적금 담당자 화면 묶음 B

> 12-15 밤: PR-1·PR-2·PR-3을 PR #67·#68·#69로 열어 main에 병합했고(`e501f72`, CI 모두 통과), 23:20에 체험 링크에 반영했다(`rollback/20261215-232053`). 23:30에 사용자 요청으로 보완을 켰다(기준 버전 2). 반영 순서는 5절과 같았다.
>
> 12-15~16: B3(PR-4)도 사용자 요청으로 도청 결정 전 기본값으로 만들어 #71로 병합했고(12-16 00:05, `a037e52`), 00:12에 같은 순서로 반영했다. Trellis 정리는 #70과 12-16 정리 PR에서 했다. 계약 전달과 공용 파일 변경 알림은 사용자가 한다.

- 기호
  - `<wt>` = `~/capstone/worktrees/26-2-capstone-officer-b`
  - `<app>` = `<wt>/apps/savings-officer`
  - `<python>` = `~/capstone/26-2-capstone/apps/savings-officer/.venv/bin/python`(이 venv에는 설치하지 않는다)
- 결과를 적을 때는 환경(VM, Python 3.12.3, Node 24.22.3)을 함께 적는다. CI는 Python 3.14, Node 26이다.

## 0. 먼저 할 것
- [x] 사용자 승인(이 계획) 뒤 `python ./.trellis/scripts/task.py start .trellis/tasks/12-15-officer-bundle-b`(`<app>`에서)
- [x] PR마다 자식 태스크를 만든다(`task.py create ... --parent`): PR-1 B2·B5, PR-2 B1 백엔드, PR-3 B1 화면, PR-4 B3
- [x] **push 준비**: 이 VM에는 GitHub 인증이 없다. 사용자가 SSH 키를 등록하기 전에는 커밋까지만 하고, push·PR 링크는 사용자에게 넘긴다.
- [x] 개발 환경(`<wt>`)
  - 이미 있음(B5 조사 때 준비)
    - OCR 모델 `<app>/engine_v2/models/own`(고정 해시 일치)
    - `<app>/.env`(권한 600, 임의 값)
    - 개발 DB(합성 신청 4건)
  - 할 일
    - `cd <app>/demo/frontend && npm ci --ignore-scripts`
    - `cd <wt>/apps/savings-applicant/demo/frontend && npm ci --ignore-scripts`(화면 확인용)
    - 필요하면 `cd <app> && <python> -m demo.backend.tools.seed_officer_demo`로 합성 시연 데이터를 넣는다(정리는 `--clean`).

## 1. PR 순서와 날짜

| 순서 | 브랜치 | 내용 | 목표 |
|---|---|---|---|
| PR-1 | `feat/officer-input-view` | B2 신청서 입력 내용(오른쪽 2번 칸), B5 판독 방식·판정한 때 한 줄, spec 순서 고침, 이 태스크 문서 | 12-16 병합 |
| PR-2 | `feat/officer-supplement-api` | B1 백엔드: Review 칸 5개, `supplement_trigger`, 기준 버전 `{allowed, days, trigger, days_note}`, `POST .../supplement-request`, 상세·목록 투영, `_supplement_view` 기준 버전 사용, 시험, `보완_계약.md` 확정 | 12-16 병합 → A에게 알림 |
| PR-3 | `feat/officer-supplement-ui` | B1 화면: 보완 상태 줄, 담당자 처리 칸의 보완 요청, 목록 칩, spec | 12-17 오전 병합 |
| 반영 | — | 12-17 오후: `next.sh` → 사본 시험·리허설 → `apply.sh`(사용자 확인) → 공개 링크 점검 → D2 판단(보완 켤지, 사용자 확인) | 12-17 |
| PR-4 | `feat/officer-sheet-export` | B3 xlsx: `xlsx_sheet.py`, `api/officer_export.py`, `SheetExportButton.tsx`, P4 허용 목록(`OFFICER_SHEET_ALLOWLIST`), 시험 | 도청이 열·범위를 정한 뒤(실제: 결정 전 기본값으로 12-16 병합, #71) |

- 각 PR은 `origin/main`에서 새 브랜치를 만든다. 앞 PR이 아직 병합되지 않았다면 그 브랜치 위에 쌓는다.
- PR 본문에는 무엇을 왜 바꿨는지, 확인 결과(환경 포함), 화면 확인 순서를 쓴다. 커밋 메시지와 PR에는 Claude 흔적을 남기지 않는다.
- 12-18 당일에는 코드·체험 링크를 바꾸지 않고, 판독을 몰아 돌리지 않는다.

## 2. PR별 할 일

### PR-1 (B2·B5)
- [x] `backend/officer_form_view.py`: 묶음·라벨(신청자 서식 화면 용어), `format_date`, 목록 잇기, 빈 값 null
- [x] `api/officer.py` `review_detail`에 `application_form`
- [x] `frontend/src/api.ts` 타입, `form-inputs.ts`(+시험), `ApplicationFormPanel.tsx`, `reading-source.ts`(+시험)
- [x] `ReviewDetail.tsx`: 칸 순서 1~5, 판독 결과 칸에 판독 방식·판정한 때
- [x] `tests/test_officer_application_form.py`를 `.github/ci/backend.py` 필수 목록에 넣는다
- [x] spec `officer-documents.md` 칸 순서와 새 칸(영어)

### PR-2 (B1 백엔드)
- [x] `models.py` Review 칸 5개(기본 NULL)
  - [x] 새 DB와 옛 DB(칸 없는 사본)에서 기동·`_add_missing_columns`를 시험한다.
  - [x] 리뷰 트리거 문장은 바꾸지 않는다.
- [x] `rules/programs.py`: `supplement_trigger`(두배적금 officer, 취업패키지 submission)와 `supplement_days_note`
- [x] `rules/criteria.py`: 기본값·`read_criteria` 병합에 `trigger`·`days_note`를 넣는다. PUT 검증은 `trigger`를 받지 않는다.
- [x] `api/officer.py`
  - [x] `supplement-request` 경로와 오류 표(design 2-4)
  - [x] 상세 `supplement`·`supplement_policy`, 목록 `supplement_state`·`supplement_deadline`
  - [x] `_supplement_view`가 기준 버전을 보게 한다
- [x] 시험 `tests/test_officer_supplement_request.py`
  - 꺼진 기준 버전은 409다.
  - 켠 새 버전에서는 200이고 revision +1, 칸 저장, 기한 = 지금 + days다.
  - 버전 없음 428, 오래된 버전 409, 역할 403, 대상 검증 400, 진행 중 409, 결정 뒤 409
  - 다시 요청하면 이력이 남는다.
  - 신청자 응답에는 아무것도 새로 실리지 않는다.
  - 취업패키지 동작이 그대로다(P5).
  - 이 파일을 CI 필수 목록에 넣는다.
- [x] `보완_계약.md` 확정본을 사용자에게 전달한다.

### PR-3 (B1 화면)
- [x] `ReviewDetail.tsx`: 정책이 꺼졌으면 기존 경고, 켜졌으면 보완 상태 줄. 담당자 처리 칸에 보완 요청(서류 체크·사유·기한 미리보기·보내기)
- [x] 저장 오류는 `review-save.ts` 규칙을 따른다. 보낸 뒤 상세를 다시 읽는다.
- [x] `ApplicationList.tsx`·`list-model.ts` 보완 칩(+시험). 탭 분류는 그대로 둔다.
- [x] spec `officer-documents.md`, `backend/access-control.md`(새 경로는 담당자 보호 범위)

### PR-4 (B3, 12-15 사용자 요청으로 도청 결정 전 기본값)
- [x] 열·역할·범위를 `prd.md`에 적는다('도청 결정 대기' 표의 기본값).
- [x] `xlsx_sheet.py`(표준 라이브러리), `api/officer_export.py`(`GET /api/officer/application-sheet.xlsx`), `main.py` 라우터 등록
- [x] `SheetExportButton.tsx`, `api.ts`의 `fetchOfficerSheet()`(금지 단어 없음)
- [x] `run_p4_scenarios.py`: `OFFICER_SHEET_ALLOWLIST`(이유), `_scan`이 두 목록을 건너뜀, [6] inline 검사는 그대로
- [x] `tests/test_officer_sheet_export.py`: 범위, 머리글, 원본 주소 없음, 역할 403, zip·XML 파싱
- [ ] 묶음 A·B4 담당에게 P4 허용 목록이 바뀌었다고 알린다.

## 3. 확인 명령 (각 PR, `<wt>`에서)
```bash
# 담당자 화면 (CI frontend 작업과 같음)
cd <app>/demo/frontend && node node_modules/typescript/bin/tsc -b && npm run build && npm run lint && node ../../.github/ci/frontend.mjs
# 백엔드 CI 필수 시험 (CI backend 작업과 같음, 임시 1.4~1.8GB를 쓰고 끝나면 지운다)
cd <app> && T=$(mktemp -d) && CI_SYNTHETIC_ROOT=$T PYTHONPATH=.github/ci/safety:. ENGINE_V2_OCR=off <python> .github/ci/backend.py; rm -rf "$T"
# 고친 부분과 시나리오
cd <app> && <python> -m pytest -q demo/backend/tests/test_officer_application_form.py demo/backend/tests/test_officer_frontend_integration.py
cd <app> && <python> -m demo.backend.tests.run_p4_scenarios && <python> -m demo.backend.tests.run_p5_scenarios
# 루트 출처·공통 OCR 검사 (CI sources 작업)
cd <wt> && python3 scripts/check_sources.py
```
- 전체 시험은 PR-2 뒤에 한 번, 12-17 오전까지 돌린다(15~25분, 여유 공간을 먼저 본다).
  - 명령: `JBAI_API_KEY= JBAI_ALLOW_REAL_DOCS=false PROGRAM_LLM_ENABLED=false <python> -m pytest -q demo/backend/tests engine_v2/tests`
- 실패는 두 가지로 나눠 적는다. 원본 서식이 없어 실패하는 시험(handoff/17 RIGHTS_DEPENDENT, 예: p7·p14)과 이번 변경 때문에 실패하는 시험이다.
- 기존 기대값은 고치지 않는다. 정책 때문에 바꿔야 하면 이유를 적고 승인을 받는다.

## 4. 화면 확인 (사용자 PC)
1. 세션이 개발 서버를 띄운다. 먼저 `ss -ltnp | grep -E ':(80|51)[0-9]{2}\b'`로 포트가 비었는지 본다.
   - 백엔드: `cd <app> && <python> -m uvicorn demo.backend.main:app --env-file .env --host 127.0.0.1 --port 8000`
   - 담당자 화면: `cd <app>/demo/frontend && npm run dev -- --port 5174 --strictPort`
   - 신청자 화면: `cd <wt>/apps/savings-applicant/demo/frontend && npm run dev -- --port 5173 --strictPort`
2. 사용자 PC에서 포트를 전달해 둔다: `ssh -L 5173:127.0.0.1:5173 -L 5174:127.0.0.1:5174 -L 8000:127.0.0.1:8000 <VM 접속 이름>`
3. 개발용 담당자 비밀번호는 사용자가 VM 터미널에서 직접 본다: `grep '^OFFICER_PASSWORD=' <app>/.env`. 세션은 값을 출력하지 않는다.
4. 확인 순서
   - 담당자 로그인(http://localhost:5174)
   - 목록에서 보완 칩을 본다.
   - 상세에서 '2 신청서 입력 내용'을 작성서식 PDF와 대조하고, 판독 결과의 판독 방식·판정한 때를 본다.
   - (켠 기준 버전의 새 신청에서) 보완 요청을 보낸다.
   - A 병합 뒤: 신청자 마이페이지(http://localhost:5173)에서 보완 안내 → 다시 올리기 → 보완 제출 → 담당자 상세에서 '보완 제출됨'을 확인한다.
5. 세션은 API를 curl로 먼저 확인한다. 작업이 끝나면 개발 서버를 끈다.

## 5. 체험 링크 반영 (12-17, `~/demo-deploy/README.md` '새 main 반영하기')
1. `~/demo-deploy/next.sh`: 통합 저장소 사본(`~/demo-deploy/next`)을 만들고, 원본 서식을 덧씌워 빌드한다(앱마다 하나씩).
2. 사본에서 바뀐 시험을 돌리고 리허설을 한다(빈 DB). 배포 worktree에서는 시험을 돌리지 않는다.
3. `~/demo-deploy/apply.sh --check ~/demo-deploy/next`로 확인만 한다.
4. **사용자 확인** 뒤 `apply.sh ~/demo-deploy/next`를 돌린다.
   - 백엔드가 5초쯤 끊기고, 실패하면 스스로 되돌린다.
   - DB 되돌림 사본은 `rollback/<시각>`에 생긴다.
   - 새 Review 칸이 체험 DB에 생긴다(되돌릴 수 없음).
5. `smoke_check.py`로 공개 링크를 점검한다. 점검용 신청 1건은 지우기 직전에 id와 만든 시각을 함께 확인한 뒤 지운다.
6. D2: 리허설에서 B1과 A4가 끝까지 동작하면, **사용자 확인** 뒤 시연 직전에 도 역할로 새 기준 버전(`supplement {allowed: true, days: 7}`)을 만든다. 끌 때는 `allowed: false` 버전을 하나 더 만든다.
7. `~/CLAUDE.md`의 반영 기록과 트래픽 기준점을 갱신한다.

## 6. 되돌릴 지점
- PR 단위로 되돌릴 수 있다(`git revert`). PR-2를 되돌려도 새 칸은 DB에 남지만, 옛 코드는 이 칸을 무시한다.
- 체험 링크 코드는 `apply.sh`의 자동 되돌림이나 README '되돌리기'로 돌린다.
- 기준 버전은 지우지 않는다. 끄려면 새 버전을 만든다.

## 7. task.py start 전에 확인
- [x] `prd.md`·`design.md`·`implement.md`·`보완_계약.md`를 사용자가 승인했다.
- [x] `implement.jsonl`·`check.jsonl`에 실제 spec 항목이 들어 있다.
