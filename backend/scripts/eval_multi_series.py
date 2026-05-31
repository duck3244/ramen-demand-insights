"""글로벌 다계열 모델 평가 — P3 '다품목(SKU)/다국가 확장' 엔진 검증.

여러 관련 시계열을 한 글로벌 모델로 공동 학습(ForecasterRecursiveMultiSeries)하는 것이
계열별 독립(local) 모델보다 나은지 롤링 백테스트로 비교한다.

패널 선택(real-if-available):
  1) data/raw/ramen_export_by_nation.csv (국가별 라면 수출 패널) — 있으면 실측.
     ※ KATI 국가별 수집기(`monthlyPerformanceByNation`)는 reverse-engineering 미완 →
       현재 기본은 (2)로 동작. 국가 패널 확보 시 같은 엔진으로 자동 실측 전환.
  2) data/raw/global_ramen_trend.csv (해외 검색 키워드 3종) — 실데이터 데모.
     검색 키워드 공동 예측은 Stage1(exog 예측)을 글로벌로 대체하는 경로의 타당성 검증이기도 하다.

실행:  python -m scripts.eval_multi_series
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from skforecast.exceptions import IgnoredArgumentWarning

    warnings.simplefilter("ignore", IgnoredArgumentWarning)
except Exception:  # noqa: BLE001
    pass

from src import config  # noqa: E402
from src.collectors import kati_export  # noqa: E402
from src.forecasting import multi_series  # noqa: E402
from src.utils.io import save_df  # noqa: E402

FROM_YEAR, TO_YEAR = 2016, 2024
HORIZON, N_FOLDS, STEP, LAGS = 12, 8, 3, 12
NATION_CACHE = "ramen_export_by_nation"


def _load_panel() -> tuple[pd.DataFrame, str]:
    """KATI 국가별 라면 수출 패널(실데이터) — 라이브 수집 → 캐시 → 검색키워드 폴백."""
    print("[kati] 국가별 라면 월별 수출 패널 수집 중(주요 수출국)...")
    try:
        df = kati_export.fetch_export_panel(from_year=FROM_YEAR, to_year=TO_YEAR)
    except Exception as exc:  # noqa: BLE001
        print(f"[kati] 라이브 수집 실패({exc}).")
        df = pd.DataFrame()
    if not df.empty:
        save_df(df, NATION_CACHE)
        return df.asfreq("MS"), "KATI 국가별 라면 수출(실데이터)"

    cache = config.RAW_DIR / f"{NATION_CACHE}.csv"
    if cache.exists():
        print("[kati] 라이브 실패 → 캐시 사용.")
        df = pd.read_csv(cache, index_col=0)
        df.index = pd.to_datetime(df.index)
        return df.asfreq("MS"), "KATI 국가별 라면 수출(캐시)"

    print("[kati] 국가 패널 수집 불가 → 검색 키워드 패널로 폴백(데모).")
    df = pd.read_csv(config.RAW_DIR / "global_ramen_trend.csv", index_col=0)
    df.index = pd.to_datetime(df.index)
    return df.asfreq("MS"), "해외 검색 키워드 3종(폴백·데모)"


def main() -> None:
    print("=" * 74)
    print(" 글로벌 다계열 모델 평가 — global(공유) vs local(계열별 독립)")
    print("=" * 74)

    panel, label = _load_panel()
    print(f"[data] 패널: {label}")
    print(f"       {panel.shape[1]}계열 × {len(panel)}개월 | 계열={list(panel.columns)}\n")

    print(f"[eval] {HORIZON}개월 horizon · {N_FOLDS}폴드·refit {STEP}개월 롤링 백테스트")
    res = multi_series.backtest_global_vs_local(
        panel, horizon=HORIZON, n_folds=N_FOLDS, lags=LAGS, step=STEP)

    print(f"       (폴드 {res['folds']}개 · 계열별 평균 MAPE)\n")
    print(f"       {'계열':<16} {'global':>9} {'local':>9}   {'global 이득':>10}")
    for c in res["series"]:
        g, l = res["per_series"][c]["global"], res["per_series"][c]["local"]
        print(f"       {c:<16} {g:>8.2f}% {l:>8.2f}%   {l - g:>+8.2f}%p")
    print(f"\n       {'평균':<16} {res['global_avg_mape']:>8.2f}% "
          f"{res['local_avg_mape']:>8.2f}%   {res['global_gain_pp']:>+8.2f}%p")

    verdict = ("글로벌 모델이 우수" if res["global_gain_pp"] > 0
               else "local(독립)이 우수 — 계열 공유 이득 없음")
    print(f"\n       → 글로벌 공유 효과: {res['global_gain_pp']:+.2f}%p ({verdict})")
    print("\n완료. (P3 다품목/다국가 글로벌 모델 엔진 — 국가 패널 확보 시 동일 코드 실측 전환)")


if __name__ == "__main__":
    main()
