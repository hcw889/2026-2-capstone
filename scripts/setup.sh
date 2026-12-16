#!/bin/zsh
# 전체 개발환경 설정: officer·youth 백엔드 venv(해시 잠금), 세 프런트 npm ci, 합성 개발용 .env.
# 검증 환경: macOS arm64, CPython 3.14, Node 26 (handoff/06). 다른 OS는 잠금 없는 설치(ONIT_UNLOCKED=1)이고, Linux 확인 범위는 handoff/30.
set -eu
source "${0:A:h}/lib.sh"
PY="${PYTHON:-python3.14}"
command -v "$PY" >/dev/null || die "$PY 없음 (CPython 3.14 필요, 다른 실행 파일은 PYTHON=... 로 지정)"
command -v npm >/dev/null || die "npm 없음 (Node 26 검증)"
if [ "$(uname -s)-$(uname -m)" != "Darwin-arm64" ] && [ -z "${ONIT_UNLOCKED:-}" ]; then
  die "해시 잠금은 macOS arm64 전용입니다. 다른 OS에서 잠금 없이 설치하려면 ONIT_UNLOCKED=1 (.github/ci/requirements.txt + engine_v2/requirements.txt, Linux 확인 범위: handoff/30)"
fi
for app in "$OFFICER" "$YOUTH"; do
  print "== ${app:t}: Python venv"
  [ -d "$app/.venv" ] || "$PY" -m venv "$app/.venv"
  if [ -n "${ONIT_UNLOCKED:-}" ]; then
    # CI 목록(.github/ci/requirements.txt = demo/backend/requirements.txt + CI와 같은 pytest·numpy·opencv 판)과 engine_v2.
    # 잠금 파일에는 pytest가 있지만 requirements.txt에는 없어, 빼면 test-all.sh의 백엔드 시험이 돌지 않는다.
    "$app/.venv/bin/python" -m pip install -q -r "$app/.github/ci/requirements.txt" -r "$app/engine_v2/requirements.txt"
  else
    "$app/.venv/bin/python" -m pip install -q --require-hashes --only-binary=:all: -r "$app/demo/backend/locks/macos-arm64-py314.txt"
  fi
  "$app/.venv/bin/python" -m pip check
  if [ ! -f "$app/.env" ]; then
    # 합성 개발용 비밀값을 새로 만든다. 저장소에는 올리지 않는다(.gitignore). 운영 값이 아니다.
    pw=$("$app/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(12))')
    center_pw=$("$app/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(18))')
    secret=$("$app/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(48))')
    sed -e "s|^OFFICER_PASSWORD=.*|OFFICER_PASSWORD=$pw|" -e "s|^OFFICER_SESSION_SECRET=.*|OFFICER_SESSION_SECRET=$secret|" \
        -e "s|^CENTER_ADMIN_PASSWORD=.*|CENTER_ADMIN_PASSWORD=$center_pw|" \
        -e "s|^JBAI_ALLOW_REAL_DOCS=.*|JBAI_ALLOW_REAL_DOCS=false|" "$app/.env.example" > "$app/.env"
    chmod 600 "$app/.env"
    print "   $app/.env 생성 (담당자 비밀번호 = 그 파일의 OFFICER_PASSWORD)"
  fi
done
for app in "$OFFICER" "$YOUTH" "$APPLICANT"; do
  print "== ${app:t}: npm ci"
  (cd "$app/demo/frontend" && npm ci --no-audit --no-fund --loglevel=error)
done
print "설치 끝. 다음: scripts/fetch-models.sh (OCR 모델, 끝나면 해시 확인까지 한다) → scripts/test-all.sh"
