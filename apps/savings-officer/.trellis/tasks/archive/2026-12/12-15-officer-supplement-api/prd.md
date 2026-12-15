# B1 보완 요청 백엔드 (PR-2)

부모 태스크 `12-15-officer-bundle-b`의 일부다. 요구는 부모 prd의 R1-1~R1-6, 결정은 D1·D2, 설계는 design §2-2~2-4·2-6~2-7, 묶음 A 계약은 부모의 `보완_계약.md`를 따른다.

## 요구사항
- Review에 보완 칸 5개를 둔다: `supplement_targets_json`, `supplement_requested_at`, `supplement_requested_role`, `supplement_submitted_at`, `supplement_history_json`. 기한은 기존 `supplement_deadline`을 쓴다.
- 사업 설정에 `supplement_trigger`(두배적금 officer, 취업패키지 submission)를 둔다. 기준 버전 보완 블록은 `{allowed, days, trigger, days_note}`다. 두배적금 기본값은 꺼짐이다.
- `POST /api/officer/applications/{id}/supplement-request`를 만든다. 오류 표는 design 2-4, 저장은 CAS다.
- 상세 `supplement`·`supplement_policy`, 목록 `supplement_state`·`supplement_deadline`을 싣는다. `_supplement_view`는 기준 버전을 본다.

## 완료 기준
- 꺼진 기준 버전에서는 409, 켠 새 버전에서는 200이고 revision +1이다.
- 시험으로 확인하는 응답: 428·409·403·400, 진행 중 409, 결정 뒤 409, 이력 보존
- 취업패키지 동작(P5)이 그대로다. 신청자 응답에는 새 값이 없다.

## 범위 밖
- 신청자 쪽(A4)과 화면(PR-3)
