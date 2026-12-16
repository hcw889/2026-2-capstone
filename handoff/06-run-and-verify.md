# 06 실행과 검증

[← START HERE](README.md)

모든 명령은 **이 저장소 하나만 받은 상태**에서, 저장소 루트를 기준으로 씁니다(다른 저장소를 받지 않습니다). **합성 데이터**만 씁니다.
실서류·주민번호·운영 DB를 개발 사본에 넣지 않습니다. 외부 전송 기능(전북AI OCR·LLM)은 `scripts/`가 항상 끕니다.
검증 환경: CPython 3.14.6 / macOS 26.6.2 / arm64, Node 26.13.1 / npm 11.20.0. Linux(Ubuntu)에서의 준비물·설치·확인 범위는
[30 Linux에서 설치·실행](30-linux-install-and-run.md)에 따로 적었습니다. 그 밖의 OS는 미검증입니다.

## 1. 설치

```bash
git clone https://github.com/zohijin-k/26-2-capstone.git && cd 26-2-capstone
scripts/setup.sh
```

`setup.sh`가 하는 일(다시 실행해도 안전 — 있는 venv·`.env`는 그대로 둔다):

| 대상 | 내용 |
|---|---|
| `apps/savings-officer/.venv`, `apps/youth/.venv` | `python3.14 -m venv` + `pip install --require-hashes --only-binary=:all: -r demo/backend/locks/macos-arm64-py314.txt` + `pip check` (두 앱의 잠금 파일은 같다) |
| `apps/savings-officer/.env`, `apps/youth/.env` | `.env.example` 복사 + `OFFICER_PASSWORD`·`OFFICER_SESSION_SECRET`에 **임의 값** 생성(권한 600, Git 무시). 합성 개발용이며 운영 값이 아니다 |
| 세 프런트 `apps/*/demo/frontend/node_modules` | `npm ci`(잠금 파일 그대로) |

hash lock은 macOS arm64 전용입니다. 다른 OS에서는 `ONIT_UNLOCKED=1 scripts/setup.sh`가 각 앱의 `.github/ci/requirements.txt`
(`demo/backend/requirements.txt` + CI와 같은 pytest·numpy·opencv 판)·`engine_v2/requirements.txt`로 설치합니다. Linux에서 확인한 범위는
[30](30-linux-install-and-run.md)에 있습니다. Python 실행 파일이 `python3.14`가 아니면 `PYTHON=/경로/python scripts/setup.sh`.

### 주요 설정 (전체 목록과 설명: 각 앱 `.env.example`)

| 변수 | 기본 | 뜻 |
|---|---|---|
| `OFFICER_PASSWORD`, `OFFICER_SESSION_SECRET` | setup.sh가 생성 | 담당자 로그인 비밀번호·세션 서명 키. 없으면 담당자 API 503 |
| `ENGINE_V2_OCR` | `own` | OCR 엔진(`own`·`applevision`·`easyocr`·`paddle`·`off`). 서버 판독 기본은 모든 OS에서 own |
| `OCR_READ_ISOLATION` | `process` | 판독을 별도 작업 프로세스에서(`thread`는 시험·도구용) |
| `OCR_MAX_WAITING_READS`, `OCR_MAX_QUEUE_WAIT_SECONDS` | 8, 90 | 판독 대기 상한·대기 시한(넘으면 503 `Retry-After`) |
| `OCR_HOST_MAX_READS` | 1 | 같은 호스트의 모든 서버 프로세스를 합친 동시 판독 수(두 백엔드를 함께 띄워도 판독은 한 번에 하나) |
| `OCR_DISCONNECT_STOPS_READ` | 꺼짐 | `1`이면 연결이 끊긴 업로드의 시작한 판독도 멈춤 |
| `OWN_OCR_INTRA_THREADS`, `OWN_OCR_PAGE_WORKERS` | 자동 | ONNX 스레드 고정 |
| `JBAI_API_KEY`, `JBAI_ALLOW_REAL_DOCS` | 비움, false | 둘 다 있어야 전북AI로 문서 이미지 전송(기관 승인 필요, D8). `scripts/`는 항상 비우고 끈다 |
| `PROGRAM_LLM_ENABLED` | 꺼짐 | 담당자 AI 종합의견(판정과 무관). `scripts/`는 끈다 |

