# 설계 — A2·A3

경로: FE = `apps/savings-applicant/demo/frontend/`, BE = `apps/savings-officer/demo/backend/`.

## A2. 동의 즉시 저장과 저장 상태

### 흐름
- `ApplyFlow.tsx`에 `saveConsents()`를 둔다: 지금 `persistForms`의 동의 부분(`postConsents`)만 떼어, 글자 저장과 **같은 `saveQueue`** 에 줄 세운다(요청이 겹치지 않게).
- 부르는 때: 개인정보·고유식별·제3자 동의 값이 바뀔 때, 행정정보 동의에서 '동의함'이면서 서명을 확정했거나 손서명(종이) 모드일 때.
  서명이 없는 '동의함'은 보내지 않는다(백엔드가 거부하거나 빈 서명이 남지 않게). 서명을 지우면 지금 PATCH 규칙(form5 서명 비우면 동의 서명도 지움)을 그대로 따른다.
- `persistForms`(전체 flush)는 그대로 둔다. 전환 경계에서 한 번 더 확인하는 안전망이다.
- 제출 뒤(`readOnly`)에는 `save`·`saveConsents` 모두 부르지 않는다.

### 저장 상태 줄
- 새 `src/lib/save-status.ts`: `saveStatusText({ phase, savedAt, dirty }) → { tone, text }`
  - saving → "저장 중…", saved → "저장됨 14:32"(KST, `savedAt`), failed → "저장하지 못했습니다" + 다시 시도 버튼, idle·dirty → "저장 전"
- `savedAt`은 마지막 성공 시각(요청 큐가 비었을 때). 기존 `SaveStatus` 계약(spec `applicant-ux-contract.md` Saving)을 바꾸지 않고 시각만 더한다.
- 위치: 서식 단계 머리줄(지금 '저장하지 않은 변경' 자리, 1209). `role="status"`.

## A3. 같은 사람 찾기와 이어 쓰기

### 같은 사람의 기준
- `match_key = sha256("savings-identity-v1\0" + 성명(공백 제거) + "\0" + 생년월일(YYYY-MM-DD) + "\0" + 휴대폰 숫자 11자리)`의 hex.
- 새 BE 모듈 `identity_match.py`: `match_key(name, birth, phone)`, `find_existing(session, program_code, key, legacy) → Application | None`.
  - `identity_json.match_key`가 같은 신청을 찾는다(SQLite `json_extract`).
  - 이 기능 전에 만든 신청(`match_key` 없음)은 성명·생년월일·가린 번호(`010-****-뒤4자리`)가 모두 같으면 같은 사람으로 본다.
  - 여럿이면 제출·심사·결정된 신청을 먼저, 그다음 가장 최근 작성 중 신청.
- `applicant_identity()`(신청자 응답)와 담당자 응답에서 `match_key`를 뺀다.

### `verify_identity` 흐름 (BE `api/applications.py`, 한 쓰기 트랜잭션)
1. 입력 검사(지금 그대로).
2. 지금 신청(`application_id`)이 작성 중이고 본인인증 전인지 확인(지금 그대로).
3. `find_existing`으로 같은 사람의 **다른** 신청을 찾는다.
   - 없음 → 지금처럼 인증 정보를 저장하고 `match_key`를 함께 저장. 응답에 `resumed: null`.
   - 있음 → 지금 신청이 비어 있으면(본인인증·서류·동의·서식 값 없음) 지운다. 서명 파일은 만들기 전이므로 남지 않는다.
     찾은 신청에 새 소유자 토큰을 만들어 `applicant_access_hash`를 바꾸고 `set_owner`로 쿠키를 준다.
     응답 `{resumed: {id, application_no, status}}`(성명·번호 등 개인정보 없음). 작성 중이 아니면 `status`로 마이페이지 안내.
   - 지금 신청이 비어 있지 않으면(드문 경우) 새로 만들지 않고 409 "이미 작성 중인 신청이 있습니다" 대신 지금 동작을 유지하고 위험으로 적는다.
4. 응답 모양은 기존 `{identity, form1}`에 `resumed`만 더한다(하위 호환).
- 소유자 쿠키 이름·확인은 `owner_cookie.py`의 `set_owner`·`is_owner`를 그대로 import해 쓴다(파일은 고치지 않음).
- 미들웨어(`applicant_access.py`)는 `/identity` 요청을 지금 신청의 소유자로 확인한다. 찾은 신청에 대한 권한은 본인인증 통과로 새로 생기므로 미들웨어는 바꾸지 않는다.

### FE 흐름
- `IdentityCheck` → `verifyIdentity` 응답에 `resumed`가 있으면:
  - 작성 중: `ACTIVE_APPLICATION_KEY`를 찾은 번호로 바꾸고, 기존 복원 경로(209~247: 서버에서 form1·답·서식5·동의를 읽음)를 다시 탄다. "작성 중이던 신청을 이어서 엽니다."를 한 번 알린다.
  - 그 밖: 마이페이지로 간다.
- 403(다른 기기가 이어 씀): 서식 단계에서 쓰기가 403이면 위 안내와 '다시 본인 확인' 버튼(진행 번호를 지우고 본인인증 단계로). 403 문구는 `error-copy`의 소유권 문구를 이 경우에 맞게 쓴다(상태 번호로만 판단, 예외 본문을 읽지 않음).
- `ResumeApplication.tsx`(PR #77)는 바꾸지 않는다. 같은 브라우저 재방문은 그대로 거기서 처리된다.

### 경합
- 같은 사람이 두 기기에서 동시에 본인인증: `transactional_write`가 쓰기를 하나씩 처리하므로 뒤의 요청이 앞 요청이 저장한 `match_key`를 찾는다.
- 앞 기기의 줄 서 있던 PATCH: 토큰이 바뀐 뒤 도착하면 403(쓰기 없음). 데이터는 마지막 기기 기준.

### 시험
- BE 새 파일 `tests/test_identity_resume.py`: 같은 사람 → 새 신청 안 생김·빈 신청 지워짐·쿠키 교체·앞 쿠키 403, 제출한 신청 → `resumed.status`, 다른 사람 → 새 신청, 공백 다른 이름 → 같은 사람, 옛 신청(키 없음) 대조, 응답에 `match_key` 없음, 다른 사업(job_package) 신청은 찾지 않음.
- FE `tests/save-status.test.ts`.
