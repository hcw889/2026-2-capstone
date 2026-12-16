# 01 저장소와 아키텍처

[← START HERE](README.md)

## 1. 실행 구성

```mermaid
flowchart LR
    A[신청자 프런트 5173<br/>apps/savings-applicant] -->|/api 프록시| O[officer FastAPI 8000<br/>apps/savings-officer]
    B[담당자 프런트 5174<br/>apps/savings-officer] -->|/api 프록시| O
    O --> OD[(demo/demo.db<br/>demo/storage/)]
    Y[신청자·담당자 프런트 5183<br/>apps/youth] -->|VITE_API_TARGET| U[youth FastAPI 8010<br/>apps/youth]
    U --> UD[(demo/demo.db<br/>demo/storage/)]
```

- **두배적금**: officer 백엔드 하나가 신청자 API와 담당자 API를 모두 제공합니다. applicant 저장소는 프런트만 실행합니다.
  applicant 저장소의 `demo/backend`는 분리 당시의 보존 사본이며 officer 코드와 크게 다릅니다. **실행하지 않습니다**:
  `/api/officer/*`에 담당자 인증이 없고, 시연 고정 판독(fixture)이 파일 이름만으로 결과를 내며, 11-26 이후 안전장치가 없습니다.
  `legacy/capstone-pre-split/`(통합 전 capstone 루트에 있던 분리 전 코드)도 같습니다.
- **youth**: 독립 백엔드·DB입니다. 같은 코드에 두배적금 사업 정의도 들어 있지만(공통 뿌리), youth 서비스가 맡는 것은
  취업지원패키지와 담당자가 공고문으로 만드는 범용 청년사업입니다.
- 포트는 개발 예시입니다. 운영 구성으로 승인된 값이 아닙니다.

## 2. 백엔드 프로세스 안의 구성 (officer와 youth 같음)

| 구성 | 코드 | 하는 일 |
|---|---|---|
| FastAPI 앱 (uvicorn 1 프로세스) | `demo/backend/main.py` | API 라우터, 기동 시 정리 작업(아래) |
| 판독 실행 게이트 | `demo/backend/ocr_gate.py` | 판독 차례 관리: 프로세스당 판독 1건 + 대기 8건, 넘치면 503 `Retry-After` |
| 판독 작업 프로세스 | `demo/backend/ocr_worker.py` | 업로드 파일을 여는 판독을 서버 밖 프로세스에서 실행(기본 `OCR_READ_ISOLATION=process`). 시한 초과면 강제 종료 |
| 판독 계층 | `demo/backend/ocr/` | fixture(서버에서 항상 꺼짐) → 전북AI(설정 시) → LocalOcr(engine_v2) → PdfText → 상용 스텁 |
| Document AI | `engine_v2/` | 쪽 그림 만들기, PP-OCRv5 ONNX 판독, 서류 분류, 서류별 필드·좌표·신뢰도 추출 |
| 서류 판정 | `demo/backend/rules/doc_check.py`, `upload_assessment.py` | 슬롯 기대 서류·발급일·본인·쪽 완결성 등 → PASS / FAIL / NEEDS_REVIEW + 사유 코드 |
| 신청 판정 | `engine/` (`engine_adapter.py`가 연결) | 신청 단위 1·2단계 검사(자격·소득 등) |
| 쓰기 순서·복구 | `application_writes.py`, `upload_journal.py`, `models.py` | 업로드 도착 순서 보장, 파일·DB 쓰기 순서, 강제 종료 잔여물 복구 |
| 사유 투영 | `review_reasons.py`, `api/*` | 신청자에게는 허용된 상태·재업로드 사유만, 담당자에게는 사유·근거 |
| 담당자 AI 종합의견 | `officer_summary.py` | 선택 기능, 판정과 무관. 전북AI 설정이 없으면 꺼짐 |

기동 순서(`main.py` `lifespan`): 엔진 설정을 공고문 값으로 덮어쓰기 → DB 준비 → **업로드 복구 저널 정리**(`upload_journal.recover`)
→ **판독 작업 프로세스 시작**(그 프로세스가 OCR 모델을 미리 불러옴) → (설정 시) 종합의견 작업자. 종료 시 대기 판독을 버리고
작업 프로세스를 끝냅니다.

## 3. 업로드 한 건의 흐름

