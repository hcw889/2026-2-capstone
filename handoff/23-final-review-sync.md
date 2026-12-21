# 23 최종 안정화·네 저장소 동기화·기술 인수인계

> 이 문서는 당시 기준선 기록입니다. 2026-12-02 후속 브랜치 정리에서 preserve 참조를 같은 SHA의 history로 통합했습니다. 현재 브랜치 구성·비공개 복원 기준은 [26번 안내](26-branch-history-preservation.md)를 따릅니다.

[← START HERE](README.md)

문서 버전 **2026-12-01 / v2**. 개발팀은 **온잇(ON:IT)**이며 서비스명이 아닙니다.
공식 최신 개발 기준은 `26-2-capstone/main`입니다. 앱 구현의 고정 출처는 `3e1e5f8144bc2f8443dd57d0824a42c9e7b4b088`이며,
이 최종 문서 commit은 루트 문서·검증 도구만 바꿉니다. 앱 트리·공통 OCR·모델은 같은 구현 기준입니다.

## 확인한 결함과 수정

범용 youth 담당자 화면에서 API의 성명·생년월일·응시일·발급일 등 추출값이 보이지 않던 결함을 실제 브라우저에서 재현했습니다.
서류의 ‘자세히’에 항목별 보조값·미확인 경고·해당 원본 선택을 추가했습니다.
`fieldDisplay`·`ocrFieldCaution`·`sourceReviewStatus`를 재사용하며 검토 지문·CAS·선정 조건·판독 정책을 바꾸지 않았습니다.
과거 미확인 PASS를 현재 확정으로 보이지 않게 하고 독립적인 FAIL은 유지합니다.
두배적금 화면 포트는 환경변수로 바꿀 수 있어 기존 5173 서버를 보존하며 공식 실행 절차를 확인했습니다(API는 8000).

독립 저장소 시험에서 Monorepo 상위 n08 fixture를 찾지 못한 문제는 두 앱 안에 같은 SHA의 합성 PDF를 포함해 수정했습니다.
폴더 이름에 따른 시험 사업 선택도 각 앱의 사업으로 명시했습니다. 수정 전 1 failed/74 passed로 재현했고, 수정 후 각 18개 시험과 전체 회귀가 통과했습니다.
이 수정은 시험·합성 입력·설계 문서에 한정되며 실행 정책은 같습니다.

## 네 저장소와 코드 동일성

