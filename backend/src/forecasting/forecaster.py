"""수요예측 모듈 — skforecast(LightGBM) 재귀 다단계 예측 + naive 베이스라인.

조사 결과 반영:
  - skforecast 의 ForecasterRecursive 는 lag 자기회귀 피처 + 외생변수 + rolling
    window 통계를 지원한다.
  - ⚠️ 외생변수(exog)는 '미래값을 알아야' 예측 입력으로 쓸 수 있다. 검색트렌드처럼
    미래 미지인 변수는 (a) 캘린더/휴일 등 미래값이 확정된 변수만 쓰거나,
    (b) 외생변수를 먼저 예측하는 2단계 구조를 써야 한다.
  - ML이 항상 단순기법을 이기는 것은 아니므로 naive 베이스라인과 반드시 비교한다.

skforecast 버전에 따라 import 경로가 다르므로(>=0.13 vs 구버전) 양쪽을 시도한다.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

try:  # skforecast >= 0.13
    from skforecast.recursive import ForecasterRecursive
except ImportError:  # 구버전 fallback
    from skforecast.ForecasterAutoreg import ForecasterAutoreg as ForecasterRecursive

from lightgbm import LGBMRegressor

# 예측구간 binning 관련 정보성 경고 억제(예측 결과엔 영향 없음)
try:
    from skforecast.exceptions import IgnoredArgumentWarning

    warnings.simplefilter("ignore", IgnoredArgumentWarning)
except Exception:  # noqa: BLE001
    pass


def build_forecaster(lags: int = 12, differentiation: int = 1) -> ForecasterRecursive:
    """LightGBM 기반 재귀 예측기 생성.

    lags=12 → 월 단위 데이터에서 직전 12개월을 자기회귀 피처로 사용(연간 계절성 포착).
    differentiation=1 → 1차 차분으로 추세 제거. 트리 기반 모델은 학습 범위를 벗어난
        값을 외삽하지 못하므로, 우상향 추세(예: 수출 성장) 데이터에서는 차분이 필수적이다.
    """
    kwargs = dict(lags=lags)
    if differentiation:
        kwargs["differentiation"] = differentiation
    # 회귀기는 위치 인자로 전달(skforecast 버전별 파라미터명 차이 regressor/estimator 흡수)
    return ForecasterRecursive(
        LGBMRegressor(
            n_estimators=300,
            learning_rate=0.05,
            max_depth=-1,
            random_state=42,
            verbose=-1,
        ),
        **kwargs,
    )


def fit_and_predict(
    y: pd.Series,
    steps: int,
    lags: int = 12,
    exog: pd.DataFrame | None = None,
    exog_future: pd.DataFrame | None = None,
    differentiation: int = 1,
) -> pd.Series:
    """전체 시계열로 학습 후 향후 `steps` 기간 예측.

    exog 를 쓰려면 exog_future(예측 구간의 외생변수 값)도 반드시 제공해야 한다.

    ⚠️ 중요: 현재 skforecast 버전에서 differentiation>=1 을 켜면 exog 가 모델에서
        무시된다(feature importance 0). 따라서 exog 를 쓸 때는 differentiation=0 으로
        호출해야 한다(2단계 예측 경로 참고: src/forecasting/two_stage.py).
    """
    forecaster = build_forecaster(lags=lags, differentiation=differentiation)
    forecaster.fit(y=y, exog=exog)
    return forecaster.predict(steps=steps, exog=exog_future)


def sarima_forecast(
    y: pd.Series,
    steps: int,
    seasonal_period: int = 12,
    order: tuple[int, int, int] = (1, 1, 1),
    seasonal: tuple[int, int, int] = (1, 1, 1),
) -> pd.Series:
    """통계 베이스라인 — SARIMA(statsmodels). 추세·계절을 네이티브로 처리.

    ML(2단계)이 고전 통계기법을 실제로 이기는지 검증하는 비교군. 외생변수는 쓰지 않는다
    (no-exog 자기회귀와 동급의 '단변량 베이스라인'). 수렴 실패 시 계절 naive로 폴백.
    """
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    idx = _future_index(y.index, steps)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")          # 수렴/계절 경고 억제
            res = SARIMAX(
                np.asarray(y, float),
                order=order,
                seasonal_order=(*seasonal, seasonal_period),
                enforce_stationarity=False,
                enforce_invertibility=False,
            ).fit(disp=False)
        pred = np.asarray(res.forecast(steps=steps), float)
        if not np.all(np.isfinite(pred)):
            raise ValueError("non-finite SARIMA forecast")
    except Exception:  # noqa: BLE001 — 수렴 실패 등은 베이스라인 폴백
        return naive_forecast(y, steps, seasonal_period).rename("sarima")
    return pd.Series(pred, index=idx, name="sarima")


def sarimax_forecast(
    y: pd.Series,
    steps: int,
    exog: pd.DataFrame,
    exog_future: pd.DataFrame,
    seasonal_period: int = 12,
    order: tuple[int, int, int] = (1, 1, 1),
    seasonal: tuple[int, int, int] = (1, 1, 1),
) -> pd.Series:
    """SARIMAX — SARIMA + 외생변수. exog_future(예측 구간 exog 값) 필수.

    SARIMA(통계)가 2단계 LightGBM exog를 이긴 발견의 후속: 통계 base의 추세·계절 강점에
    검색 등 exog를 결합. exog는 미래값이 미지이므로 Stage1에서 예측한 값(exog_future)을 넣는다
    (2단계 구조). 수렴 실패 시 exog 없는 SARIMA로 폴백.
    """
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    idx = _future_index(y.index, steps)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = SARIMAX(
                np.asarray(y, float),
                exog=np.asarray(exog, float),
                order=order,
                seasonal_order=(*seasonal, seasonal_period),
                enforce_stationarity=False,
                enforce_invertibility=False,
            ).fit(disp=False)
        pred = np.asarray(
            res.forecast(steps=steps, exog=np.asarray(exog_future, float)), float)
        if not np.all(np.isfinite(pred)):
            raise ValueError("non-finite SARIMAX forecast")
    except Exception:  # noqa: BLE001 — 수렴 실패 등은 SARIMA로 폴백
        return sarima_forecast(y, steps, seasonal_period).rename("sarimax")
    return pd.Series(pred, index=idx, name="sarimax")


def naive_forecast(y: pd.Series, steps: int, seasonal_period: int | None = None) -> pd.Series:
    """베이스라인: 마지막 값 반복(naive) 또는 계절 naive.

    seasonal_period 가 주어지면 직전 동일 계절(예: 12개월 전) 값을 반복.
    """
    future_index = _future_index(y.index, steps)
    if seasonal_period and len(y) >= seasonal_period:
        season = y.iloc[-seasonal_period:].to_numpy()
        values = [season[i % seasonal_period] for i in range(steps)]
    else:
        values = [y.iloc[-1]] * steps
    return pd.Series(values, index=future_index, name="naive")


def mape(actual: pd.Series, predicted: pd.Series) -> float:
    """평균 절대 백분율 오차(%). 0 나눗셈 방지."""
    a, p = np.asarray(actual, float), np.asarray(predicted, float)
    mask = a != 0
    return float(np.mean(np.abs((a[mask] - p[mask]) / a[mask])) * 100)


def rmse(actual: pd.Series, predicted: pd.Series) -> float:
    """평균제곱근오차(타깃과 동일 단위). 절대 임팩트 해석용."""
    a, p = np.asarray(actual, float), np.asarray(predicted, float)
    return float(np.sqrt(np.mean((a - p) ** 2)))


def smape(actual: pd.Series, predicted: pd.Series) -> float:
    """대칭 평균 절대 백분율 오차(%). 과대/과소예측에 대칭이고 0 근방에 견고.

    분모 |a|+|p| 가 0인 항만 제외(MAPE의 0 폭발 문제 완화).
    """
    a, p = np.asarray(actual, float), np.asarray(predicted, float)
    denom = np.abs(a) + np.abs(p)
    mask = denom != 0
    return float(np.mean(2 * np.abs(a[mask] - p[mask]) / denom[mask]) * 100)


def mase(actual: pd.Series, predicted: pd.Series, y_train: pd.Series,
         seasonal_period: int = 12) -> float:
    """MASE — 계절 naive 대비 스케일 정규화 오차. <1 이면 계절 naive보다 우수.

    분모: '학습 구간'의 1-스텝 계절 naive 평균절대오차(mean |y_t - y_{t-m}|).
    스케일프리라 단위·계열 크기와 무관 → 다계열(다국가/다SKU) 비교에 적합.
    """
    a, p = np.asarray(actual, float), np.asarray(predicted, float)
    yt = np.asarray(y_train, float)
    m = seasonal_period if (seasonal_period and len(yt) > seasonal_period) else 1
    denom = float(np.mean(np.abs(yt[m:] - yt[:-m])))
    if denom == 0:
        return float("nan")
    return float(np.mean(np.abs(a - p)) / denom)


def all_metrics(actual: pd.Series, predicted: pd.Series,
                y_train: pd.Series | None = None,
                seasonal_period: int = 12) -> dict[str, float]:
    """MAPE·RMSE·sMAPE(+y_train 주어지면 MASE)를 한 번에 산출."""
    out = {
        "mape": mape(actual, predicted),
        "rmse": rmse(actual, predicted),
        "smape": smape(actual, predicted),
    }
    if y_train is not None:
        out["mase"] = mase(actual, predicted, y_train, seasonal_period)
    return out


def evaluate_holdout(
    y: pd.Series,
    test_size: int,
    lags: int = 12,
    exog: pd.DataFrame | None = None,
) -> dict[str, float]:
    """마지막 test_size 구간을 홀드아웃으로 떼어 모델 vs naive 의 MAPE 비교."""
    y_train, y_test = y.iloc[:-test_size], y.iloc[-test_size:]
    exog_train = exog.iloc[:-test_size] if exog is not None else None
    exog_test = exog.iloc[-test_size:] if exog is not None else None

    model_pred = fit_and_predict(
        y_train, steps=test_size, lags=lags, exog=exog_train, exog_future=exog_test
    )
    naive_pred = naive_forecast(y_train, steps=test_size, seasonal_period=lags)

    return {
        "model_mape": mape(y_test, model_pred),
        "naive_mape": mape(y_test, naive_pred),
    }


def _future_index(index: pd.Index, steps: int) -> pd.Index:
    """기존 인덱스의 빈도를 추정해 미래 인덱스를 생성."""
    freq = pd.infer_freq(index) or "MS"
    start = index[-1] + pd.tseries.frequencies.to_offset(freq)
    return pd.date_range(start=start, periods=steps, freq=freq)
