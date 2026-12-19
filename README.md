# 전북 청년정책 신청서류 검토 시스템

**온잇(ON:IT) · 개발사 인수인계**

| 필요한 작업 | 먼저 볼 문서 |
|---|---|
| 허브센터·취업패키지를 서버에 연결하고 검수 | [서버 연동 인수인계와 검수표](handoff/34-youth-server-integration.md) |
| 두배적금 신청자·담당자 연결 및 전체 서비스 설치 | [Linux 서버 구성](handoff/30-linux-install-and-run.md) |
| 기관 협의, 자료 인수, 권한·라이선스 확인 | [전달·수령 체크리스트](handoff/09-delivery-and-receipt.md) · [기술 문서 색인](handoff/README.md) |

실행 소스는 이 저장소의 `apps/`에 모두 있습니다. **허브센터 사업 관리**(`/officer/programs`)와 **취업패키지 심사**(`/officer`)는 같은 youth 웹 빌드와 API를 사용합니다. 두배적금은 별도 백엔드를 사용합니다. 서버에는 Git에서 받은 소스를 기준으로 설치하고 OCR 모델, 승인된 서식과 인증 설정은 별도로 준비합니다.

전북대학교 캡스톤디자인 교과목에서 전북특별자치도청과 협력해 수행한 학생 팀 프로젝트입니다. 신청자의 서식 작성·서류 업로드와
담당자의 원본·판독 근거 검토를 OCR·Document AI와 명시적 규칙으로 연결합니다. 도청 공식 운영 시스템으로 배포되었거나 운영 승인을
받은 서비스가 아닙니다. 실제 행정 운영과 업무 시간 절감 효과는 검증하지 않았으며, 실서류에 대한 일반화 성능은 입증되지 않았습니다.
전달 대상은 전북청년허브센터와 서버 연동을 맡은 개발사입니다.

## 1. 폴더 구조

```
26-2-capstone/
├─ apps/                      공식 실행 코드 (2026-11-30 통합, 아래 '원본 개발 이력 및 보존용 저장소')
│  ├─ savings-officer/        두배적금 공용 백엔드(신청자·담당자 API, OCR·Document AI) + 담당자 화면
│  ├─ savings-applicant/      두배적금 신청자 화면 (안의 demo/backend는 분리 당시 보존 사본 — 실행 금지)
│  ├─ youth/                  허브센터·취업지원패키지 백엔드 + 신청자·담당자 화면
│  └─ SOURCES.json            각 앱의 원본 저장소·SHA·트리, 모델 해시, 공통 OCR manifest
├─ scripts/                   설치·모델·실행·회귀 시험 (아래 '빠른 시작')
├─ handoff/                   인수인계 문서·최신 감사 색인(handoff/README.md), 검증 도구(handoff/verification/)
├─ legacy/capstone-pre-split/ 분리 전 코드·문서 보관본 — 실행 금지(최신 안전장치 없음)
└─ .github/workflows/         통합 CI (apps/*/.github/workflows는 하위 폴더라 GitHub가 실행하지 않음)
```

## 2. 빠른 시작 (macOS arm64, CPython 3.14, Node 26에서 검증)

서버 연동에는 [개발사 안내](handoff/34-youth-server-integration.md)를 따릅니다. 아래 절차는 로컬에서 전체 시스템을 재현할 때만 사용합니다.

<details>
<summary>선택 사항 · 가상 자료로 로컬 실행 및 회귀 시험</summary>

```bash
git clone https://github.com/zohijin-k/26-2-capstone.git && cd 26-2-capstone
scripts/setup.sh            # officer·youth venv(해시 잠금), 세 프런트 npm ci, 합성 개발용 .env(임의 비밀값) 생성
scripts/fetch-models.sh     # PP-OCRv5 ONNX 모델 3개를 받아 고정 SHA-256 확인 (폐쇄망: --from <폴더>)
scripts/verify-models.sh    # 모델 해시 = 코드 고정값 = manifest = apps/SOURCES.json
scripts/test-all.sh         # 출처·공통 OCR 검사 + 두 백엔드 CI 필수 시험 + 세 프런트 (옵션 --onnx, --full)
scripts/run-savings.sh      # 두배적금: API 8000, 신청자 화면 5173, 담당자 화면 5174 (백그라운드)
scripts/run-youth.sh        # youth: API 8010, 화면 5183
apps/savings-officer/.venv/bin/python scripts/e2e_smoke.py   # 실서버 업로드·원본 확인·실제 ONNX 판독·판정
scripts/stop.sh             # 위 스크립트가 띄운 서버 끄기
```

