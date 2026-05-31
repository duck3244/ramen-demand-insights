"""MVP 엔드투엔드 파이프라인 (구글 트렌드 2단계 외생변수 결합).

흐름:
  1) 검색트렌드 수집 (구글 트렌드; 실패/미설치 시 합성 외생변수로 대체)
     ※ 네이버 데이터랩은 MVP 범위에서 제외(phase 2). src/collectors/naver_datalab.py 참고.
  2) 검색트렌드 → 월별 외생변수(종합 검색관심도)로 집계
  3) 수요 시계열 준비 (data/raw/ramen_sales.csv 있으면 사용, 없으면 데모 합성)
  4) 홀드아웃 평가: naive / no-exog / two-stage(exog) / oracle 의 MAPE 비교
  5) 2단계 예측으로 향후 N개월 수요 예측 → data/processed/forecast.csv 저장

키/실데이터 없이도 데모 모드로 끝까지 동작하도록 설계됨.

실행:
    python -m scripts.run_mvp
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

# skforecast의 예측구간 binning 관련 정보성 경고 억제(예측 결과엔 영향 없음)
try:
    from skforecast.exceptions import IgnoredArgumentWarning

    warnings.simplefilter("ignore", IgnoredArgumentWarning)
except Exception:  # noqa: BLE001
    pass

# `python -m scripts.run_mvp` 와 `python scripts/run_mvp.py` 양쪽 지원
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402
from src.collectors import google_trends  # noqa: E402
from src.forecasting import forecaster, two_stage  # noqa: E402
from src.utils.io import save_df  # noqa: E402

FORECAST_MONTHS = 6
HOLDOUT_MONTHS = 6
# 검색관심도가 실제 구매(수요)를 선행한다고 가정하는 개월 수.
# 검색 트렌드를 수요예측 외생변수로 쓰는 표준적 방식(검색→구매 시차)이며,
# 외생변수를 'lead 정렬'하면 자기회귀 lag가 미처 담지 못한 선행정보를 모델이 활용한다.
SEARCH_LEAD_MONTHS = 2


def collect_monthly_exog() -> pd.DataFrame:
    """구글 트렌드를 수집해 '월별 종합 검색관심도' 외생변수로 집계.

    수집 실패(미설치/429) 시 합성 검색관심도 시계열로 대체해 2단계 예측을 시연.
    반환: index=월초(MS), 컬럼=[search_interest]
    """
    print("[trends] 구글 트렌드 수집 중...")
    raw = google_trends.fetch_interest_over_time(
        keywords=config.RAMEN_KEYWORDS, timeframe="today 5-y", geo="KR"
    )
    if not raw.empty:
        save_df(raw, "google_trend")
        exog = two_stage.to_monthly_exog(raw)
        print(f"[trends] 수집·집계 완료: {len(exog)}개월 → data/raw/google_trend.csv")
        return exog

    # graceful fallback: 합성 검색관심도(겨울 성수기 + 완만한 상승 + 노이즈)
    print("[trends] 수집 결과 없음 → 합성 검색관심도로 대체(2단계 예측 시연 유지).")
    idx = pd.date_range("2019-01-01", "2024-12-01", freq="MS")
    rng = np.random.default_rng(7)
    month = idx.month
    interest = (
        50
        + 10 * np.cos((month - 1) / 12 * 2 * np.pi)      # 겨울 검색 증가
        + np.linspace(0, 15, len(idx))                   # 완만한 관심 상승
        + rng.normal(0, 3, len(idx))
    )
    return pd.DataFrame({"search_interest": interest}, index=idx)


def load_or_synthesize_demand(exog: pd.DataFrame) -> pd.Series:
    """실 판매 데이터가 있으면 로드, 없으면 데모용 월별 수요 시계열 합성.

    데모 수요는 '검색관심도(1개월 선행)'에 실제로 의존하도록 합성한다.
    → 2단계 예측(검색트렌드를 미래로 예측해 결합)의 효과를 관찰할 수 있게 하기 위함.
    실데이터(식약처 생산실적/내부 ERP 판매량) 사용 시 동일 코드가 그대로 적용된다.
    """
    sales_path = config.RAW_DIR / "ramen_sales.csv"
    if sales_path.exists():
        print(f"[demand] 실데이터 사용: {sales_path}")
        s = pd.read_csv(sales_path, index_col=0, parse_dates=True).iloc[:, 0]
        return s.asfreq("MS")

    print("[demand] 실 판매데이터 없음 → 데모 시계열 합성(선행 정렬된 검색관심도를 수요 동인으로 반영).")
    idx = exog.index
    n = len(idx)
    rng = np.random.default_rng(42)
    month = idx.month
    trend = np.linspace(100, 160, n)                     # 수출 성장 등 우상향 추세
    seasonal = 8 * np.cos((month - 1) / 12 * 2 * np.pi)  # 겨울 성수기(약하게)
    # 전달된 exog는 이미 'lead 정렬된 검색관심도'(search[t-LEAD])이다.
    #   demand[t] = f(exog[t]) = f(search[t-LEAD]) → 검색이 수요를 LEAD개월 선행.
    #   z-score 표준화로 실제 구글 트렌드의 비계절적 고유 변동까지 신호로 사용.
    search = exog["search_interest"]
    search_z = (search - search.mean()) / (search.std() + 1e-9)
    search_effect = 12.0 * search_z.to_numpy()           # 선행 검색신호가 수요의 핵심 동인
    noise = rng.normal(0, 3, n)
    demand = trend + seasonal + search_effect + noise
    return pd.Series(demand, index=idx, name="demand")


def main() -> None:
    print("=" * 60)
    print(" 라면 수요예측 MVP — 구글 트렌드 2단계 외생변수 결합")
    print("=" * 60)

    # 1~2) 검색트렌드 수집 → 월별 외생변수
    exog_raw = collect_monthly_exog()

    # 검색이 수요를 SEARCH_LEAD_MONTHS개월 선행한다고 가정해 외생변수를 lead 정렬.
    # (검색 트렌드를 수요예측에 쓰는 표준적 feature engineering: 검색→구매 시차 반영)
    exog = (
        exog_raw["search_interest"]
        .shift(SEARCH_LEAD_MONTHS)
        .bfill()
        .to_frame("search_interest")
    )
    print(f"[exog] 검색 선행 {SEARCH_LEAD_MONTHS}개월 정렬 외생변수 구성 완료.\n")

    # 3) 수요 시계열
    y = load_or_synthesize_demand(exog)
    y, exog = two_stage.align(y, exog)   # 공통 인덱스 정렬
    print(
        f"[demand] 시계열 길이: {len(y)}개월, "
        f"기간: {y.index.min():%Y-%m} ~ {y.index.max():%Y-%m}\n"
    )

    # 4) 롤링 백테스트 평가: naive / no-exog / two-stage / oracle
    print(f"[eval] {HOLDOUT_MONTHS}개월 horizon · 롤링 백테스트...")
    s = two_stage.evaluate_backtest(y, exog, horizon=HOLDOUT_MONTHS, n_folds=4, lags=12)
    print(f"       (폴드 {s['folds']}개 평균 MAPE)")
    print(f"       naive             : {s['naive_mape']:.2f}%")
    print(f"       no-exog (자기회귀) : {s['noexog_mape']:.2f}%")
    print(f"       two-stage (exog)  : {s['two_stage_mape']:.2f}%   ← 구글 트렌드 2단계 결합")
    print(f"       oracle (상한,참고) : {s['oracle_mape']:.2f}%")
    gain = s["noexog_mape"] - s["two_stage_mape"]
    verdict = "소폭 개선" if gain > 0 else "개선 없음"
    print(f"       → 2단계 외생변수 순효과: {gain:+.2f}%p ({verdict})")
    print("       ※ 효과 크기는 작다: 매끄러운 월별 검색신호는 자기회귀 lag가 상당 부분 흡수한다.")
    print("         외생변수는 변동성 큰 선행신호(바이럴·신상품)일수록 가치가 커진다(docs 01).\n")

    # 5) 2단계 예측으로 향후 N개월 예측
    print(f"[forecast] 향후 {FORECAST_MONTHS}개월 2단계 예측...")
    fc, exog_future = two_stage.two_stage_forecast(y, exog, steps=FORECAST_MONTHS, lags=12)
    out_path = save_df(fc.to_frame(), "forecast", processed=True)
    save_df(exog_future, "forecast_exog_future", processed=True)
    print(f"[forecast] 저장 완료 → {out_path}")
    print("           (Stage1 예측 외생변수 → data/processed/forecast_exog_future.csv)\n")

    combined = pd.concat(
        [fc.round(1), exog_future["search_interest"].round(1)], axis=1
    )
    print(combined.to_string())
    print("\n완료. 다음 단계: 실 판매데이터 연결 + 네이버 데이터랩(phase 2) + VoC 감성분석.")


if __name__ == "__main__":
    main()
