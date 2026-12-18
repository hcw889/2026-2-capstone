#!/bin/zsh
# youth(취업지원패키지·범용 청년사업) 공식 실행: youth API(8010, 실제 OCR) + 신청자·담당자 화면(5183).
# 끄기: scripts/stop.sh youth. 데이터: apps/youth/demo/demo.db·demo/storage/ (합성 전용).
set -eu
source "${0:A:h}/lib.sh"
need_venv "$YOUTH"; [ -f "$YOUTH/.env" ] || die "apps/youth/.env 없음 — scripts/setup.sh"
for p in $YOUTH_API_PORT $YOUTH_UI_PORT; do port_free $p || die "포트 $p 사용 중"; done
(cd "$YOUTH" && .venv/bin/python -c "from engine_v2.tools.fetch_own_models import verify_models; verify_models()") \
  || die "OCR 모델 없음/해시 불일치 — scripts/fetch-models.sh"
mkdir -p "$RUN_DIR"
if [[ -d "$RUN_DIR/youth-forms" ]]; then
  export YOUTH_JOB_TEMPLATE_DIR="$RUN_DIR/youth-forms"
fi
if [[ -n "${YOUTH_JOB_TEMPLATE_DIR:-}" ]]; then
  (cd "$YOUTH" && .venv/bin/python -m demo.fixtures.job_templates --check "$YOUTH_JOB_TEMPLATE_DIR") \
    || die "취업패키지 서식 3종을 확인하세요."
fi
start() { local name=$1 dir=$2; shift 2; (cd "$dir" && nohup "$@" > "$RUN_DIR/$name.log" 2>&1 & print $! > "$RUN_DIR/$name.pid"); }
start youth-api "$YOUTH" .venv/bin/python -m uvicorn demo.backend.main:app --env-file .env --host 127.0.0.1 --port $YOUTH_API_PORT
(export VITE_API_TARGET=http://127.0.0.1:$YOUTH_API_PORT; start youth-ui "$YOUTH/demo/frontend" node node_modules/vite/bin/vite.js --port $YOUTH_UI_PORT --strictPort)
print -n "youth API 준비 대기"
for i in {1..120}; do
  if curl -fsS "http://127.0.0.1:$YOUTH_API_PORT/api/health" 2>/dev/null | grep -q '"worker": *"idle"'; then print " — ok"; break; fi
  [ $i = 120 ] && { print; die "youth API가 준비되지 않음 — $RUN_DIR/youth-api.log"; }
  print -n "."; sleep 2
done
print "youth 화면  http://localhost:$YOUTH_UI_PORT   (담당자 비밀번호: apps/youth/.env 의 OFFICER_PASSWORD)"
