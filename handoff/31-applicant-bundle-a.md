# 31 신청자 화면 추가 개발 — 묶음 A (2026-12-16~17)

[← START HERE](README.md)

2026-12-16~17에 두배적금 **신청자 화면**에서 다섯 가지를 고치거나 더했습니다(PR #79·#80).
이 문서에는 다음을 모았습니다:
- 무엇이 바뀌었는지
- 코드가 어디 있는지
- 담당자 쪽(묶음 B)과의 경계
- 남은 위험

상세 설계와 그렇게 만든 이유는 §2에 적은 spec에 있습니다. 담당자 쪽 짝 문서는 [29 묶음 B](29-officer-bundle-b.md)입니다.

작업 기록은 Trellis 부모 태스크 [`12-16-applicant-bundle-a`](../apps/savings-applicant/.trellis/tasks/archive/2026-12/12-16-applicant-bundle-a/prd.md)에 있습니다(설계 `design.md`, 순서 `implement.md`, 팀장 전달 메모 `B_담당_메모.md`). 자식 태스크도 같은 보관 폴더(`apps/savings-applicant/.trellis/tasks/archive/2026-12/`)에 있습니다.

## 1. 한눈에 보기

| 번호 | 바뀐 것 | 신청자가 보는 것 | 켜는 조건 | PR |
|---|---|---|---|---|
| A1 | 서식 자동 넘김 없앰 | 필수 칸이 다 차도 서식이 저절로 바뀌지 않습니다. '다음으로'·서식 목록을 눌러야 이동합니다. 막힌 칸을 누르면 칸 아래에 이유가 보입니다 | 늘 | #79, #80 |
| A2 | 동의·서명 즉시 저장 | 동의(서식3·4)·행정정보 동의·서명·서명 방식을 고르면 바로 저장됩니다. 저장 상태 줄에 "저장됨 14:32"처럼 마지막 저장 시각이 보입니다 | 늘 | #79 |
| A5 | 문답형 자가진단 | 자가진단(공개 서식1)을 열면 한 문항씩 예·아니오로 답하는 화면이 먼저 나옵니다. '서식으로 보기'와 오갈 수 있습니다. 휴대폰 폭(360~430px)에서 줄바꿈 두 곳을 고쳤습니다 | 늘 | #79 |
| A4 | 신청 기간 안 서류 다시 올리기 | 제출 뒤에도 신청 기간 안이면 마이페이지 '내려받기·다시 올리기' 열에서 제출한 서류를 한 칸씩 바꿀 수 있습니다. 새 파일이 최종 서류가 되고 판정을 곧바로 다시 계산합니다 | 센터가 신청 기간을 켰을 때(§4) | #80 |
| A3 | 같은 사람 신청 이어 쓰기 | 같은 성명(공백 무시)·생년월일·휴대폰 번호로 본인인증하면 새 신청을 만들지 않습니다. 작성 중이면 다른 창·기기에서도 서식 작성으로 이어지고, 제출했으면 마이페이지가 열립니다. 앞 기기에서 저장하면 "다른 기기에서 이 신청을 이어 쓰고 있습니다."와 '다시 본인 확인'이 나옵니다 | 두배적금은 늘 | #80 |

A1의 '다 채웠습니다' 안내와 '다음 서식으로' 버튼은 #79에 들어갔습니다. 그런데 아래 '다음으로' 버튼과 겹쳐서 12-17 사용자 요청으로 #80에서 없앴습니다.

## 2. 코드 위치

- 백엔드 경로 기준: `apps/savings-officer/demo/backend/`
- 화면 경로 기준: `apps/savings-applicant/demo/frontend/`
- spec 위치: 신청자 화면 spec은 `apps/savings-applicant/.trellis/spec/frontend/`, 백엔드 spec은 `apps/savings-officer/.trellis/spec/backend/`

| 번호 | 백엔드 | 신청자 화면 | 시험 | 설계(spec) |
|---|---|---|---|---|
| A1 | 없음 | `src/forms/PdfFormsWorkspace.tsx`, `src/forms/locked-field.ts` | 화면 `tests/locked-field.test.ts` | [pdf-form-workspace](../apps/savings-applicant/.trellis/spec/frontend/pdf-form-workspace.md) "Saving before transitions" |
| A2 | 없음 | `src/forms/consent-payload.ts`, `src/lib/save-status.ts`, `src/components/SaveStatus.tsx`, `src/pages/applicant/ApplyFlow.tsx` | 화면 `tests/consent-payload.test.ts`·`tests/save-status.test.ts` | [applicant-ux-contract](../apps/savings-applicant/.trellis/spec/frontend/applicant-ux-contract.md) "Consents save immediately" |
| A5 | 없음(기존 `self_check` 저장 그대로) | `src/forms/SelfCheckWizard.tsx`, `src/forms/self-check-flow.ts`, `src/forms/self-check-wizard.css` | 화면 `tests/self-check-flow.test.ts`. 모바일 점검 기록 [mobile-audit](../apps/savings-applicant/.trellis/tasks/archive/2026-12/12-16-a5-selfcheck-mobile/research/mobile-audit.md) | [pdf-form-workspace](../apps/savings-applicant/.trellis/spec/frontend/pdf-form-workspace.md) |
| A4 | `rules/resubmission.py`(열림 조건), `api/documents.py`(`_require_writable`), `api/review.py`(`resubmission_for`, `rejudge_submitted`, `/status`의 `resubmission`) | `src/pages/applicant/MyPage.tsx`, `resubmit-model.ts`, `my-page.css`, `src/api.ts` | `tests/test_intake_resubmission.py`, 화면 `tests/resubmit-model.test.ts` | [applicant-submission](../apps/savings-officer/.trellis/spec/backend/applicant-submission.md) "Intake-period re-upload after submission", [applicant-ux-contract](../apps/savings-applicant/.trellis/spec/frontend/applicant-ux-contract.md) "MyPage re-upload during the intake period" |
| A3 | `identity_match.py`(같은 사람 키·찾기), `api/applications.py`(`verify_identity`, `_is_blank`, `applicant_identity`) | `src/api.ts`(`verifyIdentity`), `src/pages/applicant/IdentityCheck.tsx`, `ApplyFlow.tsx`(`reopen`, 403 안내), `src/App.tsx`(`onRestart`·`onReopen`) | `tests/test_identity_resume.py` | [applicant-submission](../apps/savings-officer/.trellis/spec/backend/applicant-submission.md) "Same-person resume at identity verification", [applicant-ux-contract](../apps/savings-applicant/.trellis/spec/frontend/applicant-ux-contract.md) "Same-person resume and other-device lock" |

## 3. API와 DB

DB 열은 새로 만들지 않았습니다. A3의 같은 사람 키는 기존 `Application.identity_json` 안에 넣습니다.

### 3-1. 신청 기간 안 다시 올리기 (A4)

- `GET /api/applications/{id}/status` 응답에 `resubmission: {open, ends_at}`가 더해졌습니다. 화면은 이 값 하나로 '다시 올리기'를 보일지 정합니다.
- `open`은 아래 조건이 모두 맞을 때만 참입니다(`rules/resubmission.resubmission_window`):
  - 두배적금이다
  - 상태가 `submitted`이다
  - 센터가 켠 신청 기간이 `open`이다
  - 심사 결과(Review)가 있다
  - 담당자 결정이 없다
  - 보완 요청을 한 번도 받지 않았다
- 이때 서류 한 칸 업로드 `POST /api/applications/{id}/documents`만 제출 뒤에도 받습니다.
  - 저장 흐름은 일반 업로드와 같습니다: 저널 기록 → 새 행 → 옛 행 삭제 → 판독 뒤 다시 확인.
  - 같은 쓰기 안에서 이 신청 하나만 `_run_review`와 `_link_overlapping_households`를 다시 돌립니다.
  - 판정 칸은 `update_review`로 씁니다(revision +1).
- 바꾸지 않는 것: 담당자 결정·메모, 보완 칸, 신청 상태, `submitted_at`, 작성 서식 보관본.
- 서류 삭제, 여러 서류 한 번에 올리기, doc-context, 서식·동의·서명은 제출 뒤 그대로 409입니다.
- 조건이 맞지 않거나 판독하는 사이에 기간이 끝나면 409이고 아무것도 저장하지 않습니다.

### 3-2. 같은 사람 이어 쓰기 (A3)

- `POST /api/applications/{id}/identity` 응답에 `resumed`가 더해졌습니다. 다른 신청으로 이으면 `{id, application_no, status}`, 아니면 `null`입니다.
- 같은 사람 판단:
  - 기준은 성명(공백 제거)·생년월일·휴대폰 11자리입니다.
  - 새 신청은 `identity_json.match_key`에 이 세 값의 sha256(`savings-identity-v1`)을 저장합니다.
  - A3 전에 인증한 신청에는 키가 없어서, 성명·생년월일·가린 휴대폰 번호로 찾습니다.
  - 제출한 신청이 있으면 그것을 고르고, 없으면 가장 최근에 고친 초안을 고릅니다.
- 지금 신청이 아직 비어 있을 때(`_is_blank`)만 잇습니다. 이을 때 하는 일:
  - 빈 신청을 지웁니다.
  - 찾은 신청에 새 소유자 토큰을 주고(`applicant_access_hash` 교체), `savings_access_{id}` 쿠키를 보냅니다.
  - 그래서 마지막으로 본인인증한 기기만 쓸 수 있고, 앞 기기는 403을 받습니다.
- 이미 무언가 입력한 신청, 다른 사업, 다른 사람은 예전처럼 따로 둡니다.
- `match_key`는 신청자·담당자 응답 어디에도 나오지 않습니다.

## 4. 켜고 바꾸는 방법

- **A4:** 따로 켜는 스위치가 없습니다. 센터 관리자가 담당자 목록 위에서 두배적금 신청 기간을 켜면([03](03-program-policies.md)) 그 기간 동안 함께 열립니다. 기간을 끄면 제출 뒤 잠금은 예전과 같습니다.
  - 기관이 '스스로 다시 올리기'를 열지 않기로 하면(D17), `rules/resubmission.py`의 `resubmission_window`가 늘 닫히게 바꾸면 됩니다.
  - 그 경우 신청자 화면은 `resubmission.open`이 거짓이라 열을 그리지 않습니다.
- **A3:** 두배적금에서 늘 켜져 있습니다. 운영에서는 §7처럼 같은 사람 키를 인증기관의 연계정보(CI)로 바꿔야 합니다.

## 5. 지킨 규칙

- 업로드 저널, 새 행을 먼저 넣고 옛 행 삭제, 판독은 DB 쓰기 밖에서, Review CAS([05](05-api-auth-and-integrity.md)), 도착 순서 저장을 그대로 씁니다.
- 신청자 화면에는 `UPLOADED`/`REUPLOAD_REQUIRED`와 공개 다시 올리기 안내만 보입니다. 점수·내부 사유·신뢰도·엔진 정보는 보이지 않습니다.
- 담당자 보완 흐름([29 §6](29-officer-bundle-b.md#6-신청자-보완-제출))은 따로입니다. 보완 요청이 한 번이라도 있으면 A4 경로가 닫힙니다.
- 공용 CSS 4파일, 서식 좌표 JSON, `upload_assessment.py`·`engine*`·`ocr`, 기존 시험 기대값은 바꾸지 않았습니다.

## 6. 담당자 쪽(묶음 B)과의 경계

- 바뀐 B 담당 백엔드 파일:
  - `api/documents.py`(제출 뒤 쓰기 예외)
  - `api/review.py`(다시 판정, `/status`)
  - `api/applications.py`(본인인증)
  - `apps/savings-officer/.github/ci/backend.py`(필수 시험 목록)
- `owner_cookie.py`와 `api/resume.py`(제출 건 다시 열기)는 바꾸지 않았습니다.
- 수동 시나리오 도우미 `tests/run_p9_identity_scenarios.py`의 `identify`를 고쳤습니다.
  - 휴대폰 가운데 번호를 신청마다 다르게 쓰게 했습니다. 같은 가짜 신청자로 여러 신청을 만들던 p9·p19가 A3 뒤에 멈췄기 때문입니다.
  - 뒤 네 자리 5678은 그대로라 기대값은 바뀌지 않습니다.
- 팀장 전달 내용은 `B_담당_메모.md`에 있습니다(위 태스크 폴더).

## 7. 남은 위험과 기관 결정

- **데모 본인인증 위험(A3):**
  - 데모 본인인증은 아무 값이나 받습니다.
  - 그래서 누군가의 성명·생년월일·휴대폰 번호를 아는 사람은 그 사람의 작성 중인 신청이나 마이페이지를 열 수 있습니다. 그 기기가 마지막 소유자가 되므로 본인 기기는 403이 됩니다.
  - 운영 전에 인증기관 연계정보(CI)로 같은 사람을 찾게 바꾸고, '새 소유자 토큰으로 바꾼다'는 규칙은 그대로 둡니다([08](08-limitations-and-decisions.md), D11).
- **D17(A4):**
  - 기관 결정 목록에서 "접수 기간 안에 신청자가 스스로 고치는 것까지 열지"는 아직 정해지지 않았습니다.
  - 이 기능은 12-17에 만들었고, 신청 기간을 켜면 함께 열립니다([12](12-institution-decisions.md), [21](21-institution-decision-request.md)).
  - 기관이 열지 않기로 하면 §4처럼 닫습니다.

## 8. 시험과 확인

- 새 백엔드 시험 2개를 CI 필수 목록에 넣었습니다: `test_intake_resubmission.py`(13개), `test_identity_resume.py`(6개).
- 신청자 화면 시험은 `node --test` 143개가 통과했습니다. A1 완료 안내를 없애며 그 시험 3개(`form-progress.test.ts`)도 지웠습니다.
- #79·#80과 병합 뒤 main(`1fe57ea`)에서 통합 CI 8개가 모두 통과했습니다(두 앱 전체 pytest 포함).
- Windows 11에서도 백엔드 전체를 돌렸습니다. 실패 목록은 main과 같았습니다. `fcntl` 등 Windows에서만 나는 실패이고, 새로 깨진 것은 없습니다.
- 수동 시나리오:
  - p9·p19는 도우미를 고친 뒤 main과 결과가 같습니다.
  - p15·p16·p18·p20도 main과 같습니다.
- 브라우저 확인(가짜 정보만):
  - A1~A5 각 화면
  - 마이페이지 다시 올리기 → DB에 새 서류 한 건만 남고 revision이 올라감(375px 포함)
  - 창 두 개로 이어 쓰기, 앞 창 403 안내, '다시 본인 확인'
- 하지 않은 것: 담당자 화면에서 다시 올린 서류와 판정을 눈으로 확인하지는 않았습니다. 담당자 비밀번호를 입력하지 않았기 때문입니다(DB와 담당자 API 시험으로만 확인).
