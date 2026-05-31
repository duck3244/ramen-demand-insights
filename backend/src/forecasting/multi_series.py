"""글로벌 다계열(multi-series) 예측 — skforecast ForecasterRecursiveMultiSeries.

여러 관련 시계열을 '하나의 글로벌 모델'로 학습해 계열 간 패턴을 공유한다(계열별 독립 'local'
모델 대비, 짧거나 서로 닮은 계열에서 유리할 수 있다). P3 '다품목(SKU)/다국가 확장'의 엔진.

본 프로젝트 적용:
  - 실데이터 데모: 해외 검색 키워드 3종(korean ramen/buldak/samyang)을 글로벌로 공동 예측
    → Stage1(검색 exog 예측)을 키워드별 독립 대신 글로벌로 대체하는 경로의 타당성 검증.
  - 동일 엔진을 향후 **KATI 국가별 수출 패널**(수집기 확장 시, kati_export 참고)에 그대로 적용.

차분(differentiation=1)으로 추세를 네이티브 처리한다(글로벌 모델은 exog가 없어 diff 무방).
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from skforecast.recursive import ForecasterRecursiveMultiSeries

from src.forecasting import forecaster as F


def _regressor() -> LGBMRegressor:
    return LGBMRegressor(n_estimators=300, learning_rate=0.05,
                         random_state=42, verbose=-1)


def _series_dict(panel: pd.DataFrame) -> dict[str, pd.Series]:
    """패널(컬럼=계열)을 skforecast 권장 입력(계열명→Series dict)으로 변환."""
    return {c: panel[c].dropna() for c in panel.columns}


def _to_wide(pred: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """ForecasterRecursiveMultiSeries.predict의 long 출력(level,pred)을 wide로."""
    wide = (pred.reset_index(names="date")
            .pivot(index="date", columns="level", values="pred"))
    return wide.reindex(columns=columns)


def forecast_global(panel: pd.DataFrame, steps: int, lags: int = 12) -> pd.DataFrame:
    """패널 전체를 글로벌 모델로 학습 후 steps 예측. 반환: DataFrame[미래기간 × 계열]."""
    f = ForecasterRecursiveMultiSeries(_regressor(), lags=lags, differentiation=1)
    f.fit(series=_series_dict(panel))
    return _to_wide(f.predict(steps=steps), list(panel.columns))


def backtest_global_vs_local(
    panel: pd.DataFrame,
    horizon: int = 12,
    n_folds: int = 4,
    lags: int = 12,
    step: int | None = None,
) -> dict:
    """롤링 백테스트로 글로벌(공유) vs local(계열별 독립) MAPE를 계열별·평균 비교.

    - global: 모든 계열을 한 모델로 학습(ForecasterRecursiveMultiSeries) → 계열 간 학습 공유.
    - local : 계열마다 단변량 모델(forecaster.fit_and_predict)로 독립 예측.
    동일 오리진·동일 회귀기/차분이라 차이는 '계열 공유' 여부뿐(공정 비교).
    """
    step = step or horizon
    n = len(panel)
    cuts = sorted({(n - horizon) - i * step for i in range(n_folds)})
    origins = [c for c in cuts if lags < c <= n - horizon]
    cols = list(panel.columns)

    glob: dict[str, list] = defaultdict(list)
    loc: dict[str, list] = defaultdict(list)
    for cut in origins:
        tr, te = panel.iloc[:cut], panel.iloc[cut:cut + horizon]
        gf = ForecasterRecursiveMultiSeries(_regressor(), lags=lags, differentiation=1)
        gf.fit(series=_series_dict(tr))
        gp = _to_wide(gf.predict(steps=horizon), cols)
        for c in cols:
            glob[c].append(F.mape(te[c], gp[c]))
            lp = F.fit_and_predict(tr[c].dropna(), steps=horizon, lags=lags,
                                   differentiation=1)
            loc[c].append(F.mape(te[c], lp.to_numpy()))

    per_series = {
        c: {"global": round(float(np.mean(glob[c])), 2),
            "local": round(float(np.mean(loc[c])), 2)}
        for c in cols
    }
    g_avg = float(np.mean([per_series[c]["global"] for c in cols]))
    l_avg = float(np.mean([per_series[c]["local"] for c in cols]))
    return {
        "folds": len(origins),
        "horizon": horizon,
        "series": cols,
        "per_series": per_series,
        "global_avg_mape": round(g_avg, 2),
        "local_avg_mape": round(l_avg, 2),
        "global_gain_pp": round(l_avg - g_avg, 2),   # +면 글로벌이 우수
    }
