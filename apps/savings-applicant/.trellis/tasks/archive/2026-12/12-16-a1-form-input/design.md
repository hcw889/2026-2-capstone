# 설계 — A1 서식 작성 오류

경로는 `apps/savings-applicant/demo/frontend/` 기준.

## 1. 자동 넘김 없애기

- `PdfFormsWorkspace.tsx` 799~818의 자동 이동 `useEffect`와 `completionRef`를 지운다.
- 대신 '이 서식 완료 안내'를 그린다. 보일지는 순수 함수로 정한다.
  - 새 모듈 `src/forms/form-progress.ts`
    - `formCompletion({ formNo, mode, readOnly, paper, remaining, nextFormNo }) → { kind: 'hidden' | 'complete', next: number | null }`
    - `edit` 모드이고 읽기 전용·종이 제출이 아니고 `remaining === 0`이면 `complete`. 다음 서식 번호(없으면 null = 업로드 단계로)를 함께 준다.
  - 완료 안내는 서식 아래 이전/다음 줄(`pdf-forms__nav`) 바로 위의 `Notice`(tone success): "이 서식의 필수 항목을 모두 입력했습니다." + 강조 버튼 '다음 서식으로'(마지막이면 '서류 제출 단계로'). 버튼은 기존 `selectForm`(저장 먼저) / 기존 다음 단계 경로를 그대로 쓴다.
  - 안내는 `role="status"`로 한 번만 알린다. 입력 칸의 초점은 옮기지 않는다(입력 도중 초점을 뺏지 않는다).
- '다음으로' 버튼의 동작, 미완료 서식 목록 안내, 필수 조건은 바꾸지 않는다.
- spec `pdf-form-workspace.md` 102행 "When an actively edited form changes from incomplete to complete, advance once…"를
  "Never advance automatically. When the active form becomes complete, show a completion notice with an emphasised next action"으로 고친다.

## 2. 잠긴 칸의 이유

- 새 모듈 `src/forms/locked-field.ts`: `lockReason(key, { group, identityLocked, householdSize, readOnly, autoDate }) → string | null`

  | 칸 | 이유 문구 |
  |---|---|
  | `residencePeriod` | 전입일을 넣으면 자동으로 표시됩니다. |
  | `workPeriod` | 입사일을 넣으면 자동으로 표시됩니다. |
  | `monthlyDeposit` | 월 납입액은 10만 원으로 정해져 있어 자동으로 표시됩니다. |
  | `householdSizeCount` | 가구원 수에서 '10인 이상'을 고르면 입력할 수 있습니다. |
  | 본인인증 후 `name`·`birth` | 본인인증한 정보로 고정됩니다. |
  | 작성일 연·월·일, `written*`, `auto_date` | 제출할 때 자동으로 채워집니다. |
  | 서식 전체 읽기 전용(제출 뒤) | 안내하지 않음(기존 읽기 전용 안내가 있음) |

  문구는 구현 때 실제 서식과 맞춰 확정한다(재현 결과에 따라 표를 고친다).
- 렌더링: 잠긴 칸은 `disabled` 대신 `aria-disabled="true"` + `readOnly`(글자 칸) / `onClick`에서 `preventDefault`(체크칸)로 두어 누르거나 초점을 줄 수 있게 한다.
  눌렀을 때와 초점을 받았을 때 시트 위 한 줄 알림 영역(`aria-live="polite"`)에 이유를 보인다. 각 칸은 `aria-describedby`로 이유 문구를 가리킨다.
- 값 계산(`readChoice`), `toggleChoice`의 무시 규칙, 칸 위치·크기는 바꾸지 않는다. 진짜 읽기 전용(제출 뒤)은 지금처럼 `disabled`.

## 3. 시험

- `tests/form-progress.test.ts`: 예금주 첫 글자로 필수가 0이 돼도 `complete`일 뿐 이동 지시가 없다(이동 함수가 없다는 점은 화면 확인), 읽기 전용·종이·preview 모드는 `hidden`, 마지막 서식은 `next: null`.
- `tests/locked-field.test.ts`: 표의 칸마다 문구, 잠기지 않은 칸은 null, '10인 이상'을 고르면 null.
- 남은 필수 칸 계산(`requirementSatisfied`·`truthy`)은 이번에 옮기지 않는다(동작을 바꾸지 않으므로). 옮기면 같은 시험을 먼저 쓴다.

## 4. 재현

- `research/repro.md`에 칸별로: 절차(신청 → 본인인증 → 참여 신청서 → 칸 순서), 기대, 실제(main), 실제(fcb956d), 원인.
- fcb956d는 `git worktree add`로 따로 꺼내 신청자 화면만 띄워 비교한다(백엔드는 main 것을 써도 이 부분 동작은 같다 — 다르면 적는다).

> 12-17 변경(사용자 요청): 필수 항목을 다 채웠을 때의 완료 안내와 그 안의 '다음 서식으로' 버튼은 없앴다. 이미 있는 '다음으로' 버튼과 겹쳐서다. 자동 넘김을 하지 않는 원칙은 그대로이고, `form-progress.ts`와 그 시험도 함께 지웠다.
