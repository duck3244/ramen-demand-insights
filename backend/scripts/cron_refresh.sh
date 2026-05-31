#!/usr/bin/env bash
# 매일 예측 재생성 (cron 진입점).
#   - flock으로 중복 실행 방지(이전 작업이 길어지면 이번 회차는 skip)
#   - conda 환경(py311_pt) 활성화 후 backend/에서 eval_kati 실행
#   - 타임스탬프 로그를 data/processed/refresh.log 에 누적
# crontab 설치는 install_cron.sh 참고.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$(dirname "$SCRIPT_DIR")"          # scripts/ 의 상위 = backend/
LOG_DIR="$BACKEND/data/processed"
LOG="$LOG_DIR/refresh.log"
LOCK="$LOG_DIR/refresh.lock"

mkdir -p "$LOG_DIR"

# 중복 실행 방지(비차단). 이미 돌고 있으면 조용히 종료.
exec 9>"$LOCK"
if ! flock -n 9; then
  echo "$(date '+%F %T') [skip] 이미 실행 중" >>"$LOG"
  exit 0
fi

# conda 활성화 (miniconda 경로는 환경에 맞게 조정)
CONDA_SH="${CONDA_SH:-$HOME/miniconda3/etc/profile.d/conda.sh}"
if [ -f "$CONDA_SH" ]; then
  # shellcheck disable=SC1090
  source "$CONDA_SH"
  conda activate py311_pt
fi

cd "$BACKEND" || { echo "$(date '+%F %T') [error] backend cd 실패" >>"$LOG"; exit 1; }

echo "$(date '+%F %T') [start] python -m scripts.eval_kati" >>"$LOG"
if python -m scripts.eval_kati >>"$LOG" 2>&1; then
  echo "$(date '+%F %T') [done]  forecast_kati.csv / backtest_kati.json 갱신" >>"$LOG"
else
  rc=$?
  echo "$(date '+%F %T') [error] eval_kati exit=$rc" >>"$LOG"
  exit "$rc"
fi
