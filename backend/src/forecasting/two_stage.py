"""2단계 예측 — 검색트렌드(구글 트렌드)를 외생변수로 결합.

배경(조사 결과):
  skforecast 의 외생변수(exog)는 '예측 구간의 미래값'을 알아야 입력할 수 있다.
  그러나 검색트렌드는 미래값이 미지(unknown)이므로 그대로 쓸 수 없다.
  → 2단계(two-stage / demand-sensing) 구조로 해결한다:

    Stage 1  : 외생변수(검색트렌드) 자체를 향후 N기간 예측한다.
    Stage 2  : Stage 1의 '예측된 외생변수'를 입력으로 수요를 예측한다.

평가 시 3가지를 비교한다:
  - naive            : 계절 naive 베이스라인
  - no-exog          : 외생변수 없는 자기회귀 예측
  - two-stage(exog)  : 외생변수를 예측해 결합 (실제 배포 조건)
  - oracle(상한)     : 미래 외생변수의 '실제값'을 안다고 가정 (이론적 상한, 참고용)
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd

from src.forecasting import forecaster as F

# exog 를 쓰는 모델은 반드시 differentiation=0 (차분을 켜면 skforecast가 exog를 무시)
EXOG_DIFF = 0
# Stage 1(외생변수 자체 예측)은 exog가 없으므로 차분으로 추세를 잡아도 무방
STAGE1_DIFF = 1


def to_monthly_exog(trend_df: pd.DataFrame, col_name: str = "search_interest") -> pd.DataFrame:
    """구글 트렌드(주 단위, 키워드별 컬럼)를 월별 단일 외생변수로 집계.

    여러 라면 키워드의 검색관심도를 평균해 '월별 종합 검색관심도' 1개 컬럼으로 만든다.
    반환: index=월초(MS), 컬럼=[col_name]
    """
    if trend_df is None or trend_df.empty:
        return pd.DataFrame()
    df = trend_df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    monthly = df.resample("MS").mean()          # 주→월 평균
    series = monthly.mean(axis=1)               # 키워드 평균 → 종합 지수
    return series.to_frame(col_name)


def align(y: pd.Series, exog: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame]:
    """수요 시계열과 외생변수를 공통 인덱스(inner join)로 정렬."""
    common = y.index.intersection(exog.index)
    return y.loc[common].sort_index(), exog.loc[common].sort_index()


def forecast_exog(
    exog: pd.DataFrame,
    steps: int,
    lags: int = 12,
    known_future: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """[Stage 1] 외생변수의 각 컬럼을 향후 steps 기간 예측.

    각 컬럼은 exog가 없는 단변량 예측이므로 차분(STAGE1_DIFF)으로 추세를 잡아도 무방.

    known_future: 미래값이 '확정적으로 알려진' 컬럼(예: 신상품/바이럴 이벤트 더미,
        캘린더 변수)의 미래 DataFrame. 해당 컬럼은 Stage1 예측을 건너뛰고 주어진 값을
        그대로 쓴다 — 미리 알 수 있으므로 재예측이 불필요하고 재예측 노이즈도 피한다.
    반환: index=미래 기간, 컬럼=exog와 동일.
    """
    future_index = F._future_index(exog.index, steps)
    known = known_future.reindex(future_index) if known_future is not None else None
    preds = {}
    for col in exog.columns:
        if known is not None and col in known.columns:
            preds[col] = known[col].to_numpy()           # 미래값 기지 → 그대로 사용
        else:
            preds[col] = F.fit_and_predict(
                exog[col], steps=steps, lags=lags, differentiation=STAGE1_DIFF
            ).to_numpy()
    return pd.DataFrame(preds, index=future_index)


def _linear_trend_coef(y: pd.Series) -> np.ndarray:
    """시계열의 선형 추세 계수 [기울기, 절편] 추정."""
    t = np.arange(len(y))
    return np.polyfit(t, np.asarray(y, float), 1)


def _trend_at(coef: np.ndarray, start: int, n: int) -> np.ndarray:
    """추세선 값을 [start, start+n) 구간에서 계산."""
    t = np.arange(start, start + n)
    return coef[0] * t + coef[1]


def predict_demand(
    y_train: pd.Series,
    steps: int,
    lags: int = 12,
    exog_train: pd.DataFrame | None = None,
    exog_future: pd.DataFrame | None = None,
) -> pd.Series:
    """[Stage 2] 선형 추세 제거 → 잔차를 exog와 함께 예측(diff=0) → 추세 재가산.

    차분(differentiation) 대신 '선형 detrend'를 쓰는 이유:
      - skforecast 는 differentiation>=1 이면 exog 를 무시한다(진단 확인).
      - 트리 모델은 추세를 외삽하지 못한다.
      → 선형 추세를 분석적으로 외삽하고, 잔차(정상성↑)에만 트리+exog 를 적용하면
        '추세 외삽'과 'exog 활용'을 동시에 얻는다.
    """
    coef = _linear_trend_coef(y_train)
    resid = y_train - _trend_at(coef, 0, len(y_train))
    resid_pred = F.fit_and_predict(
        resid, steps=steps, lags=lags,
        exog=exog_train, exog_future=exog_future, differentiation=EXOG_DIFF,
    )
    trend_future = _trend_at(coef, len(y_train), steps)
    return pd.Series(resid_pred.to_numpy() + trend_future, index=resid_pred.index)


def two_stage_forecast(
    y: pd.Series,
    exog: pd.DataFrame,
    steps: int,
    lags: int = 12,
    known_future: pd.DataFrame | None = None,
) -> tuple[pd.Series, pd.DataFrame]:
    """[Stage 1 + Stage 2] 외생변수를 예측해 수요예측에 결합.

    known_future: 미래값이 확정적인 컬럼(이벤트 더미 등)을 Stage1에서 건너뛰고
        그대로 쓰도록 전달(forecast_exog 참고).
    반환: (수요 예측 Series, Stage1에서 예측된 외생변수 DataFrame)
    """
    y, exog = align(y, exog)
    exog_future = forecast_exog(                                       # Stage 1
        exog, steps=steps, lags=lags, known_future=known_future)
    demand = predict_demand(                                           # Stage 2
        y, steps=steps, lags=lags, exog_train=exog, exog_future=exog_future
    )
    return demand.rename("forecast"), exog_future


def _origins(n: int, horizon: int, n_folds: int, step: int, lags: int) -> list[int]:
    """롤링 오리진(cut) 목록 — 최신(n-horizon)에서 step 간격으로 과거로 n_folds개.

    step=horizon 이면 비겹침(기존 동작), step<horizon 이면 겹치는 오리진이 늘어
    폴드 수를 늘려 skill 추정 분산을 줄인다. 학습 구간이 lag보다 짧은 오리진은 제외.
    """
    cuts = [(n - horizon) - i * step for i in range(n_folds)]
    return sorted(c for c in cuts if lags < c <= n - horizon)


def _step_ape(actual: np.ndarray, pred: np.ndarray) -> np.ndarray:
    """스텝별 절대 백분율 오차(%) — 0 분모는 nan 처리(per-horizon 집계용)."""
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ape = np.where(a != 0, np.abs((a - p) / a) * 100, np.nan)
    return ape


def _step_rel_resid(actual: np.ndarray, pred: np.ndarray) -> np.ndarray:
    """스텝별 '부호 있는' 상대 잔차 r=(y-ŷ)/ŷ — conformal 예측구간 보정용."""
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(p != 0, (a - p) / p, np.nan)


def conformal_band(resid_2d: list[np.ndarray], point: pd.Series,
                   coverage: float = 0.8) -> tuple[pd.Series, pd.Series]:
    """백테스트 잔차로 보정한 conformal 예측구간(분포가정 없음).

    resid_2d: 백테스트 각 폴드의 '스텝별 상대잔차'(_step_rel_resid) 배열 목록.
        → horizon별 잔차 분포를 경험적으로 모은다(전체 2단계 파이프라인 오차 = Stage1 exog
          예측오차 + Stage2 + 추세까지 포함). horizon이 길수록 폭이 넓어지는 것도 자동 반영.
    point: 점예측(향후 horizon). 구간 = ŷ·(1+q_lo), ŷ·(1+q_hi).
    """
    R = np.vstack(resid_2d)                       # [folds, horizon]
    a = (1 - coverage) / 2
    # 부호 있는 잔차 분위수. 모델이 한쪽으로 치우치면(예: 체계적 과소예측) 두 분위수가
    # 같은 부호가 돼 구간이 점예측을 안 담을 수 있다 → 0으로 클램프해 lower≤ŷ≤upper 보장.
    lo_q = np.minimum(np.nanquantile(R, a, axis=0), 0.0)
    hi_q = np.maximum(np.nanquantile(R, 1 - a, axis=0), 0.0)
    pt = np.asarray(point, float)
    lower = pd.Series(pt * (1 + lo_q), index=point.index, name="lower")
    upper = pd.Series(pt * (1 + hi_q), index=point.index, name="upper")
    return lower, upper


def evaluate_backtest(
    y: pd.Series,
    exog: pd.DataFrame,
    horizon: int = 6,
    n_folds: int = 4,
    lags: int = 12,
    deterministic_cols: list[str] | None = None,
    step: int | None = None,
    with_sarima: bool = False,
    with_sarimax: bool = False,
) -> dict:
    """롤링 오리진 백테스트로 naive / no-exog / two-stage / oracle (+옵션 sarima) 비교.

    단일 홀드아웃은 분산이 커 특정 윈도우에 좌우되므로 여러 오리진으로 굴려 평균한다.
    `step`(refit 간격)을 horizon보다 작게 주면 겹치는 오리진이 늘어 폴드가 증설되고
    skill 추정의 분산이 줄어든다(기본 step=horizon → 기존 비겹침 동작 유지).

    no-exog/two-stage/oracle 은 모두 동일한 선형 detrend + diff=0 파이프라인을 쓰며,
    차이는 오직 '외생변수 사용 여부'뿐이다(외생변수 순효과 분리). with_sarima=True 면
    통계 베이스라인(SARIMA, 외생변수 없음)을 추가 비교(비용이 있어 기본 off).

    deterministic_cols: 미래값이 확정적인 컬럼(이벤트 더미 등). two-stage 평가 시 해당
        컬럼은 Stage1 예측 대신 실제(미리 알려진) 미래값을 쓴다(현실 배포 조건과 일치).

    반환(기존 키 + 확장):
      - naive_mape/noexog_mape/two_stage_mape/oracle_mape : 폴드 평균 MAPE(하위호환)
      - metrics[model] = {mape,rmse,smape,mase} : 폴드 평균 다지표
      - fold_mape[model] = [...] : 폴드별 MAPE(분포·유의성용)
      - horizon_mape[model] = [h1..hH] : 스텝별 평균 MAPE(per-horizon 열화)
      - step_resid[model] = [[...],...] : 폴드별 스텝 상대잔차(conformal 구간용)
    """
    y, exog = align(y, exog)
    det = [c for c in (deterministic_cols or []) if c in exog.columns]
    n = len(y)
    step = step or horizon

    fold_metrics = defaultdict(list)               # 폴드별 다지표 dict
    fold_mape = defaultdict(list)                  # 폴드별 MAPE
    step_ape = defaultdict(list)                   # 폴드별 스텝-APE(per-horizon)
    step_resid = defaultdict(list)                 # 폴드별 스텝 상대잔차(conformal)

    for cut in _origins(n, horizon, n_folds, step, lags):
        y_tr, y_te = y.iloc[:cut], y.iloc[cut:cut + horizon]
        ex_tr, ex_te = exog.iloc[:cut], exog.iloc[cut:cut + horizon]

        known = ex_te[det] if det else None                             # 미래값 기지 컬럼
        ex_future = forecast_exog(                                       # Stage 1
            ex_tr, steps=horizon, lags=lags, known_future=known)
        preds = {
            "two_stage": predict_demand(y_tr, horizon, lags, ex_tr, ex_future),
            "oracle": predict_demand(y_tr, horizon, lags, ex_tr, ex_te),  # 상한(실제 미래 exog)
            "noexog": predict_demand(y_tr, horizon, lags),
            "naive": F.naive_forecast(y_tr, steps=horizon, seasonal_period=lags),
        }
        if with_sarima:
            preds["sarima"] = F.sarima_forecast(y_tr, horizon, seasonal_period=lags)
        if with_sarimax:                                                 # SARIMA + Stage1 예측 exog
            preds["sarimax"] = F.sarimax_forecast(
                y_tr, horizon, exog=ex_tr, exog_future=ex_future, seasonal_period=lags)
        for m, pred in preds.items():
            fold_metrics[m].append(F.all_metrics(y_te, pred, y_train=y_tr,
                                                 seasonal_period=lags))
            fold_mape[m].append(F.mape(y_te, pred))
            step_ape[m].append(_step_ape(y_te.to_numpy(), pred.to_numpy()))
            step_resid[m].append(_step_rel_resid(y_te.to_numpy(), pred.to_numpy()))

    models = list(fold_mape.keys())
    folds = len(fold_mape["naive"]) if "naive" in fold_mape else 0
    metric_keys = ["mape", "rmse", "smape", "mase"]
    metrics = {
        m: {k: float(np.mean([fm[k] for fm in fold_metrics[m]])) for k in metric_keys}
        for m in models
    } if folds else {}
    horizon_mape = {
        m: [round(float(v), 2) for v in np.nanmean(np.vstack(step_ape[m]), axis=0)]
        for m in models
    } if folds else {}

    out = {
        "folds": folds,
        "horizon": horizon,
        "step": step,
        "metrics": metrics,
        "fold_mape": dict(fold_mape),
        "horizon_mape": horizon_mape,
        "step_resid": dict(step_resid),
    }
    for m in ("naive", "noexog", "two_stage", "oracle", "sarima", "sarimax"):  # 하위호환 스칼라
        out[f"{m}_mape"] = metrics.get(m, {}).get("mape", float("nan"))
    return out