- 화면 포트가 사용 중이면 `APPLICANT_UI_PORT=8273 OFFICER_UI_PORT=8274 scripts/run-savings.sh`로 바꿉니다. 두배적금 API는 8000을 유지하고 다른 서버를 종료하지 않습니다.
- 전체 pytest에 필요한 기본 여유 공간은 20GiB입니다. 공간이 제한된 새 합성 개발 clone에서는 먼저 `tmp_path` 즉시 정리를 쓰는 `PYTEST_ADDOPTS="-o tmp_path_retention_policy=failed" scripts/test-all.sh --onnx`를 실행하고, `python3 scripts/bounded_full_pytest.py`로 전체 시험을 순차 실행합니다(시작 6.5GiB, 1초 간격 6GiB 하한, 자체 임시 폴더 정리·동일 잠금). 기존 증거는 정리하지 않습니다.
- 전체 시험의 실제 ONNX 글꼴 검증까지 실행하려면 `(cd apps/savings-officer && .venv/bin/python -m engine_v2.tools.fetch_synth_fonts)`와 `(cd apps/youth && .venv/bin/python -m engine_v2.tools.fetch_synth_fonts)`로 고정 SHA/OFL 합성 글꼴을 먼저 받습니다.
- 담당자 비밀번호: 각 앱의 `.env` `OFFICER_PASSWORD`(setup.sh가 임의 값으로 만든다, 저장소에 올리지 않음).
- 두배적금 담당자 목록에서 시군·도는 **엑셀 저장**으로 현재 탭의 검색·기간 조건과 정렬을 적용한 심사 현황을 받습니다. 도·청년허브센터의 **☰ 사업 설정 → 보완 설정**은 저장 이후 새 신청에 적용합니다. [담당자 기능과 검수 방법](handoff/29-officer-bundle-b.md)
- 두배적금 신청 기간을 변경하려면 같은 담당자 로그인 화면에서 `apps/savings-officer/.env`의 `CENTER_ADMIN_PASSWORD`로 로그인한 뒤 목록 상단 접수 상태 옆 **☰ 사업 설정 → 신청 기간 설정**을 엽니다. 새 설치에서는 관리자 비밀번호가 자동 생성됩니다. 기존 설치는 담당자와 다른 임의의 비밀번호로 이 항목을 추가한 뒤 API를 다시 시작합니다. 값이 없거나 담당자와 같으면 조회만 가능합니다.
- 데모 기본값은 **기간 제한 해제**입니다. 운영 전에는 센터 관리자가 한국 시간 기준 시작일시와 종료일시를 정하고 **기간 제한 사용**을 켜서 저장합니다. 종료 시각부터 신규 신청과 최종 제출이 차단되며 기존 신청 내역은 계속 조회할 수 있습니다. 관리자만 최근 변경 10건을 확인할 수 있습니다.
- 합성 데이터만 씁니다. 실서류·주민번호·운영 DB를 넣지 않습니다. 외부 전송(전북AI OCR·LLM)은 scripts가 항상 끕니다.
- 다른 OS: 해시 잠금은 macOS arm64 전용입니다. `ONIT_UNLOCKED=1 scripts/setup.sh`는 잠금 없는 설치입니다. Linux(Ubuntu)의 준비물·설치·확인 범위와 서버로 띄울 때 알아 둘 것은 [handoff/30 Linux에서 설치·실행](handoff/30-linux-install-and-run.md)에, 11-30 Linux 컨테이너 검증은 [최종 평가](handoff/13-final-quality-evaluation.md)에 있습니다.
- 자세한 절차·기대 결과·문제 해결: [handoff/06 실행과 검증](handoff/06-run-and-verify.md).

</details>

## 3. 원본 개발 이력 및 보존용 저장소

아래 세 저장소는 기존 분리 개발 이력·팀원 기여·소스 출처를 보존합니다. **설치·실행을 위해 추가 clone하지 않습니다.**
최신 통합 개발·기술 인수인계 기준은 이 Monorepo의 main이며, 각 원본 SHA는 가져온 시점의 고정 출처입니다.
원본 저장소의 README가 이후 바뀌어 main SHA가 달라져도 아래 통합 출처 SHA는 바꾸지 않습니다.

