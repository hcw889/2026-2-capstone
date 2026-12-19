# 34. 전북청년허브센터·취업지원패키지 서버 연동 인수인계

**수신** 서버 연동·운영을 맡는 개발사 기술 담당자

**최초 전달본 기준** 2026-12-18 · [통합 저장소](https://github.com/zohijin-k/26-2-capstone) · [PR #135](https://github.com/zohijin-k/26-2-capstone/pull/135) · `0f9c11d1013637e2e173f674603065a103d01eb1`

**후속 변경** [PR #137](https://github.com/zohijin-k/26-2-capstone/pull/137) · [병합본 bd6afd9](https://github.com/zohijin-k/26-2-capstone/commit/bd6afd97d07e5783c79f8138ad9b3e5dcd7ab75c)

기존 전달본에는 선정·반려 결과를 회수하는 기능이 없습니다. 이 기능을 연동할 때는 프론트엔드와 백엔드를 같은 후속 버전으로 맞추고, 격리한 검수 환경에서 기존 심사 행이 그대로 남으며 `Review.decision_history_json`이 비어 있어도 열리는지 확인합니다. 최초 전달본의 검증 기록은 아래에 그대로 남겼습니다.

허브센터 사업 관리, 취업패키지 심사, 신청자 화면은 **하나의 웹 빌드와 하나의 youth API**를 사용합니다. 이미 홈페이지가 있다면 아래 경로를 같은 호스트에 연결하세요. 두배적금은 별도 서비스입니다. 코드와 모델은 [설치 절차](#2-검수-서버-준비)에 따라 준비하고, 가상 신청으로 [인수 검수표](#5-인수-검수표)를 확인합니다.

> **실데이터 연결 전 확인**
>
> 현재는 담당자 공용 비밀번호와 8시간 세션을 사용합니다. 허브센터에서 취업패키지 심사 메뉴를 숨기고 범용 심사 API가 해당 사업을 거부해도, 같은 세션으로 전용 담당자 주소에 직접 접근할 수 있습니다. 역할·지역 선택만으로 개인별 권한을 검증할 수 없습니다. 기관과 담당자별 인증, 사업·관할별 서버 권한 및 감사 기록 범위를 확정하고 검증한 뒤 실제 신청을 받으세요. 신청자 본인인증도 시연용입니다.

## 1. 연결할 화면과 API

| 같은 도메인 내 경로 | 연결 대상과 확인할 동작 |
|---|---|
| `/officer/programs` | 허브센터 사업 목록. 취업패키지도 표시하며 신청·검토 대기 건수를 보여줍니다. |
| `/officer/programs/new` | 새 사업 공고문과 서식 등록. 담당자가 분석 초안과 기준을 확인한 뒤 게시합니다. |
| `/officer/programs/{id}?tab=info` | 사업 정보. 취업패키지는 정보와 설정만 열립니다. 설정에서 기간·안내문을 바꾸면 신청자 화면에 반영됩니다. |
| `/officer/programs/{id}/applications/{applicationId}` | 허브센터에서 새로 등록한 사업의 심사 상세. 취업패키지 번호로 접근하면 사업 정보가 열립니다. |
| `/officer` | 취업패키지 전용 심사. 신청·선정·보완요청·반려, 서류 확인, 엑셀 저장. 다른 사업 메뉴는 없습니다. |
| `/` 및 `/programs/{id}` | 신청자 사업 찾기와 공고 상세. 시연 환경의 취업패키지는 `/programs/1`입니다. 새 설치에서는 `GET /api/postings` 응답의 사업 ID를 확인하세요. |
| `/api/*` | FastAPI로 전달합니다. `/api` 접두사를 유지합니다. API 오류에 HTML을 반환하지 않습니다. |

기존 문서의 ‘범용 AI’는 이 문서에서 **허브센터 사업 관리**로 부릅니다. `/officer/programs/1`은 취업패키지 전용 심사 링크로 사용하지 마세요. `?mock=1`도 실제 백엔드를 호출합니다. 검수에는 데이터와 파일 저장소를 분리한 별도 환경을 사용합니다.

### 취업패키지 결정 회수 (#137 이후)

전용 심사 화면이 `POST /api/officer/applications/{application_id}/reopen`으로 `role`, `reason`(공백 제거 후 1~300자), `expected_revision`을 전달합니다. 같은 처리 역할인지 확인하고 현재 버전과 일치할 때만 회수합니다. 이전 보완 요청은 제출 여부와 관계없이 이력으로 옮깁니다. 보완한 값과 원본은 유지하고 요청은 다시 열지 않습니다. 심사 상태 변경은 외부 송금을 취소하지 않습니다.

### 보완 요청 이력과 재검토

[PR #138](https://github.com/zohijin-k/26-2-capstone/pull/138) · [병합본 841ed53](https://github.com/zohijin-k/26-2-capstone/commit/841ed537f4976fcad926e6a43715cf3923fb3b38)

최초 전달본에는 보완 요청 취소와 제출 후 재검토 흐름이 없습니다. 프론트엔드와 백엔드를 함께 갱신합니다. 제출한 건은 **보완요청 → 제출 완료**에서 재검토합니다. 취소한 요청은 **신청** 탭으로 돌아가며 최초 순번을 유지합니다.

#### 종료된 보완 요청 조회

담당자 상세 응답에서 `supplement`가 비어 있으면 `closed_supplement_history`에 이전 요청을 최신순으로 제공합니다. 현재 요청이 있으면 기존 `supplement.history`에만 이전 요청을 담습니다. 이력 조회에는 추가 DB 변경이 필요 없습니다. 신청자 응답에는 담당자 전용 이력과 내부 메모를 포함하지 않습니다.

#### 미제출 보완 요청 취소

전용 담당자 화면에서 `POST /api/officer/applications/{application_id}/supplement-request/withdraw`로 요청 당시의 `role`, 취소 사유 `reason`(공백 제거 후 1~300자), 상세 조회 시 받은 `expected_revision`을 보냅니다. 시군 또는 도 역할에서 보낸 요청 중 미제출 건만 취소할 수 있습니다. 기한이 지난 건도 포함합니다. 신청번호와 최초 순번은 바뀌지 않습니다.

기존 `Review.supplement_history_json`에 요청과 취소 시각·역할·사유를 함께 저장합니다. 마이페이지는 `supplement_withdrawn`이 참이면 추가 제출이 필요 없다고 안내하며 새 요청이 도착하면 새 안내로 교체합니다. 외부 알림 발송은 연동하지 않았습니다. 공용 로그인 환경에서는 화면에서 선택한 역할을 대조하므로 운영 시 담당자별 인증과 관할 검증을 별도로 연동하세요.

## 2. 검수 서버 준비

### 소스와 빌드

저장소 전체를 받아 기준 커밋과 대조합니다. 기존 설치와 분리한 새 작업 폴더에서 실행하세요. 아래는 Linux에서 youth만 준비하는 예입니다. 저장소 CI 기준은 Python 3.14와 Node 26입니다. 대상 OS에서 패키지 설치와 테스트를 거쳐 확정한 버전을 기록하세요.

```bash
# 통합 저장소 루트에서 시작
git rev-parse HEAD
cd apps/youth
python3 -m venv .venv
.venv/bin/python -m pip install -r .github/ci/requirements.txt -r engine_v2/requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m engine_v2.tools.fetch_own_models
.venv/bin/python -c 'from engine_v2.tools.fetch_own_models import verify_models; verify_models()'
(cd demo/frontend && npm ci && npm run build)
```

- 모델은 Git에 포함되지 않습니다. 망 분리 환경은 `engine_v2/models/own/`에 검증된 `det.onnx`, `rec.onnx`, `korean_dict.txt`를 공급한 뒤 다운로드 명령을 생략하고 해시 검증을 실행합니다. [모델 기준값](../apps/youth/engine_v2/tools/fetch_own_models.py)
- CI는 가상 스캔 시험의 호환성을 위해 PyMuPDF 2.2를 사용합니다. macOS용 잠금 파일은 2.1이므로 Linux 설치에 혼합하지 마세요. 2.3으로 변경할 때는 가상 PDF의 내부 이미지 이름을 포함해 회귀시험을 다시 수행합니다.
- 서식과 로고는 합성 대체본입니다. 승인받은 미작성 신청서·동의서·면접확인서 순서의 3쪽 PDF는 아래와 같이 별도 폴더에 설치합니다. 실행 환경의 `YOUTH_JOB_TEMPLATE_DIR`에도 같은 절대 경로를 지정합니다. 경로를 지정하지 않으면 합성 서식이 사용됩니다.

```bash
# apps/youth에서 실행. 실제 승인된 빈 서식 경로로 변경
.venv/bin/python -m demo.fixtures.job_templates --install /srv/input/blank.pdf /srv/youth/forms
.venv/bin/python -m demo.fixtures.job_templates --check /srv/youth/forms
```

### 실행 환경

| 항목 | 개발사가 준비할 값 또는 확인할 사항 |
|---|---|
| `OFFICER_PASSWORD`, `OFFICER_SESSION_SECRET` | 검수 환경용 비밀번호와 독립된 임의 서명 키. 둘 중 하나가 없으면 담당자 인증이 503을 반환합니다. |
| `ENGINE_V2_OCR` | 로컬 모델을 쓸 때 `own`. 모델 해시 검증 후 기동합니다. |
| 외부 OCR·LLM | 기본 검수는 `JBAI_API_KEY`를 비우고 `JBAI_ALLOW_REAL_DOCS=false`, `LLM_PROVIDER=none`, `PROGRAM_LLM_PROVIDER=none`, `PROGRAM_LLM_ENABLED=false`로 진행합니다. |
| 시간과 임시 저장소 | 날짜 경계는 한국 시간으로 검수합니다. `TZ=Asia/Seoul`을 적용하고 쓰기 가능한 임시 디렉터리를 확보하세요. 같은 서버의 두배적금과 OCR 대기열을 공유할 경우 두 서비스의 `TMPDIR`과 잠금 접근 권한을 맞춥니다. |

비밀값은 서버에서 별도로 발급합니다. 아래 예의 `/etc/youth/service.env`는 서비스 계정만 읽을 수 있도록 준비한 설정 파일입니다. 소스·배포 ZIP·프런트 빌드에 포함하지 않습니다.

## 3. 웹서버와 백엔드 연결

웹서버가 HTTPS를 처리하고 같은 장비의 API에 전달하는 예입니다. 포트 8200은 내부 예시입니다. 서비스 관리자의 작업 경로는 `apps/youth`로 지정합니다.

```bash
.venv/bin/python -m uvicorn demo.backend.main:app \
  --env-file /etc/youth/service.env --host 127.0.0.1 --port 8200 \
  --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-access-log
```

로그인 제한과 로그아웃 상태 일부가 프로세스 메모리에 있습니다. 현재 구성은 API 프로세스 한 개를 전제로 합니다. 복제본을 늘리기 전에 인증 상태, 파일 저장소, SQLite 쓰기 및 OCR 잠금을 재설계하고 동시성 시험을 수행하세요.

아래는 Nginx의 HTTPS `server` 블록에 넣을 예시입니다. 빌드한 `demo/frontend/dist/`의 **내용 전체**를 `/srv/youth/web/`에 배치합니다. `pdfjs/`도 포함합니다. API가 다른 장비에 있으면 upstream 주소와 신뢰할 프록시 IP를 함께 변경합니다.

```nginx
root /srv/youth/web;
location /api/ {
    proxy_pass http://127.0.0.1:8200;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_cache off;
    client_max_body_size 50m;
    proxy_read_timeout 150s;
}
location /assets/ { try_files $uri =404; }
location /pdfjs/ { try_files $uri =404; }
location / { try_files $uri $uri/ /index.html; }
```

- 위 예시는 도메인 루트 배치를 가정합니다. 하위 경로에만 배치하려면 라우팅과 정적 자원·API 경로를 함께 수정해야 합니다. `VITE_API_TARGET`은 개발 서버에서만 사용합니다.
- 50MB는 요청 전체의 예시 한도입니다. 서식 여러 개를 한 번에 올리면 합계가 커질 수 있습니다. 413 발생 시 프록시 한도와 앱의 개별 파일 한도를 구분하세요. 504 발생 시 OCR 대기 시간과 프록시 응답 제한을 확인합니다.
- HTTPS에서 신청자와 담당자 쿠키의 `Secure` 적용을 확인합니다. 프록시와 모니터링 도구에 신청 내용, 검색어, 쿠키, 파일 원문을 남기지 않도록 설정하고 API·원본·엑셀의 공유 캐시를 끕니다.

## 4. 데이터 보관과 복구

아래는 `apps/youth` 기준 고정 경로입니다. 새 버전 배치 시 이 경로가 빈 폴더로 교체되지 않도록 영속 저장소를 연결하세요. 웹 공개 디렉터리에는 프런트 빌드 파일만 둡니다.

| 경로 | 용도 |
|---|---|
| `demo/demo.db` | SQLite 신청·사업·처리 이력. 기동 시 스키마 변경과 기본 사업 등록이 실행될 수 있습니다. |
| `demo/storage/` | 제출 원본과 사업 서식 등 파일 |
| `demo/storage.upload-journal/` | 중단된 업로드 복구 기록. 시작 시 복구 코드가 실행됩니다. |

1. 변경 전 신규 쓰기를 멈추고 정상 종료합니다. 승인된 관리자가 같은 시점의 SQLite 백업과 파일·저널 스냅샷, 기존 코드 버전, 서식·설정 버전을 확보합니다.
2. 검수 환경에서 재기동 뒤 가상 신청과 첨부가 유지되는지 확인합니다. 오류가 나면 신규 쓰기를 중단하고 변경 뒤 접수된 내역을 먼저 대조합니다.
3. 스키마가 변경되었으면 이전 코드만 되돌리지 마세요. 검증된 복구본을 격리 환경에서 먼저 복원해 원본 연결과 처리 이력을 확인하고, 기관 승인 후 전환합니다. [장애 복구 안내](07-diagnostics-and-recovery.md)

## 5. 인수 검수표

먼저 인증정보 없이 API와 웹서버 연결을 확인합니다. 아래 주소는 검수용 도메인으로 바꿔 사용합니다.

```bash
base=https://youth.example.org
curl -fsS "$base/api/health"
curl -sS -o /dev/null -w '%{http_code}\n' "$base/api/officer/postings"
for route in /officer/programs /officer /; do
  curl -fsS -o /dev/null -w '%{http_code} %{url_effective}\n' "$base$route"
done
```

화면 요청의 200 응답은 HTML 전송만 확인합니다. 브라우저에서 실제 메뉴, PDF 표시, 신청과 보완 동작도 확인하세요. 검수 결과에 대상 커밋, OS·패키지 버전, 검수 일시와 성공·실패를 기록하세요. 아래 항목은 인수 서버에서 가상 자료로 확인할 기준입니다.

| 검수 항목 | 통과 기준 |
|---|---|
| 상태 점검 | `GET /api/health`가 200과 JSON `status=ok`를 반환합니다. 기본 격리 구성에서 기동 완료 후 유휴 상태는 `ocr.worker=idle`입니다. |
| 화면·인증 | 허브센터, 전용 담당자, 신청자 링크를 직접 열고 새로고침해도 화면이 열립니다. 비로그인 상태의 `GET /api/officer/postings`는 401을 반환합니다. |
| 허브센터 | 취업패키지 신청 수와 검토 대기가 표시됩니다. 취업패키지에 신청 목록·채점·결정 메뉴가 없습니다. 신규 등록 사업은 심사로 이동합니다. |
| 취업패키지 | 전용 화면에 사업 등록·다른 사업 메뉴가 없습니다. 초본만 OCR을 적용하고 나머지 증빙은 필수 첨부와 파일 형식을 확인합니다. 여러 장의 합본과 항목별 원본 전환을 확인합니다. |
| 보완 | 요청 후 마이페이지에서 일부 값이나 파일만 수정합니다. 재제출해도 신청번호와 최초 순번, 요청 이력, 원본 서명을 유지합니다. 보완요청 탭에서 제출 전·제출 완료·기한 지남을 구분해 조회합니다. 제출 완료 건은 같은 탭에서 재검토하고 최종 선정·반려 시 해당 탭으로 이동합니다. |
| 엑셀 | 현재 탭과 전체 상태 저장 모두 관할·검색·기간을 유지하고 신청 취소 건을 제외합니다. 보완 상태 필터는 현재 탭 저장에만 적용합니다. 신청번호당 한 행, 신청인 기준 정렬, 계좌번호의 앞자리 0과 하이픈, 보완 후 값, 숫자형 지급액을 확인합니다. 반려 건을 포함한 지급액은 한도 적용 후 회차별 예정액 합계입니다. 실제 송금 여부는 별도 확인합니다. |
| 결정 회수 (#137 이후) | 가상 선정·반려 건을 기존 처리 역할에서 사유와 함께 신청 상태로 되돌립니다. 기존 결과·시각·역할·사유가 이력에 남고 보완요청은 별도 전송하는지 확인합니다. 다른 역할과 오래된 버전의 요청은 거부해야 합니다. |
| 보완 이력 조회 (#138 이후) | 가상 신청에 보완을 한 번 제출하고 다음 요청은 미제출로 둡니다. 선정·반려 직후와 회수 후 모두 담당자의 ‘이전 보완 요청’에서 두 건과 첫 제출 원본을 확인합니다. 새 요청을 보내면 이전 두 건이 한 번씩만 표시되고 마이페이지에서는 새 요청만 열려야 합니다. |
| 보완 요청 취소 | 두 창에서 같은 가상 요청을 엽니다. 취소가 먼저 저장되면 이전 창의 제출이 거부되고, 제출이 먼저 저장되면 이전 창의 취소가 거부됩니다. 두 경우 모두 두 번째 요청은 409입니다. 취소 사유는 담당자에게만 표시됩니다. |
| 복구 | 재기동 후 가상 신청 원본과 이력이 유지됩니다. 다른 신청자의 원본 접근 및 오래된 버전의 중복 결정을 차단합니다. |

취업패키지 엑셀의 열 순서는 신청번호, 시군, 접수일시, 구분, 신청인, 은행, 계좌번호, 지급액, 처리 상태, 보완 상태입니다. 구분에는 지원 항목과 회차를 모으고 지급액은 각 회차의 `granted_amount`를 합산합니다. 엑셀에는 읍면동을 포함하지 않습니다.

**기존 검증 범위** PR #135와 병합 후 main에서 각각 검사 8개가 통과했습니다. 시연 서버의 적용 커밋과 API·공개 경로 및 새 정적 파일을 확인했습니다. 신청·심사 기능은 격리한 가상 자료로 검증했습니다. 이 기록은 개발사 환경의 인수 시험이나 기관의 운영 승인을 대신하지 않습니다.

## 6. 운영 전 협의와 코드 위치

기관과 개발사는 본인확인 연계, 개인별 계정·사업별 접근 권한, 원본 다운로드와 엑셀 반출 기록, 보존·파기 기간, 암호화와 복구 책임을 확정해야 합니다. 실제 서류와 서버 DB는 별도 승인 없이 인수 자료에 포함하지 않습니다. [기관 결정 목록](12-institution-decisions.md)과 [서식·로고·모델·라이선스](10-rights-and-licences.md)도 함께 확인하세요.

| 변경 또는 점검할 항목 | 구현 위치 |
|---|---|
| 허브센터와 전용 심사 분기 | [ProgramWorkspace.tsx](../apps/youth/demo/frontend/src/pages/officer/ProgramWorkspace.tsx) · [관리 탭](../apps/youth/demo/frontend/src/pages/officer/officer-shell-context.ts) |
| 로그인·세션, 범용 심사 제한 | [officer_auth.py](../apps/youth/demo/backend/officer_auth.py) · [generic_officer.py](../apps/youth/demo/backend/api/generic_officer.py) |
| 사업·심사·보완 | [postings.py](../apps/youth/demo/backend/api/postings.py) · [officer.py](../apps/youth/demo/backend/api/officer.py) · [supplements.py](../apps/youth/demo/backend/api/supplements.py) |
| 엑셀·최신 제출값 | [officer_export.py](../apps/youth/demo/backend/api/officer_export.py) · [job_fields.py](../apps/youth/demo/backend/job_fields.py) |
| 기동·저장·복구 | [main.py](../apps/youth/demo/backend/main.py) · [models.py](../apps/youth/demo/backend/models.py) · [upload_journal.py](../apps/youth/demo/backend/upload_journal.py) |

[개발 환경 재현](../apps/youth/docs/DEVELOPMENT.md) · [Linux 검증 이력과 서비스 예시](30-linux-install-and-run.md) · [전체 인수인계 색인](README.md)