## 2. OCR 모델 내려받기와 해시 확인

```bash
scripts/fetch-models.sh              # 공개 고정 주소에서 한 번 받아 apps/savings-officer·apps/youth의 engine_v2/models/own/ 에 둔다
scripts/fetch-models.sh --from DIR   # 폐쇄망: 미리 받은 det.onnx·rec.onnx·korean_dict.txt를 복사(전달 항목 R4)
scripts/verify-models.sh             # 기대: 두 앱 모두 MODELS_MATCH_PINNED + 아래 해시
```

`verify-models.sh`는 네 곳이 같은지 봅니다: 받은 파일, 각 앱 `engine_v2/tools/fetch_own_models.py`의 `ASSETS`, 각 앱 공통 OCR manifest의
`models`, `apps/SOURCES.json`의 `models`.

| 파일 | SHA-256 |
|---|---|
| `det.onnx` | `4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae` |
| `rec.onnx` | `cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b` |
| `korean_dict.txt` | `a88071c68c01707489baa79ebe0405b7beb5cca229f4fc94cc3ef992328802d7` |

모델 출처·사용 조건은 [10 §3](10-rights-and-licences.md#3-ocr-모델과-사전)을 봅니다. 모델 파일은 Git에 올리지 않습니다.

## 3. 합성 데이터로 실행

```bash
scripts/run-savings.sh   # 두배적금: officer API 8000(실제 OCR) + 담당자 화면 5174 + 신청자 화면 5173
scripts/run-youth.sh     # youth: API 8010 + 신청자·담당자 화면 5183
scripts/stop.sh          # 끄기 (savings / youth / all). 로그: .run/*.log
```

- 두 스크립트는 모델 해시를 먼저 확인하고, API가 `GET /api/health` → `"status":"ok"`, `ocr.worker: "idle"`이 될 때까지 기다립니다
  (첫 기동은 판독 작업 프로세스가 모델을 불러오는 데 약 40초).
- **서식은 합성 대체본입니다.** 신청자 화면의 서식 작성·담당자 PDF는 `apps/*/demo/fixtures/templates/*.pdf`(같은 쪽 수·크기에 입력 칸만 그린
  "합성 서식 — 공식 서식 아님")를 씁니다. 공식 서식 PDF·HWP 원본·기관 로고는 권리 확인 전이라 이 저장소에 없고(R6, [12](12-institution-decisions.md)),
  HWP 내려받기 메뉴는 파일이 없으면 나오지 않습니다. 기관이 원본을 제공하면 같은 경로에 두면 됩니다(좌표 `form_coords/*.json`은 원본 기준).
- 담당자 화면 비밀번호 = 각 앱 `.env`의 `OFFICER_PASSWORD`. 신청자·담당자 화면은 같은 호스트명(`localhost`)으로 엽니다(쿠키).
- 데이터: `apps/savings-officer/demo/demo.db`·`demo/storage/`, `apps/youth/demo/demo.db`·`demo/storage/`(합성 전용, Git 무시).
  전체 초기화: 해당 앱 폴더에서 `.venv/bin/python -m demo.backend.reset`(확인 `y`, 스크립트에서는 `--yes`; 업로드 복구 저널 폴더는 지우지 않음).
- 담당자 화면용 합성 신청 2건(두배적금): `cd apps/savings-officer && .venv/bin/python -m demo.fixtures.make_samples && .venv/bin/python -m demo.backend.tools.seed_officer_demo`
  (정리 `--clean`). 이 도구는 **시험용 고정 판독(fixture)**으로 시드하므로 그 '정상' 신청의 초본은 PASS로 보입니다 — 실제 업로드가 아닙니다.
  실제 업로드의 초본은 항상 확인필요입니다(D10 보류, [04 S8](04-safety-and-invariants.md)).

### 실서버 연기 시험 (업로드 → 원본 확인 → 실제 ONNX 판독 → 판정)

두 서버를 띄운 뒤:

```bash
apps/savings-officer/.venv/bin/python scripts/e2e_smoke.py        # 기대 마지막 줄: E2E_SMOKE_OK
```

서버마다 신청을 만들고 데모 본인인증(김전북/1999-01-01) 뒤 `handoff/verification/make_upload_set.py`가 만든 합성 초본을 올려 확인합니다:

| 올린 것 | 기대 저장 판정 | 판독 |
|---|---|---|
| `초본-글자층.pdf` | NEEDS_REVIEW, `RESIDENT_ABSTRACT_MANUAL_REVIEW` (D10 보류) | `pdftext` 글자층, 신뢰도 0.95 |
| `초본-스캔.png` | NEEDS_REVIEW, 스캔 안전장치 사유들 + `RESIDENT_ABSTRACT_MANUAL_REVIEW` | `localocr`/`own` (PP-OCRv5 ONNX) |
| 같은 글자층 초본을 **다른 신원(나다른)**의 신청에 | FAIL, `IDENTITY_MISMATCH` (확정 FAIL은 보류하지 않음) | `pdftext` |
| (참고) 같은 **스캔** 초본을 다른 신원의 신청에 | NEEDS_REVIEW, `IDENTITY_UNCERTAIN` + 스캔 사유 + 보류 — 부적합이 아님 | `localocr`/`own`, 신뢰도 0.4: 판독이 불확실하면 본인 불일치를 확정하지 않고 담당자 확인으로 보낸다(설계) |

그리고 신청자 응답 범위(두 사업 모두 `UPLOADED`/`REUPLOAD_REQUIRED`만 — 판독값·담당자 확인 사유·담당자 근거 없음), 원본 접근(소유 신청자·로그인한 담당자 = 올린 파일과
같은 바이트, 다른 신청자·로그인 안 한 담당자 = 거부)을 확인합니다.

### 화면으로 신청 한 건 따라 하기 (두배적금)

1. 합성 파일: `cd apps/savings-officer && .venv/bin/python ../../handoff/verification/make_upload_set.py ../../.run/upload` → `초본-글자층.pdf`,
   `초본-스캔.png`(위 표와 같은 기대). 나머지 칸(건강보험료 납부확인서·자격확인서·자격득실확인서·근로확인서류)은
   `.venv/bin/python -m demo.fixtures.make_samples`가 만드는 `demo/fixtures/samples/S2_*_적합.pdf`(Git에 없음). 실제 OCR에서는 **확인필요가 정상**이고 제출을 막지 않는다.
2. 신청자 화면(5173)에서 데모 본인인증: 이름·생년월일(김전북/1999-01-01), 휴대폰, 서약 체크, 서명.
   같은 서버에서 같은 성명·생년월일·휴대폰 번호로 다시 인증하면 새 신청이 아니라 앞서 만든 신청으로 이어집니다(묶음 A3, [31](31-applicant-bundle-a.md)). 신청을 새로 하나 더 만들려면 휴대폰 번호를 바꿉니다.
3. 서식을 채운다. 제출에 꼭 필요한 것: **서식2**의 전북 최종 전입일·현 직장 입사일(달력에서 연→월→일)과 근로 형태, **서식5** 동의·서명.
4. 서류 업로드 화면에서 **근로유형**을 먼저 고르고, 칸마다 **서류에 적힌 발급일**을 넣은 뒤 파일을 고른다. 신청자에게는 판정 대신 '업로드됨'만 보인다. **제출**한다.
5. 담당자 화면(5174) 목록에는 **제출된 신청만** 보인다. 상세에서 서류별 사유(초본: '주민등록초본 원본 대조 필요(자동 적합 보류)'와 확인 항목)와 원본을 본다.
   어떤 판독기가 읽었는지는 담당자 API로 본다(숫자 id는 화면 주소 `/officer/review/<id>`의 숫자. 제출 전 초안은 404):

   ```bash
   PW=$(grep ^OFFICER_PASSWORD= apps/savings-officer/.env | cut -d= -f2-)
   curl -s -c .run/cj -H 'Content-Type: application/json' -d "{\"password\":\"$PW\"}" http://127.0.0.1:8000/api/officer/login
   curl -s -b .run/cj http://127.0.0.1:8000/api/officer/applications/<숫자 id> \
     | apps/savings-officer/.venv/bin/python -c "import json,sys; [print(d['slot_key'], d['ocr_tier'], d['ocr_engine'], d['status'], d['ocr_confidence']) for d in json.load(sys.stdin)['documents']]"
   ```

   `localocr own` = 서버 안 PP-OCRv5 ONNX, `pdftext pdftext` 또는 `localocr pdftext` = 글자층(OCR 없음, [02 §6](02-ocr-and-document-ai.md#6-담당자에게-보이는-판독-정보)).

**youth**: 화면 <http://localhost:5183>. `cd apps/youth && .venv/bin/python -m demo.backend.tools.seed_application`은 본인인증된 초안의 2단계
(자가진단·서식·동의·서명)만 채웁니다. 담당자 화면에서 보려면 그 신청을 화면에서 서류 업로드·제출까지 진행합니다. 범용 사업은 담당자 화면에서
공고문·서식 초안을 확인·게시한 뒤 신청합니다([youth demo/README](../apps/youth/demo/README.md)).

## 4. 회귀 시험

```bash
scripts/test-all.sh            # 기본 묶음 (약 5~10분)
scripts/test-all.sh --onnx     # + 실제 PP-OCRv5 ONNX 판독 (scripts/onnx_smoke.sh, 기대 ONNX_SMOKE_OK)
scripts/test-all.sh --full     # + 두 백엔드 전체 pytest (scripts/full_pytest.sh all)
```

| 단계 | 하는 일 | 기대 |
|---|---|---|
| 출처·공통 OCR·안전 검사 | `python3 scripts/check_sources.py` — 앱 트리 = 원본 SHA 트리 − 권리 미확정 파일(오프라인 해시 증명, +기록된 합성 대체본·문서 수정만), 뺀 파일이 트리에 없음, 두 앱 공통 OCR `--check`·`--compare`, 모델 고정값, 형제 저장소 경로 없음, 추적 파일 안전 검사 | `SOURCES_OK` |
| CI 필수 백엔드 시험 ×2 | 각 앱에서 `.github/ci/backend.py`(네트워크·임시 폴더 밖 SQLite 차단, `ENGINE_V2_OCR=off`). 임시 폴더는 `.run/` 안에 만들고 바로 지운다(한 번에 1.4~1.8GB) | 실패 0 |
| 프런트 ×3 | officer·youth: `tsc -b`·`build`·`lint`·`.github/ci/frontend.mjs`, applicant: `lint`·`build`·`node --test` | 실패 0 |
| 신청자 공용 디자인 | youth와 savings-applicant 신청자 화면의 공용 디자인 파일이 같은지(`sync-shared-styles.mjs --check`) | `공용 파일이 모두 같습니다.` |
| 합성 대체 자료 | `make_synthetic_assets.py --check` — 서식 PDF 8종×3앱의 쪽 수·크기·합성 표시, 합성 로고 크기 | `SYNTHETIC_ASSETS_OK` |
| 실제 ONNX (`--onnx`) | 두 앱에서 합성 초본 3건을 실제 판독·판정 (§3 연기 시험 표와 같은 기대, 스캔은 ONNX 인식 호출 1회 이상) | `ONNX_SMOKE_OK` |
| 전체 pytest (`--full`, 모델·합성 글꼴 있음) | 앱 하나씩, 중복 잠금·디스크 보호(시작 20GB, 중단 6GB), 종료 시 임시 폴더 정리 | 최종 실행: officer **5836 passed / 2 skipped**, youth **4516 passed / 2 skipped**, 실패 0. skip은 각 앱에 없는 기능. 최신 최종 회귀·실행 구분·한계는 [23](23-final-review-sync.md) |

- 통합 당시 결과와 최신 결과를 구분합니다. 평가 당시 전체 시험·skip 수와 버전은 [13 최종 평가](13-final-quality-evaluation.md), 후속 개선은 [16](16-field-quality-improvements.md), 최종 회귀 실행은 [17](17-final-regression-audit.md)에 구분해 기록합니다.
  R6 때문에 건너뛰던 officer 2건·youth 1건은 직접 작성한 합성 fixture로 복원했습니다. 원본 기관 서식은 필요하지 않습니다.
  합성 글꼴 시험 3건씩도 실행하려면 각 앱 폴더에서 `.venv/bin/python -m engine_v2.tools.fetch_synth_fonts`를 실행해 고정 해시와 고지를 확인합니다.
  모델·글꼴이 없어서 건너뛴 시험을 통과로 세지 않습니다. 해당 사업에 없는 기능 2건씩은 사유를 표시해 skip합니다.
- 전체 시험은 루트 `.run/full-pytest.lock`으로 중복 실행을 거부합니다. 중단하면 자식과 해당 실행의 임시 폴더를 정리합니다.
  잠금이 남으면 `pid`와 실행 여부부터 확인하며, 다른 검증의 임시 폴더를 추측해 삭제하지 않습니다.
- 11-30 교훈: 전체 pytest 한 번이 시험 임시 폴더에 약 12GB(youth 7.5GB)를 남겨 디스크가 가득 찼습니다. `scripts/full_pytest.sh`를 쓰고, 직접 돌릴 때도
  `--basetemp`를 알려진 폴더에 두고 끝나면 지웁니다. 전체 pytest는 한 번에 하나만.
- GitHub Actions(`.github/workflows/monorepo-ci.yml`): PR·main 푸시마다 출처·공통 OCR·안전 검사, 두 백엔드 CI 필수 시험, 세 프런트. 각 앱의
  `.github/ci/`(필수 시험 목록 `backend.py`의 `shared`와 앱별 목록)를 그대로 부릅니다. 새 안전장치 시험은 그 목록에 추가합니다. `engine_v2/tests` 일부 합성 시험도 필수 목록에 있고, 나머지는 `--full`로 확인합니다. `apps/*/.github/workflows/`는 통합 전 원본 저장소용으로 남아 있고 GitHub가 실행하지 않습니다.

### 저장소 밖에서 돌린 검증 (참고)

real PP-OCRv5 ONNX 말뭉치 비교(독립 검토 반례 포함), 실서버 동시 업로드·강제 종료 시나리오, 브라우저 E2E는 개발 기기의 비공개 검증 폴더에서
돌렸고 공개 저장소에 없습니다([09](09-delivery-and-receipt.md)). 다시 만드는 생성기·실행기는 [verification/](verification/README.md)에 있습니다.
판독 코드를 바꿀 때는 최소한 정상 글자층·스캔 초본의 판정이 그대로인지, 안전장치 시험([04](04-safety-and-invariants.md))이 모두 통과하는지 다시 봅니다.

## 5. 모델·공통 코드를 바꿀 때

**모델 교체**(det/rec/사전): 해시가 여러 곳에 고정돼 있습니다.

1. `apps/savings-officer`·`apps/youth`의 `engine_v2/tools/fetch_own_models.py` `ASSETS`(URL·SHA-256) — 둘 다(공통 파일).
2. 두 앱에서 `.venv/bin/python -m engine_v2.tools.common_ocr_parity --write` → manifest `models`와 파일 해시 갱신.
3. `apps/SOURCES.json`의 `models`·`common_ocr_manifest_sha256`, 루트 README·이 허브의 해시 표.
4. `engine_v2/docs/own-ocr.md`의 출처·전처리 설명.
5. `python3 scripts/check_sources.py`, 정상·비정상 합성 말뭉치로 바꾸기 전후 판정 비교, `scripts/full_pytest.sh all`.

**공통 OCR 코드**: 두 앱에 같은 변경 → 양쪽 `--write` → `SOURCES.json`의 manifest 해시 → `scripts/check_sources.py`(COMMON_OCR_IDENTICAL) →
두 앱 전체 pytest. 주석·공백만 바꿔도 같은 절차입니다. **사업별 코드**(manifest 제외 블록, `rules/` 대부분): 그 앱만 바꾸고 그 사업의 시험을 돌립니다.

출처 검사는 **통합 시점만** 확인합니다: 가져온 트리 = 원본 SHA 트리, 그리고 가져온 커밋부터 `apps/SOURCES.json`의
`post_import_changes.commit`(통합 때의 경로·주석 수정 커밋)까지 바뀐 파일이 기록된 목록뿐이고 Python 코드는 AST가 같다는 것. 그 뒤의 `apps/*` 변경은
정상 개발로 보고 막지 않습니다(바뀐 파일 수만 알려 줍니다). 공통 OCR 일치·모델 고정값 검사는 계속 적용됩니다.

## 7. 추가 검증의 재현 범위

평가 결과·분모·실행 버전은 [13](13-final-quality-evaluation.md)과 [16](16-field-quality-improvements.md), 최종 안전성 회귀는 [17](17-final-regression-audit.md)을 봅니다. 새 평가 입력은 같은 저장소에서 생성합니다.

```bash
apps/savings-officer/.venv/bin/python handoff/verification/independent_eval.py generate --out .run/independent-new
apps/savings-officer/.venv/bin/python handoff/verification/independent_eval.py run --app savings-officer --corpus .run/independent-new --output .run/independent-officer-new.jsonl
apps/youth/.venv/bin/python handoff/verification/independent_eval.py run --app youth --corpus .run/independent-new --output .run/independent-youth-new.jsonl
python3 handoff/verification/independent_eval.py summarize .run/independent-officer-new.jsonl .run/independent-youth-new.jsonl
python3 scripts/check_handoff_links.py
python3 -m unittest discover -s scripts/tests -v
```

평가 출력은 덮어쓰지 않습니다. 입력 경로도 새 폴더를 요구합니다. 재생성한 암호화 PDF는 암호화 난수 등으로 파일 해시가 달라질 수 있으므로,
새 실행의 `gold.json`·해시·소스 버전을 함께 보관합니다. 측정된 원본 인스턴스의 해시는 공개 정답 목록에 남아 있습니다.
판정 개선에 이 표본을 사용하면 이후에는 독립 평가셋으로 부르지 말고 새 표본을 고정해야 합니다.

Linux에서는 `git`, `zsh`, Python, 필요한 공유 라이브러리와 해시 잠금이 없는 별도 설치가 필요합니다(Ubuntu 절차는 [30](30-linux-install-and-run.md)). 이번 검증은 Linux arm64의 Python 핵심 경로와
ONNX이며 Linux 전체 개발환경·프런트·배포 승인이 아닙니다. 프로세스 종료 시험을 컨테이너에서 실행하면 `docker run --init`처럼 자식을 수거하는
init가 필요합니다. init 없는 컨테이너에서 이미 종료된 좀비가 `kill(pid, 0)`에 보이는 것을 살아 있는 OCR 작업자로 오인하지 않습니다.
원래 강제 종료 시험은 수정하지 않고 init 환경에서 통과했습니다.

브라우저 검증 도구는 [review_workflow.e2e.mjs](verification/review_workflow.e2e.mjs)입니다. Playwright와 Chromium을 별도 검증 폴더에 준비하고,
`UI_E2E_ACTORS` JSON에 합성 제출 건의 `app`, `port`, `application_id`, `original_document_id`를 지정합니다.
`PLAYWRIGHT_MODULE`은 Playwright의 `index.mjs`, `CHROMIUM_EXECUTABLE`은 브라우저 실행 파일의 절대 경로입니다.
`E2E_OUTPUT_DIR`은 비공개 결과 폴더입니다. 로컬 `.env`의 합성 담당자 자격값만 읽으며, 처리 결과를 저장하지 않습니다.

## 화면 포트 충돌 (2026-12-01)

다른 작업이 5173·5174를 쓰면 해당 서버를 그대로 두고
`APPLICANT_UI_PORT=8273 OFFICER_UI_PORT=8274 scripts/run-savings.sh`로 실행합니다.
API는 기존 프록시와 일치하는 8000을 유지합니다. 종료는 이 clone에서 `scripts/stop.sh savings`입니다.

## 제한된 디스크에서 전체 회귀

기본 `scripts/full_pytest.sh`의 시작 20GiB·중단 6GiB 보호는 유지합니다. 새 합성 clone에서
`PYTEST_ADDOPTS="-o tmp_path_retention_policy=failed" scripts/test-all.sh --onnx` 뒤
`python3 scripts/bounded_full_pytest.py`를 실행하면 통과한 시험의 tmp_path를 즉시 정리합니다.
시작 여유 6.5GiB, 중단 6GiB를 1초마다 확인하고 앱을 순서대로 실행하며 같은 full-pytest 잠금을 씁니다.
각 실행의 자체 basetemp만 종료 뒤 지우고 `.run/bounded-full-*/`의 로그·결과는 보존합니다.
전체 시험 전에 두 앱의 `python -m engine_v2.tools.fetch_synth_fonts`로 고정 SHA/OFL 합성 글꼴을 준비합니다.
