# 온잇 기술 인수인계 안내

**전북청년허브센터와 취업지원패키지 서버를 연결하는 개발사는 [34. 서버 연동과 인수 검수표](34-youth-server-integration.md)부터 확인하세요.** 2026년 12월 18일 구현 기준의 화면 경로, 인증 한계, 배포 설정, 데이터 복구 절차를 담았습니다.

두배적금을 포함한 전체 서비스 구성은 [30. Linux 설치·실행](30-linux-install-and-run.md), 개발 환경 재현은 [06. 실행과 검증](06-run-and-verify.md)을 참고하세요. 날짜가 적힌 감사 결과는 해당 시점의 기록입니다.

최신 PDF 안전성 경계: [22 비초본 글자층 PDF 감사](22-nonresident-pdf-safety.md). 정상 글자층 PDF도 임시 원본 검토 대상이며, 과거 근로·소득·가구 이력의 미확인 표시를 포함합니다.

최신 기능 추가(2026-12-15~16): [29 담당자 화면 추가 개발 — 묶음 B](29-officer-bundle-b.md). 보완 요청(기본 꺼짐)·신청서 입력 내용·판독 방식·엑셀 저장과 아직 기관이 정하지 않은 항목을 모았습니다.

최신 기능 추가(2026-12-16~17): [31 신청자 화면 추가 개발 — 묶음 A](31-applicant-bundle-a.md). 서식 자동 넘김 없앰·동의 즉시 저장·문답형 자가진단·신청 기간 안 서류 다시 올리기·같은 사람 신청 이어 쓰기와 남은 본인 확인 위험을 모았습니다.

최신 기능 추가(2026-12-17): [32 담당자 화면 적립금 미납자 명단 — B4](32-officer-arrears-list.md). 참여자 명부와 은행 입금 내역 파일(엑셀·CSV)을 대조해 미납·금액 차이·확인 필요를 가리고 엑셀로 꺼냅니다(저장하지 않음, 사진·PDF는 개발 중).

이 폴더는 온잇 팀이 개발한 **전북 청년정책 신청서류 검토 시스템**(OCR·Document AI, 신청자·담당자 시스템)을 이어받는
개발자를 위한 시작점입니다. 코드를 처음 보는 사람이 이 안내만 따라가면 저장소 구조를 이해하고, 합성 데이터로 실행·검증하고,
안전장치가 왜 있는지 알고, 문제가 생겼을 때 어디를 봐야 하는지 찾을 수 있게 하는 것이 목표입니다.

이 시스템은 학교 캡스톤디자인 과제의 결과물입니다. 운영 배포·운영 DB·실서류 정확도 보정은 이 인수인계 범위가 아닙니다
([남은 제한](08-limitations-and-decisions.md)).

최신 서비스 흐름 감사는 [24 서비스 전체 흐름 감사](24-service-completeness-audit.md), 이전 동기화 당시 기술 확인은 [23 최종 안정화](23-final-review-sync.md), 기관 회신은 [21 결정 요청서](21-institution-decision-request.md)를 확인하세요.

## 0. 지금 상태 (2026-12-02)

이 절은 통합 당시의 기록입니다. 허브센터와 취업패키지의 이후 변경은 [34번 문서](34-youth-server-integration.md)를 우선합니다.

| 표시 | 상태 |
|---|---|
| `TECHNICAL_HANDOFF_READY` | 이 저장소 하나만 받은 새 개발자 환경에서 설치·모델·실행·업로드·실제 ONNX 판독·회귀를 독립 재현했다([06](06-run-and-verify.md), 근거 [09](09-delivery-and-receipt.md)) |
| `RIGHTS_REVIEW_PENDING` | 프로젝트 라이선스, PyMuPDF(AGPL) 방침, 모델 가중치 라이선스가 미확정. 현재 main 작업 트리에서는 기관 서식·로고(R6)·youth 캡처(R9) 원본을 제외하고 합성 대체본을 쓴다. 과거 공개 참조에는 원본이 남아 있으며 기관 권리 확인 후 제공 여부를 정한다([10](10-rights-and-licences.md), [12](12-institution-decisions.md)) |
| `DELIVERY_PENDING` | 기관에 자료를 실제로 건네지 않았다(R1–R12 모두 미수령) |

