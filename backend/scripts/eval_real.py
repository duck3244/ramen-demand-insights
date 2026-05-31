"""실 판매데이터 재평가 — Walmart 주간 매출(실데이터 + 실 외생변수)로 파이프라인 검증.

목적:
  합성 데모가 아니라 '실제 판매 시계열 + 실제 외생변수'에서 forecasting/2단계 exog
  코드가 실제로 동작하고 개선되는지 정직하게 확인한다.

데이터: forecasting_arima/backend/sales.csv (Kaggle Walmart Store Sales)
  - 라면 데이터가 아니라 '실데이터·실외생변수' 방법론 검증용(사용자 합의).
  - target  : Weekly_Sales (Store 1, 90주, 2011-02 ~ 2012-10)
  - exog    : Temperature, Fuel_Price, CPI, Unemployment (외부 요인 → 미래 미지 → 2단계 대상)

라면 실데이터(월별 ramen_sales.csv) 확보 시, src/forecasting/two_stage.py 의 동일 함수가
그대로 적용된다.

실행:
    python -m scripts.eval_real
"""
from __future__ import annotations

import datetime as dt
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

from src.forecasting import two_stage  # noqa: E402
from src.utils.io import save_df  # noqa: E402

SALES_CSV = Path("/home/duck/PycharmProjects/forecasting_arima/backend/sales.csv")
STORE = 1
EXOG_COLS = ["Temperature", "Fuel_Price", "CPI", "Unemployment"]
HORIZON = 8          # 주
N_FOLDS = 4
LAGS = 12            # 약 3개월(주간) 자기회귀


def load_real() -> tuple[pd.Series, pd.DataFrame]:
    """Walmart sales.csv → (Store 1 주간매출 y, 실 외생변수 exog)."""
    df = pd.read_csv(SALES_CSV, index_col=0)
    df = df[df["Store"] == STORE].copy()
    # DayCount(서수일) → 실제 날짜 복원(7일 간격 주간)
    df["date"] = df["DayCount"].apply(lambda d: dt.date.fromordinal(int(d)))
    df = df.sort_values("date").set_index(pd.DatetimeIndex(df["date"]))
    y = df["Weekly_Sales"].astype(float).asfreq("W-SUN")
    exog = df[EXOG_COLS].astype(float).asfreq("W-SUN")
    return y, exog


def main() -> None:
    print("=" * 64)
    print(" 실 판매데이터 재평가 — Walmart 주간매출 + 실 외생변수")
    print("=" * 64)

    y, exog = load_real()
    y, exog = two_stage.align(y, exog)
    print(f"[data] Store {STORE} | {len(y)}주 | {y.index.min():%Y-%m-%d} ~ {y.index.max():%Y-%m-%d}")
    print(f"[data] target=Weekly_Sales | exog={EXOG_COLS}")
    save_df(pd.concat([y.rename("Weekly_Sales"), exog], axis=1), "walmart_store1")
    print("[data] 정리본 저장 → data/raw/walmart_store1.csv\n")

    # 롤링 백테스트: naive / no-exog / two-stage / oracle
    print(f"[eval] {HORIZON}주 horizon · 롤링 백테스트({N_FOLDS}폴드 평균 MAPE)...")
    s = two_stage.evaluate_backtest(y, exog, horizon=HORIZON, n_folds=N_FOLDS, lags=LAGS)
    print(f"       (폴드 {s['folds']}개 평균)")
    print(f"       naive             : {s['naive_mape']:.2f}%")
    print(f"       no-exog (자기회귀) : {s['noexog_mape']:.2f}%")
    print(f"       two-stage (exog)  : {s['two_stage_mape']:.2f}%   ← 실 외생변수 2단계 결합")
    print(f"       oracle (상한,참고) : {s['oracle_mape']:.2f}%")
    gain = s["noexog_mape"] - s["two_stage_mape"]
    ogain = s["noexog_mape"] - s["oracle_mape"]
    verdict = "개선" if gain > 0 else "개선 없음"
    print(f"       → 2단계 외생변수 순효과: {gain:+.2f}%p ({verdict})")
    print(f"       → oracle 상한 여지   : {ogain:+.2f}%p (미래 exog를 완벽히 알 때)\n")

    # 향후 예측
    print(f"[forecast] 향후 {HORIZON}주 2단계 예측...")
    fc, exog_future = two_stage.two_stage_forecast(y, exog, steps=HORIZON, lags=LAGS)
    out = save_df(fc.to_frame(), "forecast_real", processed=True)
    print(f"[forecast] 저장 완료 → {out}")
    print(fc.round(0).to_string())
    print("\n완료. 라면 월별 실데이터(ramen_sales.csv) 확보 시 동일 파이프라인 적용 가능.")


if __name__ == "__main__":
    main()