```mermaid
sequenceDiagram
    participant C as 신청자 화면
    participant API as documents.py
    participant G as ocr_gate
    participant W as ocr_worker 프로세스
    participant R as read_document + doc_check
    participant S as application_writes / DB·저장소
    C->>API: 파일 업로드 (슬롯)
    API->>G: 판독 자리 예약 (가득 차면 503 Retry-After, 저장 안 함)
    G->>W: 격리된 판독 실행 (시한 390초)
    W->>R: 판독 계층 → engine_v2 추출 → 판정
    R-->>API: OcrResult + CheckResult (읽지 못하면 '담당자 확인')
    API->>S: 도착 순서대로, 저널 기록 → 파일 fsync → DB commit → 저널 삭제
    API-->>C: 신청자용 투영 (두배적금: UPLOADED / REUPLOAD_REQUIRED + 허용된 사유)
```

- 판독은 DB 쓰기 예약 **밖**에서만 합니다. 같은 신청의 업로드는 도착 순서대로 저장되고, 교체 업로드는 새 문서 번호를 받습니다.
- 요청이 끊기면(신청자가 창을 닫음) **아직 판독을 시작하지 않은** 업로드는 읽지도 저장하지도 않습니다. 이미 시작한 판독은
  끝까지 읽고 저장합니다(신청 화면이 120초 뒤 포기해도 문서가 저장되게). `OCR_DISCONNECT_STOPS_READ=1`이면 시작한 판독도 멈춥니다.
- 제출 시 서버가 차단 조건을 다시 검사하고, 제출 후에는 서류를 바꿀 수 없습니다(DB 트리거·API 409).
  예외는 하나입니다. 두배적금은 센터가 켠 신청 기간 안이고 담당자 결정·보완 요청이 없으면, 신청자가 마이페이지에서 제출한 서류를 한 칸씩 바꿀 수 있고 그때 판정을 다시 계산합니다([31](31-applicant-bundle-a.md)).
- 담당자는 원본·판독 근거·사유를 보고 메모·결정을 남깁니다. 결정은 Review CAS로 충돌을 막습니다([05](05-api-auth-and-integrity.md)).

## 4. 저장 위치 (각 백엔드 저장소 안, Git에 올리지 않음)

| 위치 | 내용 |
|---|---|
| `demo/demo.db` (+ `-wal`, `-shm`) | SQLite DB: 신청·서류·심사·감사 기록 |
| `demo/storage/documents/<신청번호>/<슬롯>/<uuid>/` | 업로드 원본 |
| `demo/storage.upload-journal/` | 업로드 복구 저널(저장소 **옆**) |
| `engine_v2/models/own/` | OCR 모델 3개(별도 내려받기, 해시 고정) |
| 임시 폴더 `jeonbuk-ocr-reads-<사용자>`, `jeonbuk-application-writes-<사용자>` | 같은 호스트의 여러 서버 프로세스 사이 판독 수·도착 순서 잠금 |

초기화: `python -m demo.backend.reset`은 확인(`y`)을 물은 뒤 DB와 저장소를 지웁니다(합성 환경에서만, 스크립트에서는 `--yes`). 담당자 시연 데이터만 지우려면
`python -m demo.backend.tools.seed_officer_demo --clean`(officer).

## 5. 저장소 사이의 코드 관계

| 관계 | 지키는 방법 |
|---|---|
| officer ↔ youth 공통 OCR(`engine_v2/pipeline/**`, 초본 추출기, `demo/backend/ocr/*`의 공통 블록, `ocr_gate.py`, `ocr_worker.py`, `upload_journal.py`) | `engine_v2/common_ocr_manifest.json` 블록 해시 + CI 시험 `test_common_ocr_parity` ([02 §4](02-ocr-and-document-ai.md#4-공통-ocr-일치-검사-manifest)) |
| officer ↔ youth 사업별 Document AI·규칙 | 일부러 다름. manifest가 '제외 블록'으로 이름만 기록 |
| officer ↔ youth에 같은 내용으로 있으나 manifest 밖 | `review_reasons.py`, `review_revision.py`, 공통 시험 일부, 공통 spec. 바꿀 때 두 저장소를 함께 바꿉니다 |
| applicant `demo/backend` ↔ officer | 관계 없음(보존 사본). applicant 프런트만 officer API에 연결 |
| `legacy/capstone-pre-split/` ↔ 최신 | 관계 없음(분리 전 보관본) |

상세 설계: [unified-backend](../apps/savings-officer/.trellis/spec/backend/unified-backend.md),
[ocr-execution](../apps/savings-officer/.trellis/spec/backend/ocr-execution.md),
[upload-recovery](../apps/savings-officer/.trellis/spec/backend/upload-recovery.md).
