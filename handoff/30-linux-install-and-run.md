# 30 Linux에서 설치·실행 (Ubuntu)

[← START HERE](README.md)

[06 실행과 검증](06-run-and-verify.md)과 루트 README의 빠른 시작은 macOS arm64(CPython 3.14) 기준입니다. 이 문서는 같은 저장소를
**Linux(Ubuntu 24.04 LTS, x86_64)**에 설치하고 시험·실행하는 방법과, Linux에서 실제로 확인한 범위를 적습니다(2026-12-16, main `771c481` 기준).
합성 데이터만 씁니다. 운영 서버 승인 문서가 아닙니다. 운영 OS와 그 OS용 의존성 잠금은 아직 정하지 않았습니다
([12](12-institution-decisions.md)의 D11, [09](09-delivery-and-receipt.md)의 R11).

## 0. Linux에서 확인한 범위

| 언제·어디서 | 환경 | 확인한 것 |
|---|---|---|
| PR·main마다 GitHub Actions | ubuntu-latest x86_64, Python 3.14, Node 26 | 출처·안전 검사, 두 백엔드 CI 필수 시험, 세 프런트. 의존성은 잠금 없이 설치([monorepo-ci.yml](../.github/workflows/monorepo-ci.yml)) |
| 2026-11-30 일회용 컨테이너 | Linux aarch64, Python 3.14.10 | 두 앱 핵심 시험과 실제 ONNX 판독 6/6([13 §6](13-final-quality-evaluation.md#6-전체-시험과-실행-환경)) |
| 2026-11-22부터 팀 VM | Ubuntu 24.04 x86_64, Python 3.12.3, Node 24 | 기관 담당자 체험용 임시 배포를 이 VM에서 운영(구성은 §6) |
| 2026-12-16 이 문서 | 같은 VM에서 GitHub로 새로 받은 사본 두 개 | §1~§6의 명령과 설정을 실행해 확인했습니다(결과와 시험 때 바꾼 점은 §7) |

## 1. 준비물

```bash
sudo apt-get update
sudo apt-get install -y git zsh curl perl xz-utils python3-venv
```

| 꾸러미 | 쓰는 곳 |
|---|---|
| `zsh` | `scripts/*.sh`가 zsh 스크립트입니다. Ubuntu에는 기본으로 없습니다 |
| `python3-venv` | `python3 -m venv`. Ubuntu 24.04의 `python3`는 3.12입니다 |
| `perl` | `scripts/verify-models.sh`가 쓰는 `shasum` |
| `curl`, `xz-utils` | 실행 스크립트의 준비 확인, Node.js 압축 파일 풀기 |

- Python은 3.12 이상이어야 합니다(각 앱 `docs/DEVELOPMENT.md`). Ubuntu 22.04의 기본 3.10은 맞지 않습니다.
  CI와 같은 3.14를 쓰려면 따로 설치하고 `PYTHON=/경로/python3.14`로 줍니다. 이 문서에서는 3.12만 확인했습니다.
- Python 꾸러미는 모두 미리 빌드된 wheel이라 컴파일러가 필요 없습니다. 판독에 쓰는 wheel(onnxruntime·opencv·PyMuPDF)이 `manylinux_2_28`이라
  **glibc 2.28 이상**이어야 합니다(Ubuntu 20.04, Debian 10, RHEL 8 계열 이상). 그 밖에는 기본 라이브러리(libc6·libstdc++6·libgcc-s1·zlib1g)만 씁니다.
- Node.js는 22.13 이상(시험까지 돌리려면 22.18 이상)이어야 하고 CI는 26을 씁니다(각 앱 `docs/DEVELOPMENT.md`). Ubuntu 24.04 apt의
  `nodejs`는 18이라 맞지 않으니 nodejs.org 공식 파일을 씁니다.

```bash
NODE=v26.15.0   # https://nodejs.org/dist/latest-v26.x/ 에 있는 판
curl -fsSLO https://nodejs.org/dist/$NODE/node-$NODE-linux-x64.tar.xz
curl -fsSLO https://nodejs.org/dist/$NODE/SHASUMS256.txt
grep " node-$NODE-linux-x64.tar.xz\$" SHASUMS256.txt | sha256sum -c -
sudo mkdir -p /usr/local/lib/nodejs && sudo tar -xJf node-$NODE-linux-x64.tar.xz -C /usr/local/lib/nodejs
for b in node npm npx; do sudo ln -sf /usr/local/lib/nodejs/node-$NODE-linux-x64/bin/$b /usr/local/bin/$b; done
node --version
```

- 바깥 연결: 설치 때 `github.com`(저장소), `pypi.org`·`files.pythonhosted.org`(Python), `registry.npmjs.org`(npm), `nodejs.org`에,
  모델을 받을 때 `www.modelscope.cn`(det·rec)·`raw.githubusercontent.com`(사전)에 닿아야 합니다. 폐쇄망 설치는 이 문서에서 확인하지 않았습니다.
  모델만은 미리 받은 파일로 넣는 방법이 있습니다(§3).
- 실행 중에는 바깥 연결이 필요 없습니다. 전북AI·LLM은 꺼져 있고, 빌드한 화면은 글꼴·PDF 자원을 모두 안에 담고 있습니다.

## 2. 설치

```bash
git clone https://github.com/zohijin-k/26-2-capstone.git && cd 26-2-capstone
ONIT_UNLOCKED=1 PYTHON=python3 scripts/setup.sh
```

- `ONIT_UNLOCKED=1`: 해시 잠금(`demo/backend/locks/macos-arm64-py314.txt`)은 macOS arm64 전용입니다. Linux에서는 각 앱의
  `.github/ci/requirements.txt`(`demo/backend/requirements.txt` + CI와 같은 pytest·numpy·opencv 판)와 `engine_v2/requirements.txt`로 설치합니다.
  상한이 없는 꾸러미는 그날의 최신판이 들어갑니다. 12-16에는 FastAPI 0.168.1, PyMuPDF 2.2, onnxruntime 1.32.0이 들어와
  잠금 파일의 0.162.2, 2.1, 1.31.1과 달랐습니다.
- `PYTHON=python3`: 기본값 `python3.14`가 Ubuntu 24.04에 없습니다.
- 그 밖의 일(합성 개발용 `.env` 생성, 세 프런트 `npm ci`)은 [06 §1](06-run-and-verify.md#1-설치)과 같습니다.

**판을 잠금 파일에 맞추려면**: 잠금 파일에서 macOS 전용 꾸러미(ocrmac·pyobjc)를 뺀 판 목록을 pip 제약으로 줍니다.
해시까지 확인하는 잠금은 아니지만 macOS에서 전체 시험을 통과한 판과 같아집니다. 운영 서버에는 이쪽을 권합니다.

```bash
mkdir -p .run
grep -v -E '^(ocrmac|pyobjc)' apps/savings-officer/demo/backend/locks/macos-arm64-py314.txt \
  | sed -n 's/^\([A-Za-z0-9._-]*==[^ ]*\).*/\1/p' > .run/linux-constraints.txt
PIP_CONSTRAINT=$PWD/.run/linux-constraints.txt ONIT_UNLOCKED=1 PYTHON=python3 scripts/setup.sh
```

잠금 파일에 없는 꾸러미는 greenlet 하나입니다. SQLAlchemy가 Linux에서만 쓰는 꾸러미라 macOS 잠금에 없고, 그날의 판이 들어갑니다.

## 3. OCR 모델

```bash
scripts/fetch-models.sh      # 기대: 파일 3개 OK, MODEL_PINS_OK, 두 앱 모두 MODELS_MATCH_PINNED
```

폐쇄망에서는 미리 받은 `det.onnx`·`rec.onnx`·`korean_dict.txt`를 `scripts/fetch-models.sh --from <폴더>`로 넣습니다
([06 §2](06-run-and-verify.md#2-ocr-모델-내려받기와-해시-확인), 전달 항목 R4). 해시는 macOS와 같습니다.

## 4. 시험

```bash
scripts/test-all.sh --onnx
```

단계와 기대 결과는 [06 §4](06-run-and-verify.md#4-회귀-시험)와 같습니다. 이 VM(8 vCPU)에서는 백엔드 필수 시험이 오래 걸렸습니다.
두배적금이 19~24분, youth가 32~33분이었고, 묶음 전체는 53~57분이었습니다(사본 두 개를 함께 돌림). macOS 기준(5~10분)보다 훨씬 깁니다.

- 12-16 전의 `scripts/setup.sh`는 잠금 없이 설치할 때 pytest를 넣지 않았습니다. 그래서 두 백엔드 시험이 `No module named pytest`로 실패했습니다.
  지금은 `.github/ci/requirements.txt`를 함께 설치해 CI와 같은 pytest가 들어갑니다. 그 전에 만든 venv는 같은 설치 명령을 한 번 더 실행하면 됩니다.
- 전체 pytest(`--full`, 합성 글꼴 필요)는 이 문서에서 돌리지 않았습니다.

## 5. 개발 서버로 실행

```bash
scripts/run-savings.sh    # 두배적금: API 8000, 신청자 화면 5173, 담당자 화면 5174
scripts/run-youth.sh      # youth: API 8010, 화면 5183
apps/savings-officer/.venv/bin/python scripts/e2e_smoke.py   # 기대 마지막 줄: E2E_SMOKE_OK
scripts/stop.sh
```

- 이 VM에서는 두 API가 8~10초 만에 준비됐고(`ocr.worker: "idle"`), `e2e_smoke.py`는 확인 36개를 9초에 마쳤습니다.
- API와 화면 서버는 모두 `127.0.0.1`에만 열립니다. 다른 PC의 브라우저로 보려면 SSH 포트 전달을 씁니다(이 문서에서는 확인하지 않았습니다).
  `ssh -N -L 5173:localhost:5173 -L 5174:localhost:5174 -L 5183:localhost:5183 <계정>@<서버>`를 실행한 뒤 PC에서 <http://localhost:5173>을 엽니다.
- 화면 개발 서버(vite)는 개발용입니다. 계속 띄워 둘 서버는 §6처럼 빌드한 화면과 웹서버를 씁니다.

## 6. 서버로 계속 띄워 둘 때 (참고)

체험 링크(2026-11-22~)에서 실제로 쓴 구성을 옮깁니다. 운영 보안과 개인정보 처리(담당자별 계정, 접속 기록, 보존·파기, 암호화)는 아직
정하지 않았습니다. 그러니 이 구성을 운영 승인으로 보지 않습니다([08](08-limitations-and-decisions.md), [12](12-institution-decisions.md)).

웹서버 하나가 세 화면의 빌드 파일을 주고, `/api/`로 시작하는 요청만 백엔드로 넘깁니다. 백엔드는 사업마다 하나씩 `127.0.0.1`에서만 돕니다.

| 사이트(호스트 이름) | `/api/*` | 그 밖의 경로 |
|---|---|---|
| 두배적금 신청자 | 두배적금 백엔드(`apps/savings-officer`) | `apps/savings-applicant/demo/frontend/dist` |
| 두배적금 담당자 | 두배적금 백엔드 | `apps/savings-officer/demo/frontend/dist` |
| 청년정책(신청자 `/`, 담당자 `/officer`) | youth 백엔드(`apps/youth`) | `apps/youth/demo/frontend/dist` |

설치는 §2·§3과 같고, 화면은 각 `demo/frontend`에서 `npm run build`로 `dist/`를 만듭니다(Node는 빌드할 때만 필요합니다).
파일이 없는 경로에는 `index.html`을 줍니다(화면 안의 주소). 각 `dist/pdfjs/`(PDF 표시용 wasm·CMap·글꼴)도 그대로 줍니다.

알아 둘 것:

1. **사업마다 백엔드 프로세스 하나.** `uvicorn --workers`를 쓰지 않습니다. 세션이 단일 프로세스를 가정합니다([05](05-api-auth-and-integrity.md)).
2. **https와 쿠키.** 신청자·담당자 쿠키는 요청이 https일 때만 `Secure`가 붙습니다(`demo/backend/api/applications.py`, `demo/backend/officer_auth.py`).
   웹서버가 TLS를 끝내고 `X-Forwarded-Proto`를 넘기면, uvicorn은 `--proxy-headers --forwarded-allow-ips 127.0.0.1`로 같은 기계의 웹서버 값만 믿습니다.
   이 설정 없이 http로 받으면 쿠키에 `Secure`가 빠집니다.
3. **업로드 크기와 응답 시간.** 업로드 요청은 판독이 끝날 때까지 기다립니다. 판독 차례는 최대 90초 기다리고(`OCR_MAX_QUEUE_WAIT_SECONDS`),
   신청 화면은 응답을 120초까지 기다립니다(`demo/backend/ocr_gate.py`). 웹서버의 요청 본문 상한은 넉넉히 두고(체험 링크 50MB),
   백엔드 응답 시한은 120초 이상으로 둡니다. nginx를 쓴다면 기본값(본문 1MB, 응답 60초)을 늘려야 합니다(`client_max_body_size`, `proxy_read_timeout`).
4. **끄기와 재시작.** uvicorn에 SIGTERM을 보내면 판독 작업 프로세스도 함께 정리됩니다. systemd에서는 `KillMode=mixed`로 본 프로세스에 먼저 TERM을 보냅니다.
   강제 종료 뒤 다시 뜰 때는 `upload_journal.recover`가 저널을 근거로 잔여물을 정리합니다([07 §4](07-diagnostics-and-recovery.md#4-강제-종료-뒤-복구)).
5. **임시 폴더.** 판독 1건 제한 잠금(`demo/backend/ocr_gate.py`), 신청 쓰기 잠금(`demo/backend/application_writes.py`), 받는 중인 업로드 파일
   (`demo/backend/api/documents.py`)이 `TMPDIR`(기본 `/tmp`) 아래에 있습니다. 두 백엔드가 같은 임시 폴더를 써야 판독이 두 사업을 합쳐 한 번에 1건으로 묶입니다.
   systemd의 `PrivateTmp=yes`는 서비스마다 `/tmp`를 따로 주므로 켜지 않고, 두 서비스에 같은 `TMPDIR`을 줍니다(아래 예).
6. **메모리.** 쉬고 있는 백엔드 하나가 본 프로세스와 판독 작업 프로세스를 합쳐 약 260~340MB를 씁니다(§7). 판독 중에는 작업 프로세스가
   문서에 따라 1~2GB까지 늘어납니다([판독 자원 상한](../apps/savings-officer/.trellis/spec/backend/ocr-resource-limits.md)). 판독은 한 번에 1건이라
   두 사업을 합쳐도 그만큼입니다. 체험 링크는 RAM 7.7GB VM에서 돌았습니다.
7. **데이터 위치와 백업.** DB와 파일은 코드 폴더 안에 있습니다: `apps/<앱>/demo/demo.db`, `demo/storage/`, `demo/storage.upload-journal/`
   (Git 무시, 옮기는 설정 없음). `git pull`로 코드를 바꿔도 남지만, 기동할 때 표 구조를 고칠 수 있으니 갱신 전에 백업합니다.
   DB는 SQLite 백업 기능으로 복사하고 `demo/storage/`를 함께 복사합니다.

   ```bash
   cd apps/savings-officer && .venv/bin/python -c "import sqlite3; s = sqlite3.connect('demo/demo.db'); d = sqlite3.connect('/srv/onit/backup/savings-demo.db'); s.backup(d); d.close()"
   ```

8. **비밀값.** `setup.sh`가 만든 `.env`의 `OFFICER_PASSWORD`·`OFFICER_SESSION_SECRET`은 합성 개발용 임의 값입니다. 운영 값은 새로 정하고 권한 600으로 둡니다.
   `JBAI_*`는 비워 둡니다.
9. **접속 기록.** uvicorn 접속 기록에는 접속 IP가 남습니다. 체험 링크는 `--no-access-log`로 껐습니다. 남길지와 보존 기간은 기관이 정합니다.

systemd 예입니다. 서비스 계정 `onit`이 `/srv/onit/26-2-capstone`에 §2·§3으로 설치했다고 가정합니다. youth는 이름·폴더·포트(8200)만 바꿔
하나 더 만듭니다. 포트는 개발 스크립트의 8000·8010과 겹치지 않게 했습니다.

```ini
# /etc/systemd/system/onit-savings.service
[Unit]
Description=Onit double savings backend (apps/savings-officer)
After=network.target

[Service]
User=onit
WorkingDirectory=/srv/onit/26-2-capstone/apps/savings-officer
# 두 백엔드가 같은 임시 폴더를 써야 판독이 한 번에 1건으로 묶인다(PrivateTmp를 켜지 않는다).
Environment=TMPDIR=/srv/onit/tmp
ExecStart=/srv/onit/26-2-capstone/apps/savings-officer/.venv/bin/python -m uvicorn demo.backend.main:app --env-file .env --host 127.0.0.1 --port 8100 --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-access-log
KillMode=mixed
TimeoutStopSec=30
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo install -d -o onit -m 700 /srv/onit/tmp
sudo systemctl daemon-reload && sudo systemctl enable --now onit-savings onit-youth
curl -s http://127.0.0.1:8100/api/health     # "status": "ok", ocr.worker "idle"
```

Caddy 예입니다. Caddy가 인증서를 받아 TLS를 끝내고 `X-Forwarded-Proto`를 넘깁니다. 호스트 이름은 예시입니다.

```caddyfile
(common) {
	request_body {
		max_size 50MB
	}
	header {
		X-Content-Type-Options nosniff
		Referrer-Policy same-origin
	}
}

# 두배적금 신청자 화면 → 두배적금 백엔드
savings.example.kr {
	import common
	handle /api/* {
		reverse_proxy 127.0.0.1:8100
	}
	handle {
		root * /srv/onit/26-2-capstone/apps/savings-applicant/demo/frontend/dist
		try_files {path} /index.html
		file_server
	}
}

# 두배적금 담당자 화면 → 두배적금 백엔드
officer.example.kr {
	import common
	handle /api/* {
		reverse_proxy 127.0.0.1:8100
	}
	handle {
		root * /srv/onit/26-2-capstone/apps/savings-officer/demo/frontend/dist
		try_files {path} /index.html
		file_server
	}
}

# 청년정책 신청자(/)·담당자(/officer) 화면 → youth 백엔드
youth.example.kr {
	import common
	handle /api/* {
		reverse_proxy 127.0.0.1:8200
	}
	handle {
		root * /srv/onit/26-2-capstone/apps/youth/demo/frontend/dist
		try_files {path} /index.html
		file_server
	}
}
```

## 7. 이 문서를 확인한 결과 (2026-12-16)

팀 VM(Ubuntu 24.04.5 LTS x86_64, 8 vCPU, RAM 7.7GB, Python 3.12.3, Node 24.22.3, zsh 5.9)에서 GitHub로 새로 받은 사본 두 개로 확인했습니다.
하나는 잠금 없는 기본 설치, 하나는 판 고정 설치입니다. 서버 확인(§5·§6)은 판 고정 설치로 했습니다.

| 단계 | 결과 |
|---|---|
| §1 준비물 | 이 VM에는 zsh만 없어 새로 설치했습니다. 설치된 wheel이 쓰는 시스템 라이브러리는 libc6·libstdc++6·libgcc-s1·zlib1g뿐이었습니다(`ldd`) |
| §1 Node.js 공식 파일 | v26.15.0 파일의 SHA-256 확인, 풀기, `node --version`(임시 폴더에서. 이 VM의 Node는 24.22.3) |
| §2 기본 설치 | 1분 9초(pip 캐시 있음). 두 venv `pip check` 통과, 세 프런트 `npm ci` |
| §2 판 고정 설치 | 1분 16초. 잠금 파일의 49개 판과 모두 같았고, 그 밖에는 greenlet과 pip만 있었습니다 |
| §3 모델 | 공개 주소에서 받기 5초, `--from` 0.5초. 두 앱 모두 `MODELS_MATCH_PINNED` |
| §4 `test-all.sh --onnx`(기본 설치) | 9단계 모두 PASS. 백엔드 CI 필수 시험 officer 1,338 passed / 2 skipped, youth 1,197 passed / 2 skipped. 세 프런트 타입·build·lint와 Node 시험(officer 97, youth 167, applicant 120) 통과. 실제 ONNX 6/6(`ONNX_SMOKE_OK`). 53분(다른 시험과 함께 돌림) |
| §4 `test-all.sh --onnx`(판 고정 설치) | 9단계 모두 PASS. 백엔드 CI 필수 시험 officer 1,338 passed / 2 skipped, youth 1,197 passed / 2 skipped. 프런트와 실제 ONNX는 기본 설치와 같은 결과. 57분 |
| §5 개발 서버 + `e2e_smoke.py` | API 준비 8~10초, 확인 36개 `E2E_SMOKE_OK`, `stop.sh` 뒤 남은 프로세스 없음 |
| §6 화면 빌드 | 세 화면 각 4~6초 |
| §6 systemd | 위 예에서 경로·계정과 포트(`e2e_smoke.py`가 쓰는 8000·8010)만 바꾼 단위 파일로 확인. `systemd-analyze verify` 통과. 두 서비스로 띄워 `e2e_smoke.py` 36개 통과, 잠금 폴더가 지정한 `TMPDIR`에 생김. 쉬는 서비스 하나 261MB. 정지 0.4초에 정상 종료(남은 프로세스 없음). 본 프로세스를 강제 종료하면 3초 뒤 다시 뜨고, 이전 판독 작업 프로세스는 남지 않음 |
| §6 Caddy | 위 예 그대로 `caddy validate` 통과(Caddy 2.11.9). 호스트 이름만 127.0.0.1의 포트로 바꾸고 로컬 인증서로 띄워 화면·화면 안 주소·`/api`·`/officer`·`pdfjs` wasm(`application/wasm`)을 확인. 신청자·담당자 쿠키에 `Secure`가 붙고, 백엔드에 http로 바로 붙으면 빠짐. 60MB 본문은 413 |

확인하지 않은 것: 빈 Ubuntu에 준비물부터 설치하기(이 VM에는 zsh 말고는 이미 있었음), Linux x86_64의 Python 3.14, 전체 pytest(`--full`),
nginx, 폐쇄망 설치, SSH 포트 전달, 브라우저 화면 검사, 운영 보안·부하.

## 8. 남은 것

- Linux용 해시 잠금(R11)은 없습니다. 운영 OS와 Python 판이 정해지면 그 환경에서 만듭니다. 지금은 macOS 잠금의 판을 제약으로 쓰는 방법(§2)까지입니다.
- 운영 서버 OS, 담당자별 계정·권한, 감사 추적은 기관 결정입니다(D11, [12](12-institution-decisions.md)).
