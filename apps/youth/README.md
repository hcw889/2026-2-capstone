# 청년 취업지원패키지·범용 사업 신청과 심사

> **통합 저장소 안의 `apps/youth`입니다(2026-11-30).** 설치·모델·실행·시험은 저장소 루트 [README](../../README.md)와 `scripts/`를 쓰세요. 아래 내용은 원본 저장소 `26-2-youth` 시절의 안내이며 원본 SHA는 [apps/SOURCES.json](../SOURCES.json)에 있습니다. 권리가 확인되지 않은 자료(공고문 유래 서식 PDF·HWP 원본·기관 로고, youth 작업 기록 화면 캡처)는 넣지 않았고, 서식 PDF·로고는 **합성 대체본**입니다(`scripts/make_synthetic_assets.py`, [handoff/10](../../handoff/10-rights-and-licences.md)).

> **인수인계 시작점: [26-2-capstone handoff](../../handoff/README.md).** 통합 저장소 구조(`apps/` 세 앱)와 원본 저장소의 역할, 기준 버전·모델 해시, 아키텍처, 판독 안전장치와 그 이유, 실행·검증, 진단·복구, 남은 제한을 정리했습니다. 이 저장소의 안전장치 상세 설계는 `.trellis/spec/backend/`에 있습니다.

이 프로젝트는 **전북대학교 캡스톤디자인 교과목에서 전북특별자치도청과 협력하여 수행한 학생 팀 프로젝트**입니다. 학교 수업의 일부로 실제 행정 업무의 기술적 개선을 탐구한 결과물이며, 도청 공식 운영 시스템으로 배포되었거나 운영 승인을 받은 서비스라는 뜻은 아닙니다.

독립 FastAPI 백엔드와 하나의 React 프런트에 신청자·담당자 화면을 담습니다. 담당자가 공고문·서식·기준 초안을 확인해 사업을 게시하고 신청자는 본인인증 데모·서식 작성·업로드·제출을 진행합니다. 취업지원패키지의 기존 신청·심사 흐름도 유지합니다.

## 취업지원패키지 빈 서식 로컬 연결

2026년 신청서·동의서·면접확인서 순서의 **미작성 PDF 3쪽**을 준비합니다. 아래 명령은 통합 저장소 루트에서 실행합니다. 서식 파일은 Git에서 제외된 `.run/youth-forms`에만 설치됩니다.

```sh
(cd apps/youth && .venv/bin/python -m demo.fixtures.job_templates --install "/절대경로/빈서식.pdf" ../../.run/youth-forms)
scripts/run-youth.sh
```

실행 중이라면 먼저 취업패키지 서버만 종료합니다. 실행 스크립트는 위 폴더가 있으면 세 서식의 제목·크기·필드 위치를 검증한 뒤 연결합니다. 폴더가 없으면 저장소의 합성 서식을 사용합니다. 기존 설치는 덮어쓰지 않습니다. 다른 기기에는 빈 서식을 별도로 설치해야 합니다.

## 저장소와 서비스 경계