운영 배포·운영 DB는 이 결과물에 없습니다. 주민등록초본 자동 적합은 임시 기술 조치로 보류 중입니다(D10, [04 S8](04-safety-and-invariants.md)).

## 1. 먼저 읽을 순서 (약 1시간)

| 순서 | 문서 | 알게 되는 것 |
|---|---|---|
| 1 | 이 문서 | 저장소 구조, 기준 버전, 문서 지도 |
| 2 | [01 저장소와 아키텍처](01-repositories-and-architecture.md) | 무엇을 실행하는지, 업로드 한 건이 어떤 과정을 거치는지, 데이터가 어디 저장되는지 |
| 3 | [02 OCR과 Document AI](02-ocr-and-document-ai.md) | 판독 계층, OCR 모델과 해시, 서류별 추출·검증 |
| 4 | [03 두 사업의 판정 정책](03-program-policies.md) | 두배적금과 취업지원패키지(youth)가 어떻게 다른지 |
| 5 | [04 안전장치와 설계 불변식](04-safety-and-invariants.md) | 왜 '확인필요'가 나오는지, 고칠 때 깨면 안 되는 규칙 |
| 6 | [05 API·권한·CAS·무결성](05-api-auth-and-integrity.md) | 접근 통제, 담당자 결정 충돌 방지, 파일·DB 쓰기 순서 |
| 7 | [06 실행과 검증](06-run-and-verify.md) | 설치, 모델 내려받기·해시 확인, 합성 데모, 전체 회귀 |
| Linux | [30 Linux에서 설치·실행](30-linux-install-and-run.md) | Ubuntu에서 준비물·설치·시험·실행, Linux에서 확인한 범위, 서버로 계속 띄울 때 알아 둘 것 |
| 8 | [07 진단과 복구](07-diagnostics-and-recovery.md) | 상태 확인, 사유 코드 사전, 강제 종료 뒤 복구 |
| 9 | [08 남은 제한과 정책 결정](08-limitations-and-decisions.md) | 시스템이 보증하지 않는 것, 결정이 필요한 것 |
| 10 | [09 전달 자료와 수령 체크리스트](09-delivery-and-receipt.md) | 무엇을 어디서 받는지, 무엇이 아직 없는지(R1–R12) |
| 11 | [10 라이선스와 전달 권리](10-rights-and-licences.md) | 프로젝트·의존성·모델·서식의 이용 조건과 미확정 사항 |
| 12 | [11 코드·폴더 지도](11-code-and-folder-map.md) | 무엇이 현재 코드·시험·보존본·생성물·기록인지 |
| 13 | [12 기관 결정 체크리스트](12-institution-decisions.md) | 기관이 정해야 할 판정·운영·권리·전달 항목 |
| 참고 | [verification/](verification/README.md) | 합성 검증 말뭉치 생성기·실제 OCR 실행기(재현용) |
| 최신 감사 | [24 서비스 전체 흐름 감사](24-service-completeness-audit.md) | 실제 신청·담당자 검토, 삭제 버전 조건, 오류 복구와 검증 범위 |
| 최신 기능 | [29 담당자 화면 추가 개발(묶음 B)](29-officer-bundle-b.md) | 12-15~16에 더한 보완 요청·신청서 입력 내용·판독 방식·엑셀 저장, 켜고 바꾸는 법, 기관 결정 대기 |
| 최신 기능 | [31 신청자 화면 추가 개발(묶음 A)](31-applicant-bundle-a.md) | 12-16~17에 고친 서식 작성·동의 저장·자가진단과 더한 신청 기간 안 다시 올리기·같은 사람 이어 쓰기, B와의 경계, 남은 위험 |
| 최신 기능 | [32 적립금 미납자 명단(B4)](32-officer-arrears-list.md) | 12-17에 더한 담당자 '적립금 납입 확인': 명부·입금 내역 파일 대조 규칙, 꺼낼 열, 저장하지 않는 설계, 기관 결정 D19 |

## 2. 저장소 구조 (2026-11-30 통합)

이 저장소(`26-2-capstone`) 하나에 실행 코드가 모두 있습니다. 다른 저장소를 받지 않습니다.