| 저장소 | 동기화 전 원격 main | 동기화 후 원격 main | PR·검증 |
|---|---|---|---|
| `26-2-capstone` | `4531bc5d45c58366c31ae8e4078f995e87af4b35` | 구현 기준 `3e1e5f8144bc2f8443dd57d0824a42c9e7b4b088` (최종 문서 main은 이 문서를 담은 commit) | [UX #55](https://github.com/zohijin-k/26-2-capstone/pull/55), [fixture #56](https://github.com/zohijin-k/26-2-capstone/pull/56), PR/main CI 모두 통과 |
| `26-2-savings-officer` | `d539e1523ec08b4fd19dfb7e03396a1ef78d2c96` | `58c4574d442b74fd75beafcf593e84f4f11a60fb` | PR #67 · main CI 통과 |
| `26-2-savings-applicant` | `0f8f548f9bcfa639fe0acf48eeb77a25ccc6be25` | `bf212773e6868ff8e844ce63256e803f345a305e` | PR #30 · main CI 통과 |
| `26-2-youth` | `b9a0b90c46347dff90e8f64121a506fccda91e36` | `f93d2e4d9516742c08a30760dfc5f653e42cb4c1` | PR #64 · main CI 통과 |

세 원본의 동기화 전 main은 각각 원격 `preserve/pre-final-sync-20261201`에 보존하고 SHA를 확인한 뒤 변경했습니다.
각 main은 원래 이력 위의 일반 commit/merge입니다. force push·이력 재작성·태그 변경은 없습니다.
README 경로 안내를 제외한 **3,541개 추적 파일의 모드·바이트**가 capstone 앱과 같습니다.
추가 호환 파일은 각 `MONOREPO_SNAPSHOT.json`과 applicant의 새 CI workflow뿐입니다.
개별 저장소는 최신 코드 스냅샷·분리 개발 이력 참조용이며 전체 설치·공통 검증·공식 개발은 capstone입니다.

[파일 동일성](verification/final-sync-20261201/snapshot-equality-committed.json), [세 PR·main CI](verification/final-sync-20261201/snapshot-results.json),
[보존 SHA](verification/final-sync-20261201/preservation.json), [파일별 출처·SHA-256](verification/final-sync-20261201/source-files.json).
`apps/SOURCES.json`의 예전 원본 SHA는 통합 출처를 고정한 값이며 동기화 후 main SHA로 덮어쓰지 않습니다.

## 실제 검증

| 확인 | 결과 |
|---|---|
| Monorepo와 개별 officer 전체 pytest | 각각 **5,836 passed / 2 skipped** |
| Monorepo와 개별 youth 전체 pytest | 각각 **4,516 passed / 2 skipped** |
| 새 단일 clone 전체 pytest | officer **5,836 / 2 skipped**, youth **4,516 / 2 skipped**, 실패 0 |
| 공식 `test-all.sh --onnx` | 새 clone에서도 9/9 PASS |
| Node·프런트 | officer 79, youth 155, applicant 106; 형식·빌드·lint 통과 |
| 실제 브라우저 | 360·768·1440px: 두 사업 담당자·범용 담당자·신청자, PDF.js 원본 바이트 대조, 미확인 보조값, 원본 선택, 가로 넘침 없음 |
| 검토 동작 | 실제 과거 판정 경고·문서 전환 시 메모 유지·GET 404 안내와 재조회 경계 확인 |
| 실제 API·SQLite·ONNX | 합성 업로드, 초본/비초본 자동 PASS 제한, 확정 신원 불일치 FAIL, 교체 후 이전 원본 무효화, 신청자 내부 사유 차단, 익명/타 신청자 원본 접근 거부 |
| 새 개발자 경로 | GitHub capstone 하나만 clone, 실제 잠금 설치·모델·글꼴 핀·두 API·세 화면·전체 회귀·원본·서버 종료 확인 |

전체 pytest의 skip은 각 백엔드에 없는 기능 두 분기입니다. 실제 ONNX 합성 글꼴 시험은 고정 SHA/OFL 파일을 준비해 실행했습니다.
격리·자원 한도·Fixture 기본 비활성·종류/쪽/잘림/글자층·면접일·주소이력·사업별 정책·Review CAS·소유권·도착 순서·제출 불변·복구 저널의 회귀를 포함합니다.
새 제품 P0/P1은 확인되지 않았습니다. 시험 fixture 누락, 처음 잘못 맞춘 합성 이름, 종료 직후 TIME_WAIT, 디스크 보호 중단은 제품 판정 결함과 구분해 기록했습니다.

기본 전체 시험의 시작 20GiB/중단 6GiB는 그대로입니다. 제한된 디스크에서는 [보호 실행기](../scripts/bounded_full_pytest.py)가 통과 tmp_path를 즉시 정리하고,
시작 6.5GiB/중단 6GiB를 1초마다 감시합니다. 실제 하한 중단과 최종 전체 통과를 모두 검증했으며 ENOSPC는 발생하지 않았습니다.
같은 잠금으로 중복 실행을 막고 자체 임시 폴더만 지우며 로그는 남깁니다. 이전 검증 자료는 지우지 않습니다.

Python 3.14.6 / Node 26.13.1 / npm 11.20.0 / Chromium 159.0.8154.6에서 검증했습니다.
공통 OCR manifest SHA-256 `e8f1aa3d89b14c1bba32ca739c1ce98f575fd6ab3c1999cf6d295bdb58753328`와 모델 세 파일의 핀은 [검증 요약](verification/final-sync-20261201/results.json)에 있습니다.
합성 검증은 실제 행정 서류 정확도·위변조 판별·담당자 업무 시간/업무량의 실측 결과가 아닙니다.

## 브랜치와 증거 보존

원격 브랜치는 **104 → 106**개입니다(capstone 28, officer 36, applicant 12, youth 30).
필요한 보존 브랜치 3개를 추가했고, 기존 안전 임시 브랜치 1개와 이번 작업의 병합된 임시 브랜치를 SHA 재확인 뒤 정리했습니다.
권리 미확정 원본을 포함하는 88개와 검증/작업 참조·고유 이력이 있는 브랜치는 보존했습니다. 브랜치 수 최소화가 목적이 아닙니다.
원본 로컬 네 저장소의 작업 트리·stash·태그·분리 개발 이력은 유지했습니다. 최신 검증 작업은 새 격리 clone에서 수행했습니다.

원본 로그·전후 화면·합성 API/DB 스냅샷·브랜치 전수 목록·소스 manifest는 비공개 작업 증거 묶음에 있습니다.
중복 실행 환경을 정리하면서 과거 새 검증 clone의 런타임과 생성 입력은 파일별 SHA를 대조한 압축본으로 보존했습니다.
코드·모델 재현 명령은 루트 README와 [06](06-run-and-verify.md)에, 비공개 전달 목록은 [09](09-delivery-and-receipt.md)에 있습니다.

## 기술 준비와 실제 전달

현재 상태는 **TECHNICAL_HANDOFF_READY / RIGHTS_REVIEW_PENDING / DELIVERY_PENDING**입니다.
실제 기관 수령 확인 기록은 없습니다. 운영 배포·운영 DB 작업·자동 최종 심사를 완료했다고 표시하지 않습니다.
R6/R9 원본은 현재 앱 스냅샷에 새로 넣지 않았으며 과거 공개 이력·보존 브랜치·[capstone #44](https://github.com/zohijin-k/26-2-capstone/pull/44)·포크는 별도 권리 결정 대상입니다.
[14](14-public-materials-audit.md)의 11-30 목록은 당시 공개 범위이며 브랜치 삭제로 해결된 것으로 바꾸지 않습니다.
R8 전달 불가, 프로젝트/PyMuPDF/모델 라이선스, 실서류 성능 미검증, 자동 PASS 제한, 담당자 업무량 미측정,
youth 주소이력 요건 등 기관 정책 확인은 [08](08-limitations-and-decisions.md)·[10](10-rights-and-licences.md)·[12](12-institution-decisions.md)·[21](21-institution-decision-request.md)에 남깁니다.
기능 개발을 더 반복하지 않고 권리 결정·자료 전달·수령 확인 단계로 넘깁니다.
