#!/usr/bin/env bash
# 매일 예측 재생성 cron 잡 설치(idempotent). 기본 매일 04:00.
#   설치: bash backend/scripts/install_cron.sh            # 04:00
#         bash backend/scripts/install_cron.sh "30 3 * * *"  # 사용자 지정 스케줄
#   제거: crontab -l | grep -v ramen-forecast-daily | crontab -
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WRAPPER="$SCRIPT_DIR/cron_refresh.sh"
SCHEDULE="${1:-0 4 * * *}"
MARKER="ramen-forecast-daily"
LINE="$SCHEDULE bash $WRAPPER  # $MARKER"

command -v crontab >/dev/null 2>&1 || { echo "crontab 명령이 없습니다. cron 설치 후 재시도하세요."; exit 1; }
chmod +x "$WRAPPER"

# 기존 마커 라인을 제거하고 새 라인 추가(중복 방지)
( crontab -l 2>/dev/null | grep -v "$MARKER" || true; echo "$LINE" ) | crontab -

echo "설치 완료:"
crontab -l | grep "$MARKER"
echo "로그: $(dirname "$SCRIPT_DIR")/data/processed/refresh.log"