| 경로 | 역할 | 실행하는가 |
|---|---|---|
| `apps/savings-officer/` | 두배적금 **공용 백엔드**(신청자·담당자 API, OCR·Document AI) + 담당자 화면 | 예 — API 8000, 담당자 화면 5174 (`scripts/run-savings.sh`) |
| `apps/savings-applicant/` | 두배적금 신청자 화면. 안의 `demo/backend`는 분리 당시의 **보존 사본**(실행 금지) | 화면만 — 5173 (officer API에 연결) |
| `apps/youth/` | 취업지원패키지·범용 청년사업의 **독립** 백엔드 + 신청자·담당자 화면 | 예 — API 8010, 화면 5183 (`scripts/run-youth.sh`) |
| `scripts/` | 설치·모델·실행·회귀·출처 검사 | — |
| `handoff/` | 이 인수인계 허브, 검증 말뭉치 생성기·실행기 | — |
| `legacy/capstone-pre-split/` | 분리 전(2026-11 초) 코드·문서 보관본 | **아니오** — 최신 판독·안전장치가 없음 |

`apps/`의 세 앱은 원본 저장소(GitHub `zohijin-k/26-2-savings-officer`, `-savings-applicant`, `-youth`)의 검증된 main을 가져온 것입니다.
권리가 확인되지 않은 파일(R6 기관 서식 PDF·HWP 원본·로고, R9 youth 작업 기록 화면 캡처)만 빼고 가져왔고, 서식 PDF·로고는 합성 대체본입니다.
원본 SHA·트리와 뺀 파일 목록은 [apps/SOURCES.json](../apps/SOURCES.json), `python3 scripts/check_sources.py`가 확인합니다. 원본 저장소와 그 PR 이력은 그대로 남아 있습니다.