| 저장소 | 현재 역할 |
|---|---|
| [capstone](../../README.md) | 공식 최신 Monorepo·전체 실행 소스·개발 이력 보존 |
| [officer](https://github.com/zohijin-k/26-2-savings-officer) | 두배적금 공용 백엔드 + 담당자 프런트 |
| [applicant](https://github.com/zohijin-k/26-2-savings-applicant) | 두배적금 신청자 프런트 |
| [youth](https://github.com/zohijin-k/26-2-youth) | 취업지원패키지·범용 청년사업의 독립 백엔드 + 신청자·담당자 프런트 |

youth 화면은 **youth 백엔드·DB·원본 저장소**를 사용합니다. 두배적금 applicant/officer의 공용 백엔드와 혼용하지 않습니다. 공고문 분석·필드 추출은 초안이며 담당자가 확인·확정한 기준과 기존 규칙이 판정에 사용됩니다.

## 설치·실행·환경변수

검증 환경은 **CPython 3.14.6 / macOS 26.6.2 / arm64, Node 26.13.1 / npm 11.20.0**입니다. 최신 코드의 Python 3.12·Linux·Windows 전체 실행은 미검증입니다. 과거 WSL 결과를 최신 main의 보장으로 사용하지 않습니다. Node의 직접 TypeScript 시험은 22.18 이상이 필요하며, 여기서는 위 실측 버전을 기준으로 합니다.

[`package-lock.json`](demo/frontend/package-lock.json)의 실제 잠금 버전은 React **19.3.0**, Vite **8.3.0**, TypeScript **6.0.3**, pdfjs-dist **5.7.284**입니다. Python 잠금은 FastAPI **0.162.2**, uvicorn **0.54.0**, SQLModel **0.0.44**, ONNX Runtime **1.31.1**, pytest **9.2.0** 등 55개 패키지를 포함합니다. [hash lock](demo/backend/locks/macos-arm64-py314.txt)과 [재현 범위](demo/backend/locks/README.md)를 확인하세요. 이 macOS 전용 lock을 다른 OS에 적용하거나 기존 requirements의 하한을 지원 보장으로 해석하지 않습니다. 프런트 package `0.0.0`·API 선언 `0.1.0`은 제품 릴리스 번호가 아닙니다.
```bash
# 새 로컬 개발 사본의 루트; 위 macOS/arm64·CPython 3.14.6 환경
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r demo/backend/locks/macos-arm64-py314.txt
python -m pip check
cp .env.example .env
cd demo/frontend
npm ci
cd ../..
```

기존 [`demo/backend/requirements.txt`](demo/backend/requirements.txt)·[`engine_v2/requirements.txt`](engine_v2/requirements.txt)는 일반 의존성 선언이며 위 재현용 lock과 목적이 다릅니다. 모델·합성 시험용 글꼴은 lock에 포함되지 않습니다.
실행 전 로컬 `.env`에 서로 다른 `OFFICER_PASSWORD`와 긴 임의 값의 `OFFICER_SESSION_SECRET`을 채웁니다. 두 값 중 하나라도 없으면 담당자 API는 503으로 차단됩니다. `.env`는 코드가 자동으로 읽지 않으므로 `--env-file .env`를 유지합니다. 비밀값은 커밋하지 않습니다.

로컬 합성 검증은 `JBAI_API_KEY`를 비우고 `JBAI_ALLOW_REAL_DOCS=false`, `PROGRAM_LLM_ENABLED=false`, `PROGRAM_LLM_PROVIDER=none`으로 둡니다. JBAI OCR은 키와 실서류 전송 허용 플래그가 모두 켜져야 동작하며 문서 이미지가 외부 서비스로 전송될 수 있습니다. 예제 파일의 오래된 허용 문구가 기관 승인이나 이번 제출의 외부 전송 허가를 뜻하지 않습니다. `JBAI_BASE_URL`, `JBAI_TIMEOUT_SEC`, `JBAI_MAX_TOKENS`는 선택 설정입니다.

`.env.example`의 `OFFICER_PASSWORD`·`OFFICER_SESSION_SECRET`을 `.env`에서 채우세요(없으면 담당자 API 503). 선택적 공고문 텍스트 제안 `LLM_PROVIDER`는 `none`, `JBAI_TEXT_MODEL`은 비워 둡니다. `PROGRAM_LLM_PROVIDER`·`PROGRAM_LLM_ENABLED`는 별도 기존 텍스트 옵션입니다. 이 안내는 외부 서비스 사용 정책을 승인하지 않습니다.

```bash
# 터미널 1: 루트, 위 venv 활성화
python -m uvicorn demo.backend.main:app --env-file .env --reload --host 127.0.0.1 --port 8010
```

```bash
# 터미널 2: 루트
cd demo/frontend
VITE_API_TARGET=http://127.0.0.1:8010 npm run dev -- --port 5183 --strictPort
```

<http://localhost:5183/>는 사업 찾기, `/officer/login`은 로그인, `/officer/programs/new`는 새 사업 등록입니다. 담당자 목록은 로그인 후 DB에 접수된 신청만 표시합니다. `VITE_API_TARGET`이 `/api` 프록시 목적지를 정하며 기본값은 8010입니다. API 문서는 <http://localhost:8010/docs>입니다. 소유자 쿠키를 유지하도록 같은 호스트명을 사용합니다. 역할·지역 선택은 인증 수단이 아닙니다. 공개 사업/빈 서식 예외 외 신청·작성본·원본 접근은 소유자 또는 담당자 권한을 검사합니다.

## OCR·Document AI와 정책 차이

일반 문서의 구현 체인은 **fixture → 조건부 JBAI → LocalOcr → PDF text → 상용 스텁**입니다. [`demo/backend/ocr/`](demo/backend/ocr/__init__.py)가 순서를 정하고, [`engine_v2/`](engine_v2/README.md)가 OCR·분류·문서별 필드 추출, `engine/`과 백엔드 규칙이 자격·제출 판정을 담당합니다. Document AI의 필드·좌표·신뢰도 추출과 규칙 판정, 담당자 최종 판단은 구분합니다. Upstage 계층은 실제 연동 완료가 아닌 스텁입니다.

로컬 기본 선택은 own입니다. 현재 코드는 **기본 선택에서 모델이 없을 때** easyocr를 선택하지만 easyocr는 기본 requirements에 설치되지 않습니다. 명시한 `ENGINE_V2_OCR=own`의 모델 누락·해시·추론 오류를 다른 엔진으로 대체하지 않습니다. 자동 대체를 설치 성공이나 정확도 보장으로 설명하지 않습니다. 아래 명령은 선택한 own 모델을 다운로드·검증하므로, 로컬 OCR을 시험할 때만 별도로 실행합니다.

```bash
python -m engine_v2.tools.fetch_own_models
python -c "from engine_v2.tools.fetch_own_models import verify_models; verify_models()"
```

[`fetch_own_models.py`](engine_v2/tools/fetch_own_models.py)의 고정 SHA-256:

| 파일 (`engine_v2/models/own/`) | SHA-256 |
|---|---|
| `det.onnx` | `4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae` |
| `rec.onnx` | `cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b` |
| `korean_dict.txt` | `a88071c68c01707489baa79ebe0405b7beb5cca229f4fc94cc3ef992328802d7` |

[정책 결정표](docs/phase7-policy-decisions.md)는 11-23 기준입니다. 11-27 공통 OCR 동기화로 OCR 기술에 속하는 P7·P13·P14·P18·P19는 officer와 같은 코드로 들어왔고, 나머지 **사업 판정 정책 행은 미결이며 현재 youth 판정을 유지**합니다. officer 엔진 전체나 추출기만 일괄 동기화하지 않습니다. P11–P13의 추출·검토 사유 결합을 지킵니다. 규칙·행정 승인과 기술적 속도 개선을 구분합니다.

### 결제영수증은 담당자 수동 검토

canonical `PAYMENT_RECEIPT` 칸은 일반 체인 앞에서 분기합니다. PDF/JPG/PNG 원본 envelope와 열람 가능 여부만 확인하고 **OCR·Document AI·필드 추출·신뢰도·화질 평가를 모두 우회**합니다. 저장 상태는 `NEEDS_REVIEW` / `RECEIPT_MANUAL_REVIEW`이며 자동 적합·부적합을 만들지 않습니다. 파일명이나 `_receipt` 접미사만으로 정책을 적용하지 않습니다.

정장비·사진비·자격증 응시료 영수증은 권한 있는 담당자가 원본과 신청 금액을 직접 확인하고 기존 메모·결정에 근거를 기록합니다. 한 원본/합본 PDF는 선택한 칸 하나에만 저장하며 다른 필수 칸을 자동 충족시키지 않습니다. 면접 지원은 정액이며 영수증 칸이 없습니다. 지원금 추정치를 영수증으로 자동 확정하지 않습니다. 과거 저장 OCR·판정은 재작성하지 않습니다. [영수증 정책·시험](docs/receipt-manual-review.md)을 확인하세요.

담당자 결정·메모는 `expected_revision`, 일괄 처리는 `expected_revisions`를 보내는 Review CAS(compare-and-swap)를 사용합니다. 오래된 revision은 충돌로 처리하며 전체 심사 내용을 덮어쓰지 않습니다. 제출 후 문서 변경 잠금과 트랜잭션 회귀도 유지합니다. 세션은 단일 프로세스 가정을 포함하므로 다중 worker 안전성을 보장하지 않습니다.

두배적금의 `UPLOADED`/`REUPLOAD_REQUIRED` 신청자 투영과 youth 영수증의 수동 검토 계약을 동일하게 설명하지 않습니다. 선택적 JBAI 공고문 제안과 담당자 요약은 규칙 판정과 별개이며 실서비스 응답·schema 호환성의 최신 전체 검증은 미완료입니다.

## 검증 명령과 범위

```bash
# 저장소 루트, 위 venv 활성화, 외부 공급자 비활성화
JBAI_API_KEY= JBAI_ALLOW_REAL_DOCS=false PROGRAM_LLM_ENABLED=false python -m pytest -q demo/backend/tests engine_v2/tests
# 영수증·소유권·revision 집중 검증
JBAI_API_KEY= JBAI_ALLOW_REAL_DOCS=false PROGRAM_LLM_ENABLED=false python -m pytest -q demo/backend/tests/test_receipt_manual_review.py demo/backend/tests/test_generic_access.py demo/backend/tests/test_review_revision.py
```

전체 suite에는 별도 모델·합성 글꼴 등 자산이 필요합니다. 합성 글꼴 도구는 `python -m engine_v2.tools.fetch_synth_fonts`이며 출처·사용 조건을 확인한 별도 로컬 자산입니다. 자산 없는 사본의 skip/failure를 숨기거나 hash/시험 규칙을 완화하지 않습니다.
```bash
# demo/frontend에서; tests와 함께 배치된 .test.ts도 포함
npm run lint
npm run build
python3 - <<'NODE_TESTS'
from pathlib import Path
import subprocess
roots = ['tests', 'src/lib', 'src/forms', 'src/pages/officer']
files = sorted(str(f) for root in roots for f in Path(root).glob('*.test.ts'))
assert files, 'No Node tests found'
subprocess.run(['node', '--test', *files], check=True)
NODE_TESTS
```

**현재 기준(코드 `6bfc776` — main의 글자층 화면 일치 확인 병합 시점, 2026-11-30 측정. 그 뒤 main 변경은 문서·CI뿐):** 전체 pytest **4,326 passed / 5 skipped / 0 failed**(own 모델 설치, 합성 글꼴 없음 → 글꼴 시험 3건 skip, 저장소별 해당 없음 2건 skip). CI 필수 목록(`.github/ci/backend.py`)과 로컬 재현 명령은 [CI 안내](.github/ci/README.md), 전체 검증 절차는 [인수인계 안내](https://github.com/zohijin-k/26-2-capstone/blob/main/handoff/06-run-and-verify.md)를 봅니다. 아래 기존 수치는 11-23 기록입니다.

Phase 8 [#39](https://github.com/zohijin-k/26-2-youth/pull/39)의 기존 전체 결과는 Python **3,601**, 프런트 **138**개 통과(실패·오류·skip 0)입니다. 코드 main에서 영수증·generic 접근·선택된 stale/bulk CAS 핵심 **43**개를 확인했습니다. 위 revision 파일 전체 명령의 개수와 선택된 43개를 혼동하지 않습니다. 이전 검증 HEAD와 코드 main의 실행 코드·테스트 동일성을 대조했으며 README 작업에서 전체 suite를 새로 실행했다는 뜻이 아닙니다. GitHub Actions의 event/pr-head/latest-main backend/frontend와 로컬 전체 suite의 범위는 다릅니다. 기존 bundle·deprecation 경고를 유지합니다.

## 버전과 release-manifest

README 정리 직전 확인한 최신 코드 main은 [`2fcfeffe9b3645e99ccb6ec4addc1c3f2e596dbf`](https://github.com/zohijin-k/26-2-youth/commit/2fcfeffe9b3645e99ccb6ec4addc1c3f2e596dbf)입니다. 문서 전용 병합 이후의 현재 main SHA는 [GitHub main 조회](https://api.github.com/repos/zohijin-k/26-2-youth/commits/main) 또는 아래 명령으로 확인합니다. 문서 커밋 SHA와 코드 검증 기준 SHA를 혼동하지 않습니다.

```bash
git rev-parse HEAD
git ls-remote origin refs/heads/main
```

[전체 release-manifest](https://github.com/zohijin-k/26-2-capstone/blob/82c774d9d3e7678ccb5a648cc6d107bdcd3c6658/README.md#release-manifest)는 네 코드 기준 SHA와 검증 범위를 연결합니다. 전체 내부 `release-manifest.final.json`과 증거·소스 아카이브는 비공개로 보존하며 공개 링크를 만들지 않습니다.
## 개인정보·권리·검증 한계

시험에는 합성 정보와 임시 DB·저장소만 사용합니다. 실서류·주민번호·OCR 원문·환경변수·쿠키·DB·업로드·모델·비공개 증거와 소스 스냅샷을 Git/PR에 올리지 않습니다. 마스킹이 원본 파일을 익명화한다는 뜻은 아닙니다. 실제 외부 OCR/LLM 호출과 실서류 정확도·신뢰도 보정, 최종 SHA 전체 브라우저 흐름, 다중 worker 세션·잠금은 이번 문서 검증으로 승인하지 않습니다.

프로젝트 LICENSE와 기여자·기관의 재배포 권한은 **미확정**입니다. 기존 공개 저장소도 신규 소스 공개 권한의 근거가 아닙니다. Noto subset 출처·조건, Pretendard GOV 고지, 기관 브랜드, PDF/HWP 서식 재사용, PyMuPDF의 AGPL/상용 조건 및 의존성 고지는 별도 확인이 필요합니다. [제3자 고지](THIRD_PARTY_NOTICES.md)를 확인하되 전체 프로젝트의 재배포 허가로 해석하지 마세요. 비공개 소스 스냅샷은 공개하지 않습니다.

운영 DB migration·배포·인프라 변경은 이 안내의 범위가 아닙니다.

[개발 안내](docs/DEVELOPMENT.md) · [데모](demo/README.md) · [엔진](engine_v2/README.md). 하위 문서의 오래된 WSL·시험 수치는 위 최신 코드 기준과 구분하세요.
