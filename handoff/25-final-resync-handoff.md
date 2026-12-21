# 25 최종 재동기화·GitHub 인수인계 기준선

> 이 문서는 당시 기준선 기록입니다. 2026-12-02 후속 브랜치 정리에서 preserve 참조를 같은 SHA의 history로 통합했습니다. 현재 브랜치 구성·비공개 복원 기준은 [26번 안내](26-branch-history-preservation.md)를 따릅니다.

[← START HERE](README.md)

개발팀 온잇(ON:IT), 기준일 2026-12-02 KST. 기관 전달 소스는 **capstone/main**입니다.
세 분리 저장소는 최신 앱 스냅샷과 분리 개발 이력을 보존합니다. 최종 전달 대상은 청년허브센터이며
수령 확인 전까지 `DELIVERY_PENDING`, 권리 결정은 `RIGHTS_REVIEW_PENDING`입니다.

## 1. 변경 범위와 네 저장소 기준선

이전 동기화 `7f283c67a8d4877de88c4fc55dda7267c19116ab` → 원격에서 직접 확인한 `a3e3ead33d8e53eb216928015c21b3e57f56dd23` 차이만 반영했습니다.
이는 [PR #58](https://github.com/zohijin-k/26-2-capstone/pull/58)에 포함된 변경이며,
작업 시작 시 #58 뒤 새 코드 커밋은 없었습니다. 세 분리 저장소 main도 이전 동기화 이후 고유 변경이 없었습니다.
이번 capstone 문서 PR은 앱·모델·의존성을 바꾸지 않습니다. 문서 병합 뒤 최종 main SHA는 해당 PR의 merge commit으로 확정합니다.

| 저장소 | 검증된 최신 코드/스냅샷 main SHA | PR·CI | README 외 일치 파일 |
|---|---|---|---:|
| `26-2-capstone` | `a3e3ead33d8e53eb216928015c21b3e57f56dd23` (코드 기준; 이 문서 병합 뒤에도 앱 트리 동일) | [#58](https://github.com/zohijin-k/26-2-capstone/pull/58) / [코드 main CI](https://github.com/zohijin-k/26-2-capstone/actions/runs/46681025433) | 전체 앱 소스 |
| `26-2-savings-officer` | `05bed427b9beb46a23c4c8d77ffb5405c7736157` | PR #68 / main CI | 1,203 |
| `26-2-savings-applicant` | `cfa12e86c2f9b220251754c3445d8f8218fb3bf4` | PR #31 / main CI | 842 |
| `26-2-youth` | `f6b971600b82bf6366a37619436a182aeab9c2c0` | PR #65 / main CI | 1,510 |

| 앱 | 앱 변경 파일 | 수정 / 추가 / 삭제 | 실행 / 시험 / 문서 / 설정 |
|---|---:|---|---|
| savings-officer | 29 | 26 / 3 / 0 | 10 / 14 / 4 / 1 |
| savings-applicant | 11 | 7 / 4 / 0 | 8 / 2 / 1 / 0 |
| youth | 47 | 40 / 7 / 0 | 21 / 20 / 5 / 1 |

실제 수정은 문서 버전과 인용된 If-Match 삭제 조건, 응답 유실 후 ID·버전 재조회, Retry-After 안내,
미확인 과거 OCR·종합의견·범용 기준 표시, 게시 준비·서식5 선택·제공자 투영 및 좁은 날짜 화면과 관련 시험입니다.
변경하지 않은 파일은 그대로 두었고, 의존성 잠금·OCR 모델·공통 manifest는 변경하지 않았습니다.
역사적 통합 출처 `apps/SOURCES.json`은 현재 구현 SHA로 덮어쓰지 않았습니다.

## 2. 바이트·모드와 독립 경로

README를 제외한 **3,555개** 소스 파일의 바이트와 Git 실행 모드를 전부 대조했습니다.
모든 앱 실행 코드·시험·설정이 일치하며 R6/R9 알려진 원본 blob은 0개입니다.
각 독립 저장소의 실제 Python import도 그 저장소 경로에서 해석됨을 확인했습니다.
파일별 SHA-256·모드, 앱 Git tree·전체/정규화 SHA와 변경 분류는 [공개 결과](verification/resync-20261202/results.json)에 있습니다.

허용 차이는 독립 경로·출처를 안내하는 루트 README, MONOREPO_SNAPSHOT.json,
applicant의 기존 snapshot-ci.yml입니다. Monorepo 루트 scripts/handoff/교차 OCR 검사는 capstone에 두며 복사하지 않았습니다.
applicant의 보존 backend는 실행하지 않습니다. 기존 fixture 경로 적응도 유지했습니다.

## 3. 검증과 증거 재사용 범위

- 독립 필수 Python CI: officer **1201 passed / 2 skipped**,
  youth **1098 passed / 2 skipped**. 버전·권한·업로드 순서·삭제/교체·제출 불변성·CAS·복구·D10/D10-b·공통 OCR parity 포함.
- 독립 프런트: officer **81**, applicant **115**,
  youth **167** Node 시험 및 타입·lint·build 통과. 각 PR의 정확한 head와 병합 main CI도 성공했습니다.
- 새 capstone 소스 checkout에서 출처/모델/공통 OCR, 루트 13시험, 문서 링크와 실제 ONNX가 통과했습니다.
  공식 run-savings/run-youth로 두 API·세 UI를 실행하고 새 합성 DB로 실제 HTTP/SQLite/ONNX smoke를 통과한 뒤 해당 서버만 종료했습니다.
- 독립 저장소의 별도 API/새 합성 DB에서도 실제 smoke 통과. 두 경로 모두 문서 ID 실제 재사용,
  조건 누락428·옛 버전412·현재 원본 명시 확인 뒤 삭제200, 옛 원본404와 새 원본 SHA 일치를 확인했습니다.
- Monorepo 전체 pytest **5848/4526 passed(각2비해당skip)**와 실제 신청자·담당자·범용 UI/두 탭 CAS는
  [24번 감사](24-service-completeness-audit.md)의 **동일 앱 Git 트리** 증거를 재사용했습니다. 이전 로그의 SHA도 다시 확인했습니다.

불필요한 전체 재실행을 새 PASS로 세지 않습니다. 독립 전체 재실행 시도는 디스크 6.5GiB 시작 관문에서 실행 전에 거부됐습니다.
초기 로컬 CI는 임시 파일 누적을 방지하려고 중단했고 로그를 보존했습니다. 이후 통과 tmp_path 정리로 필수 회귀를 완료했습니다.
이는 제품 시험 실패와 구분합니다. 새 source checkout은 Git 객체 캐시를 공유하고 원격 main을 새로 fetch했으며,
Python/Node/모델/글꼴도 잠금이 같은 검증 캐시를 재사용했습니다. 로컬 새 의존성 설치 완료를 주장하지 않습니다.
CI의 새 설치와 이전 독립 GitHub 단일 clone 설치 증거를 함께 제공합니다. 다른 저장소의 앱 소스는 실행하지 않았습니다.

공통 OCR manifest SHA-256: `e8f1aa3d89b14c1bba32ca739c1ce98f575fd6ab3c1999cf6d295bdb58753328`.
det.onnx `4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae`, rec.onnx `cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b`,
사전 `a88071c68c01707489baa79ebe0405b7beb5cca229f4fc94cc3ef992328802d7`. 공식 `scripts/verify-models.sh`로 확인합니다.

## 4. 브랜치·태그와 역사 보존

시작 원격 브랜치 **107개**: capstone29 / officer36 / applicant12 / youth30.
기존 107개는 유지합니다. 이번 단기 동기화 브랜치 3개는 병합·고유 커밋0·main 조상·worktree 미사용·원격 SHA 재확인 뒤 정리했습니다.
이 문서의 단기 브랜치도 정확한 PR/main CI 성공 뒤 같은 관문으로 정리하며, 최종 집계와 삭제 직전 SHA는 비공개 FINAL.json에 기록합니다.
따라서 문서 작업 브랜치까지 정리한 기준선은 **107 → 107개**, 태그는 **11 → 11개**입니다.
태그 변경·force push·이력 재작성은 하지 않습니다.

초기 전수 분류: DELETE_CANDIDATE 4, KEEP_EVIDENCE 7, KEEP_MAIN 4, KEEP_PRESERVE 4, KEEP_RIGHTS_REVIEW 88.
기존 DELETE_CANDIDATE 4개도 이번에는 삭제하지 않습니다. 초기 107개 각각의 head SHA·PR·병합·고유 커밋·권리·보존 사유는
[브랜치 전수 목록](verification/resync-20261202/branch-audit.json)에 있습니다. `audit/service-completeness-20261201`과 다른 audit 브랜치는 증거로 남깁니다.

- `26-2-savings-officer`: `preserve/pre-final-sync-20261201` → `d539e1523ec08b4fd19dfb7e03396a1ef78d2c96`
- `26-2-savings-applicant`: `preserve/pre-final-sync-20261201` → `0f8f548f9bcfa639fe0acf48eeb77a25ccc6be25`
- `26-2-youth`: `preserve/pre-final-sync-20261201` → `b9a0b90c46347dff90e8f64121a506fccda91e36`
- `26-2-capstone`: `preserve/capstone-pre-monorepo-20261130` → `82c774d9d3e7678ccb5a648cc6d107bdcd3c6658`

preserve는 기존 원격 SHA와 과거 main 이력을 검증해 재사용했으며 새로 중복 생성하지 않았습니다.
각 preserve README blob도 역사적 상태 그대로입니다. 현재 브랜치 설명은 이 문서에서 제공합니다.
capstone #44·과거 공개 커밋·태그·포크는 권리 결정 없이 삭제하거나 변경하지 않습니다.
원본 repositories/의 HEAD·작업트리·stash·로컬/원격 캐시 ref·태그도 자동 pull/reset/prune 없이 보존합니다.

## 5. 기관 전달과 남은 결정

청년허브센터 전달 후보는 capstone/main, 세 스냅샷/개발 이력, 모델 핀·공통 manifest,
문서01–25·PR/CI·합성 검증 출처·권리 목록·[기관 결정 요청서21](21-institution-decision-request.md)입니다.
재현 명령은 [06](06-run-and-verify.md), 전달 범위·R1–R12 수령 체크는 [09](09-delivery-and-receipt.md)를 따릅니다.
최종 기술 기준선 뒤 새 기능 작업을 추가하지 않습니다.

미결: 프로젝트/PyMuPDF/모델·사전·글꼴 라이선스, R6/R9 및 #44 공개 이력,
기관 정책(D10·D10-b, youth 주소이력 등), 기관 GitHub 관리 계정과 전달·수령 확인.
R8은 전달 불가 상태입니다. 실제 서류 정확도·위변조 일반화 성능·담당자 업무량은 미측정이며
합성 대체 서식 문구 이해도·전체 접근성은 완료로 확장하지 않습니다.
실제 배포·운영 DB 작업과 기관 수령 처리를 하지 않았습니다.

`TECHNICAL_HANDOFF_READY` / `RIGHTS_REVIEW_PENDING` / `DELIVERY_PENDING`.