`apps/`의 세 앱은 각 원본 저장소의 검증된 main을 가져온 것입니다. 가져온 트리 = 원본 SHA의 트리에서 **권리 미확정 파일만 뺀 것**이고
(뺀 파일의 경로·blob id는 [apps/SOURCES.json](apps/SOURCES.json) `excluded` — 이 기록만으로 원본 트리 해시를 오프라인으로 다시 만들어 맞춰 본다),
통합 직후의 수정은 `post_import_changes`에 기록되어 있습니다. 이후의 기능·시험·문서 수정은 현재 main의 개발 이력으로 구분합니다
(`python3 scripts/check_sources.py`가 출처·통합 수정·현재 공통 OCR 일치를 확인 — CI 첫 작업).

| 앱 | 원본 저장소 | 통합 당시 원본 SHA | 비고 |
|---|---|---|---|
| `apps/savings-officer` | [26-2-savings-officer](https://github.com/zohijin-k/26-2-savings-officer) | `39bdb38ed08f13b35393a18f9a822dc9c84e3ae2` | main after PR #65 (D10 초본 auto-PASS hold) |
| `apps/savings-applicant` | [26-2-savings-applicant](https://github.com/zohijin-k/26-2-savings-applicant) | `a4fb1c59a9bcd321744e285111f1014e3b01088c` | main after PR #28 (unchanged in this integration) |
| `apps/youth` | [26-2-youth](https://github.com/zohijin-k/26-2-youth) | `7ddf281a4f5b03443dc1f96ddf5011133a1f956c` | main after PR #62 (D10 초본 auto-PASS hold) |

2026-12-01에는 세 원본 저장소 main을 당시 검증된 앱 스냅샷으로 동기화했습니다. 그때의 SHA·preserve·PR/CI·파일 동일성은 [최종 안정화 기록](handoff/23-final-review-sync.md)에 있습니다. 공식 개발 기준은 계속 capstone/main이며, 이후 서비스 흐름 감사는 [24번 문서](handoff/24-service-completeness-audit.md)에서 구분합니다.

공통 OCR manifest(`apps/savings-officer` = `apps/youth`) sha256 `c7ce6fc9a75aee7533aff71ba81817ddecd09a49a2b3ff058fb50303e3e2312d`. OCR 모델: det `4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae`, rec `cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b`, 사전 `a88071c68c01707489baa79ebe0405b7beb5cca229f4fc94cc3ef992328802d7`.

원본 저장소(GitHub `zohijin-k/26-2-savings-officer`, `-savings-applicant`, `-youth`)와 그 이력·PR은 그대로 남아 있습니다.
**현재 통합 capstone main이 공식 개발 기준입니다.** 원본 저장소의 보관(archive) 여부와 기관 관리 계정은 별도 결정 사항입니다([handoff/12](handoff/12-institution-decisions.md)).
`main`은 최신 검증 소스이며 공식 개발·기술 인수인계 기준입니다. [`history`](https://github.com/zohijin-k/26-2-capstone/tree/history)는 통합 직전 코드·폴더·README(`82c774d`)를 그대로 보존합니다. 그 이전 태그 `archive/*`도 유지합니다.

미병합 실험·기술 검증 이력은 별도로 검증한 **비공개 Git bundle**, 개발·검토·병합 및 기각 기록은 기존 PR에서 추적합니다. [브랜치·보존·복원 안내](handoff/26-branch-history-preservation.md)를 참고하세요.

## 4. 개발자 문서와 검토 원칙

- [기술 인수인계 시작점](handoff/README.md): 구조·기준 버전·문서 읽는 순서.
- [저장소와 아키텍처](handoff/01-repositories-and-architecture.md), [OCR·Document AI](handoff/02-ocr-and-document-ai.md): 신청자·담당자·백엔드·판독 흐름.
- [사업별 판정 정책](handoff/03-program-policies.md): 공통 OCR을 공유하되 두배적금과 youth의 Document AI 정책은 분리합니다.
- [실행·시험·문제 해결](handoff/06-run-and-verify.md), [합성 검증 도구와 증거](handoff/verification/README.md).
- [코드·폴더 지도](handoff/11-code-and-folder-map.md): 각 앱의 개발 문서와 상세 설계로 이어집니다.

`FAIL`은 신뢰할 수 있는 근거로 확인한 부적합, `NEEDS_REVIEW`는 판독 불확실성·수동 검토 필요를 뜻합니다.
불확실성을 부적합으로 단정하지 않습니다. 담당자는 원본과 판독 근거를 대조해야 하며, 시스템의 서류 판정이 자동 최종 심사를 뜻하지 않습니다.

판독은 별도 작업 프로세스에서 한 건씩, 작업량 한도 안에서만 돕니다. 읽지 못하거나 불확실하면 부적합으로 단정하지 않고 담당자 확인으로
보냅니다. 취업패키지는 주민등록초본만 자동 판독하며 그 밖의 증빙은 담당자가 원본을 확인합니다. 자동 판독 대상 PDF는 모든 쪽을 화면에 그려 자체 OCR로 다시 읽습니다. 글자층과 핵심 항목이 일치하고 서류별 검증도 통과하면
담당자에게 적합으로 표시할 수 있습니다. 대조하지 못한 글자층 PDF와 스캔 초본은 계속 확인 대상입니다.
[대조 범위와 한계](handoff/33-pdf-render-match.md), [기존 안전장치](handoff/04-safety-and-invariants.md), [기관 결정 사항](handoff/08-limitations-and-decisions.md).

## 5. 권리·라이선스 및 전달 상태

프로젝트 라이선스는 **정해지지 않았습니다**(LICENSE 파일 없음). PyMuPDF(AGPL-3.0/상용 이중), OCR 가중치 표기 등은 미확정입니다.
**현재 main의 작업 트리에는 R6·R9 원본을 포함하지 않습니다.** 서식 PDF·로고는 직접 만든 합성 대체본입니다(`scripts/make_synthetic_assets.py`).
통합 전 이력·보존 브랜치·미병합 PR #44와 확인된 공개 포크에는 원본이 남아 있습니다. 원본 세 저장소도 보존했습니다.
현재 파일과 과거 공개 참조를 구분한 [파일별 감사](handoff/14-public-materials-audit.md)를 확인하세요.
원본 제공 여부는 기관 권리 확인 뒤 정합니다 — [handoff/10](handoff/10-rights-and-licences.md), 결정 목록 [handoff/12](handoff/12-institution-decisions.md).
OCR 모델 파일은 저장소에 없고 고정 주소·해시로 받습니다.

최신 합성 성능·안전성·사용성 검증: [최종 품질 평가와 인수인계](handoff/13-final-quality-evaluation.md).
권리 자료의 파일별 공개 범위: [R6·R9 감사](handoff/14-public-materials-audit.md).

최종 수동 시험 분류·보조값 후속 사용 감사·현재 회귀 근거: [17 최종 회귀 감사](handoff/17-final-regression-audit.md).

최신 판독 확실성 감사와 검증: [20 주소이력 판독 확실성 감사](handoff/20-reading-certainty-audit.md).
주소이력 미검출은 담당자 확인으로 구분하며, 신뢰할 수 있는 명시 누락의 기존 FAIL은 유지합니다.
youth 주소이력 요건과 실제 누락의 업무 처리는 [21 기관 결정 요청서](handoff/21-institution-decision-request.md)로 확인이 필요합니다.
기술 인수인계 자료와 합성 데이터 재현 절차를 준비했습니다. 모델·라이선스·기관 자료 권리 검토와 기관 정책 확인은 미완료입니다.
청년허브센터에 실제 전달·수령 확인 전까지 `DELIVERY_PENDING`입니다([전달·수령 체크리스트](handoff/09-delivery-and-receipt.md)).

2026-12-01 동기화 당시 기준: [23 최종 안정화](handoff/23-final-review-sync.md).
2026-12-02 실제 신청·담당자 흐름과 삭제 충돌 방지 감사: [24 서비스 전체 흐름 감사](handoff/24-service-completeness-audit.md). 고정 구현의 전체 회귀·독립 UI 검수는 문서와 결과 파일에, 정확한 head CI·최종 반영은 PR #58과 main 검사에 연결합니다.

2026-12-02 PR #58 변경의 세 저장소 재동기화·최종 소스/CI·브랜치 보존 기준선: [25 최종 재동기화 인수인계](handoff/25-final-resync-handoff.md). 기관 전달 소스는 capstone/main이며 수령 전에는 DELIVERY_PENDING입니다.

기존 제출 오류 안내와 합성 성능 마감: [27 최종 평가](handoff/27-final-submission-guidance-and-performance.md). 확정 오류 차단과 원본 검토를 구분하고, 새 독립 표본의 탐지·필드 추출 한계도 함께 공개합니다.

최신 오류 원인·REVIEW 사유·필드 지원 범위와 독립 재평가: [28 Document AI 품질 평가](handoff/28-document-cause-quality-and-independent-evaluation.md). 기존 8/28을 보존하고 새 24건의 미탐지와 정책·미지원 한계를 구분합니다.