officer와 youth는 **공통 OCR 기술**(PDF 판독 경계, PP-OCRv5 ONNX 판독, 초본 구조 추출, 판독 실행 격리, 업로드 복구 저널, 초본 자동 PASS 보류)을
바이트 단위로 똑같이 갖고, 사업별 Document AI 판정 규칙은 따로 갖습니다. 공통 부분은 manifest로 지켜집니다
([02 §4](02-ocr-and-document-ai.md#4-공통-ocr-일치-검사-manifest)).

## 3. 기준 버전 (이 문서를 쓴 시점의 main)

앱 원본 SHA는 통합 시점의 출처이며, 공통 OCR manifest는 현재 코드의 값입니다. 이후 검증 버전·변경 범위는 [17 최종 회귀 감사](17-final-regression-audit.md)와 [18 필수 증빙 안전성 감사](18-required-evidence-safety.md)에 별도로 기록합니다.

| 항목 | 값 |
|---|---|
| `apps/savings-officer` ← 26-2-savings-officer | `39bdb38ed08f13b35393a18f9a822dc9c84e3ae2` (main after PR #65 (D10 초본 auto-PASS hold)) |
| `apps/savings-applicant` ← 26-2-savings-applicant | `a4fb1c59a9bcd321744e285111f1014e3b01088c` (main after PR #28 (unchanged in this integration)) |
| `apps/youth` ← 26-2-youth | `7ddf281a4f5b03443dc1f96ddf5011133a1f956c` (main after PR #62 (D10 초본 auto-PASS hold)) |
| 공통 OCR manifest (두 앱 같은 파일) | sha256 `e8f1aa3d89b14c1bba32ca739c1ce98f575fd6ab3c1999cf6d295bdb58753328` |
| OCR 모델 `det.onnx` | `4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae` |
| OCR 모델 `rec.onnx` | `cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b` |
| OCR 사전 `korean_dict.txt` | `a88071c68c01707489baa79ebe0405b7beb5cca229f4fc94cc3ef992328802d7` |
| 통합 전 capstone | `82c774d` — 브랜치 `history` (옛 `preserve/capstone-pre-monorepo-20261130`, 동일 SHA) |
| 검증 환경 | CPython 3.14.6 / macOS 26.6.2 / arm64, Node 26.13.1 / npm 11.20.0 (Linux 확인 범위: [30](30-linux-install-and-run.md)) |
| 최신 서비스 감사 전체 pytest (2026-12-02) | officer **5848 passed / 2 skipped**, youth **4526 passed / 2 skipped**. 프런트363개·타입·build·lint, 실제 ONNX/API, 독립 UI·두 탭 삭제 충돌 재검수 통과. [24](24-service-completeness-audit.md)·[공개 결과](verification/service-audit-20261201/results.json) |
| 이전 전체 pytest (own 모델·합성 글꼴 있음, 2026-12-01 동기화 당시) | `savings-officer` **5836 passed / 2 skipped**, `youth` **4516 passed / 2 skipped**, 실패 0. skip은 각 앱에 없는 기능. 최종 코드·범위·증거는 [23](23-final-review-sync.md), 이전 회귀·개선 기록은 [17](17-final-regression-audit.md)·[16](16-field-quality-improvements.md) |

모델 해시는 네 곳이 같아야 합니다: 각 앱 `engine_v2/tools/fetch_own_models.py`의 `ASSETS`, 각 앱 manifest의 `models`, `apps/SOURCES.json`,
내려받은 파일(`scripts/verify-models.sh`).

## 4. 처음 하루에 할 일

1. `scripts/setup.sh` → `scripts/fetch-models.sh` → `scripts/verify-models.sh` ([06 §1~2](06-run-and-verify.md), Linux는 [30](30-linux-install-and-run.md)).
2. `python3 scripts/check_sources.py`가 `SOURCES_OK`(출처·공통 OCR 일치·모델 고정값)를 내는지 본다.
3. `scripts/test-all.sh --onnx`(CI 필수 시험·프런트·실제 ONNX) → [06 §4](06-run-and-verify.md#4-회귀-시험).
4. `scripts/run-savings.sh`·`scripts/run-youth.sh`로 띄우고 `apps/savings-officer/.venv/bin/python scripts/e2e_smoke.py`, 이어서 화면에서 신청 한 건을 따라 한다 → [06 §3](06-run-and-verify.md#3-합성-데이터로-실행).
5. [04 안전장치](04-safety-and-invariants.md)의 표를 읽고, 고칠 일이 생기면 해당 행의 spec과 시험부터 본다. 기관 결정 대기 항목은 [12](12-institution-decisions.md).

## 5. 자주 나오는 말

| 말 | 뜻 |
|---|---|
| 초본 | 주민등록표 초본(주소 이력이 있는 서류). 두 사업의 핵심 자동 판독 서류 |
| PASS / FAIL / NEEDS_REVIEW | 서류 판정: 적합 / 부적합 / 담당자 확인필요. 신청자에게는 그대로 보이지 않는다(두배적금: `UPLOADED`·`REUPLOAD_REQUIRED`) |
| 글자층 PDF / 스캔 PDF | 글자를 텍스트로 가진 PDF / 글자가 그림뿐인 PDF(OCR로 읽음) |
| 대체 사유(`fallback_reason`) | 판독 경로·안전장치가 남기는 코드. 담당자 화면 전용 ([07 §3](07-diagnostics-and-recovery.md#3-대체-사유-코드-사전)) |
| 공통 OCR / manifest | officer·youth가 똑같이 가져야 하는 판독 코드와 그 블록 해시 목록 |
| 스캔 안전장치 Phase 1 / Phase 2 | 스캔 초본 자동 PASS 금지(지금) / 독립 실서류 표본으로 조건을 충족하면 다시 허용(결정 사항 D1) |
| RC | 11-29에 고정한 기술 기준선(release candidate). 태그는 만들지 않았다 |
| P1–P19, P20 | youth 정책표(phase7)의 행 번호 — officer에만 있던 판정 변경을 youth에 들일지 묻는 항목 |
| O13·Y8·… (통합 전 capstone README §12) | 11-23 README 정리 작업의 내부 미결 항목 번호. 정의는 공개 저장소에 없다(전달 자료 R8 — 전달 불가) |
| 두배적금 / 취업지원패키지 / 범용 사업 | officer가 맡는 사업 / youth가 맡는 사업 / youth에서 담당자가 공고문으로 만드는 사업 |

## 6. 문서가 어디에 있는가

- **이 허브(`handoff/`)**: 앱을 가로지르는 개요·색인·절차.
- **각 앱의 `.trellis/spec/backend/*.md`**(`apps/*/`): 안전장치·판독 경계·실행 격리·복구 저널 등의 상세 설계와 '왜'(실측 근거 포함).
  이름은 AI 도우미용 폴더지만 사람이 읽는 설계 문서입니다. 공통 OCR 관련 spec은 `apps/savings-officer`·`apps/youth`에 같은 내용으로 있습니다.
- **코드 주석·docstring**: 각 안전장치의 동작·도입 결함·불변식·관련 시험. 주석의 'capstone handoff/0N'은 이 폴더를 가리킵니다.
- **각 앱 README·`docs/`**: 원본 저장소 시절의 그 앱 안내(맨 위에 통합 안내를 붙였다). 설치·실행은 루트 README·`scripts/`가 기준입니다.
- 이전 비공개 검증 증거의 범위는 [09](09-delivery-and-receipt.md)에 있습니다. 이후 검토를 마친 합성 입력·고정 정답·최초 결과·실서버·브라우저 기록은 `verification/interview-safety-20261130/`·`verification/policy-final-20261201/`에도 보존합니다([19](19-final-policy-audit.md)).

## 7. 최신 품질 평가와 공개 자료 감사

[13 최종 품질 평가](13-final-quality-evaluation.md)는 새 합성 평가셋의 정답·분모·자동 처리율, 실제 실행 범위와 남은 한계를 함께 기록합니다.
[14 공개 자료 감사](14-public-materials-audit.md)는 PR #44·보존 브랜치·원본·확인 가능한 포크의 R6·R9를 파일별로 추적합니다.
현재 개발 기준은 통합 capstone main이며, 위 §3의 원본 SHA는 출처를 고정한 값입니다.

필드별 오류 원인·정상 문서 정확도·보조 효율의 한계: [15 필드 전수 분석](15-field-error-analysis.md).

후속 개선과 별도 독립 표본·담당자 화면 검증: [16 필드 품질 개선](16-field-quality-improvements.md).

최종 회귀 체계·과거 실패 16개 분류·미확인 보조값 후속 사용 감사: [17 최종 회귀 감사](17-final-regression-audit.md).

최신 기술 기준선·사업 정책 충돌·기관 결정 질문·독립 평가와 전달 범위는 [19 최종 정책 감사](19-final-policy-audit.md)를 먼저 확인하세요. [18 필수 증빙 안전성](18-required-evidence-safety.md)은 이전 수정의 원본 근거입니다. 기존 표의 11-30 수치는 당시 결과이며 최신 실행은 19의 증거 폴더 `RESULTS.json`을 확인합니다.

2026-12-01 동기화 당시 담당자 UX·전체 회귀 기준: [23 최종 안정화](23-final-review-sync.md). 이후 감사 범위와 최종 검증 확정 상태: [24 서비스 전체 흐름 감사](24-service-completeness-audit.md).

최신 네 저장소 동기화·파일 동일성·PR/CI·보존 브랜치와 전달 기준선: [25 최종 재동기화 인수인계](25-final-resync-handoff.md). 이전23·24의 검증 범위는 당시 기록으로 유지합니다.

현재 main/history 구분과 비공개 실험 이력 복원: [26 브랜치 정리·보존](26-branch-history-preservation.md).

기존 제출 오류 안내와 성능 자료: [27 최종 평가](27-final-submission-guidance-and-performance.md). 기존 회귀와 대화 독립 합성 평가를 분리하며 실제 발급 서류·GPU·업무시간 근거로 일반화하지 않습니다.

최신 원인 추적과 사유 품질: [28 Document AI 독립 평가](28-document-cause-quality-and-independent-evaluation.md). 원래 12건/62건 회귀와 새 독립 24건, 엄격 분모와 미지원 필드, OCR/API 자원과 독립 리뷰를 분리합니다.

담당자 화면 추가 개발(2026-12-15~16, 묶음 B): [29 묶음 B](29-officer-bundle-b.md). 보완 요청·신청서 입력 내용·판독 방식·엑셀 저장의 코드 위치와 API·DB 변경, 신청자 쪽(묶음 A)과의 경계, 기관 결정 D17·D18을 다룹니다.

신청자 화면 추가 개발(2026-12-16~17, 묶음 A): [31 묶음 A](31-applicant-bundle-a.md). 바뀐 동작과 코드 위치, 제출 뒤 잠금의 예외(신청 기간 안 다시 올리기), 데모 본인인증으로 다른 기기에서 신청을 여는 위험을 다룹니다.

담당자 화면 적립금 미납자 명단(2026-12-17, B4): [32 B4](32-officer-arrears-list.md). 대조 규칙과 코드 위치, 작업 프로세스에서 여는 파일 읽기, 꺼내는 열과 P4 허용 목록, 합성 파일 기대 결과, 기관 결정 D19와 사진·PDF 다음 단계를 다룹니다.
