# 09 · 예측 알고리즘 설명

> ramen-demand-insights 에 적용된 수요예측 알고리즘과 평가 방법을 설명하는 문서.
> 코드 기준(`backend/src/forecasting/`, `backend/scripts/eval_kati.py`). 구조는 [`07`](07-architecture.md)·[`08`](08-uml.md), 모델 고도화 기술검토는 [`06`](06-model-enhancement-review.md) 참조.

---

## 0. 개요

라면 월별 수출 수요(KATI, 2014~2024 · 132개월)를 예측한다. **단일 모델을 고르지 않고 여러 후보를 동일한 롤링 백테스트로 평가한 뒤 승자를 자동 배포**하는 구조다. 적용 모델은 4계열:

| 모델 | 종류 | exog(외생변수) | 위치 |
|------|------|:---:|------|
| naive / seasonal naive | 베이스라인 | ✕ | `forecaster.naive_forecast` |
| LightGBM 재귀 | ML | △(2단계) | `forecaster.fit_and_predict` |
| SARIMA | 통계 | ✕ | `forecaster.sarima_forecast` |
| SARIMAX | 통계 | ○(2단계) | `forecaster.sarimax_forecast` |
| 글로벌 다계열 | ML | ✕ | `multi_series.forecast_global` |

> ⚠️ 실데이터에서는 **SARIMAX(통계+검색)가 9.29% MAPE로 최우수** → 배포됨. ML(2단계 LightGBM 11.05%)이 SARIMA(10.09%)에 졌다 — "ML이 항상 단순기법을 이기지 않는다"는 원칙의 실측 사례.

---

## 1. 베이스라인 — naive / seasonal naive

가장 단순한 기준선. 모든 ML/통계 모델은 이것을 반드시 이겨야 의미가 있다.

- **naive**: 마지막 관측값을 그대로 반복.
- **seasonal naive**: `seasonal_period`(=12개월)가 주어지면 **직전 동일 계절(12개월 전) 값을 반복**. 월별 라면 데이터의 연간 계절성을 반영하는 강력한 기준선.

```
ŷ(t+h) = y(t + h − 12)        # seasonal_period = 12
```

MASE 지표의 분모로도 쓰인다(§5.4).

---

## 2. LightGBM 재귀 예측 (skforecast)

`ForecasterRecursive`(skforecast) + `LGBMRegressor`. 직전 `lags=12`개월을 자기회귀 피처로 사용해 1스텝씩 예측하고, 예측값을 다시 입력으로 넣어 재귀적으로 다단계 예측한다.

**트리 모델의 외삽 한계**: 트리는 학습 범위를 벗어난 값을 외삽하지 못한다. 수출처럼 우상향 추세 데이터에서는 그대로 쓰면 추세를 따라가지 못한다 → `differentiation=1`(1차 차분)로 추세를 제거하는 것이 기본.

### ⚠️ 핵심 함정: `differentiation>=1`이면 exog가 무시된다

현재 skforecast 버전에서 차분을 켜면 외생변수의 feature importance가 0이 된다(구현 중 진단으로 확인). 즉 **추세 처리(차분)와 exog 활용을 동시에 할 수 없다.** 이 충돌을 §3의 2단계 구조가 "선형 detrend" 트릭으로 해결한다.

---

## 3. 2단계(Two-Stage) 외생변수 예측 — `two_stage.py`

검색트렌드 같은 외생변수는 **미래값을 알아야** skforecast에 입력할 수 있는데, 검색트렌드의 미래값은 미지(unknown)다. 이를 demand-sensing 구조로 푼다.

```
Stage 1 : 외생변수 자체를 향후 N기간 예측한다  (forecast_exog)
Stage 2 : Stage1의 '예측된 외생변수'로 수요를 예측한다 (predict_demand)
```

### 3.1 Stage 1 — `forecast_exog`

각 exog 컬럼을 단변량으로 향후 N기간 예측(exog가 없으니 차분 `STAGE1_DIFF=1` 사용 무방).
**미래값이 확정적인 컬럼(`known_future`, 예: 신상품/바이럴 이벤트 더미, 캘린더 변수)은 Stage1 예측을 건너뛰고 주어진 값을 그대로 사용** — 재예측 노이즈를 피한다.

### 3.2 Stage 2 — `predict_demand` (선형 detrend 트릭)

§2의 함정 회피가 핵심. 차분 대신 **선형 추세를 분석적으로 분리**한다:

```
1) coef = 선형회귀(y_train) → 추세선 추정 (np.polyfit, 1차)
2) resid = y_train − 추세선            # 정상성↑ 잔차
3) resid_pred = LightGBM(resid, exog, exog_future, differentiation=0)
                                       # diff=0 이므로 exog가 살아있음
4) ŷ = resid_pred + 추세선_외삽(미래 구간)
```

→ **추세는 선형으로 외삽**(트리 외삽 한계 회피)하고, **잔차에만 트리+exog**를 적용(diff=0으로 exog 활용)해 두 마리 토끼를 잡는다.

### 3.3 exog lead 정렬

해외 검색이 수출을 ~1개월 선행한다고 보고 `SEARCH_LEAD_MONTHS=1` 만큼 **검색을 lead 정렬**(`shift`)해 사용. 외생변수는 자기회귀 lag로 설명 안 되는 **선행 정보**를 담을수록 기여가 크다.

> 📌 매끄러운 월별 검색신호는 자기회귀 lag가 대부분 흡수하므로 exog 한계기여가 작을 수 있다(데모 합성 +0.29%p). 반대로 변동성 큰 선행신호(바이럴·신상품)일수록 가치가 크다(실 라면 수출+해외검색 **+3.63%p**).

---

## 4. 통계 모델 — SARIMA / SARIMAX

statsmodels `SARIMAX`. 추세·계절을 네이티브로 처리해 차분/exog 충돌이 없다.

- **SARIMA** `order=(1,1,1)`, `seasonal_order=(1,1,1,12)` — 외생변수 없는 단변량(no-exog와 동급 통계 베이스라인).
- **SARIMAX** = SARIMA + 외생변수. exog는 미래값 미지이므로 **Stage1에서 예측한 값(`exog_future`)을 넣는다**(2단계 구조 재사용).

둘 다 `enforce_stationarity=False`, `enforce_invertibility=False`로 적합하고, **수렴 실패·비유한 예측 시 단계적 폴백**: SARIMAX → SARIMA → seasonal naive.

> 실측에서 SARIMA(통계)가 2단계 LightGBM exog를 이겼고, SARIMAX(통계+검색)가 최종 최우수가 되었다. 통계 base의 추세·계절 강점 + 검색 exog 결합의 시너지.

---

## 5. 평가 — 롤링 백테스트 + 다지표

단일 홀드아웃은 특정 윈도우에 좌우돼 분산이 크다 → **롤링 오리진 백테스트**로 여러 시점에서 평가해 평균한다.

### 5.1 롤링 오리진 (`_origins`, `evaluate_backtest`)

```
horizon = 12,  n_folds = 8,  step = 3,  lags = 12
```

최신 오리진 `(n − horizon)`에서 `step` 간격으로 과거로 `n_folds`개의 cut을 잡는다. **`step(3) < horizon(12)`이라 오리진이 겹쳐(overlapping)** 폴드 수가 늘고 skill 추정 분산이 줄어든다. 각 오리진에서 train/test를 나눠 naive/no-exog/two-stage/oracle(+SARIMA/SARIMAX)을 동시 평가.

> **oracle**(상한, 참고용): 미래 exog의 *실제값*을 안다고 가정한 이론적 상한. two-stage가 oracle에 얼마나 근접하는지 = Stage1 예측오차의 비용.

### 5.2 외생변수 순효과 분리 (누적 ablation)

no-exog / two-stage / oracle은 **완전히 동일한 선형 detrend + diff=0 파이프라인**을 쓰고 차이는 오직 'exog 사용 여부'뿐 → exog 순효과를 깨끗이 분리. `eval_kati`는 **검색 → +가격 → +환율 → +기온 → +이벤트** 순으로 누적해 각 신호의 한계효과(%p)를 측정한다.

### 5.3 유의성 — 폴드 승률 + 부트스트랩 CI (`_fold_stats`)

한계효과가 noise인지 정량화:
- **승률**: 폴드 중 개선된 비율(예: 8/8).
- **부트스트랩 90% CI**: 폴드별 개선치를 2000회 리샘플해 신뢰구간 산출. **CI가 0을 제외하면 유의**(검색: [+2.57, +4.82]%p).

(overlap 오리진이라 폴드가 완전 독립은 아님 → 보수적 해석.)

### 5.4 다지표

| 지표 | 의미 |
|------|------|
| **MAPE** | 평균 절대 백분율 오차(%). 주 비교 지표 |
| **RMSE** | 평균제곱근오차(타깃 단위). 절대 임팩트 |
| **sMAPE** | 대칭 MAPE. 과대/과소예측 대칭, 0 근방 견고 |
| **MASE** | 계절 naive 대비 스케일 정규화. **<1이면 계절 naive보다 우수**, 단위·계열 크기 무관 → 다국가/다SKU 비교에 적합 |

### 5.5 per-horizon 분해

스텝별(h=1/3/6/12) MAPE를 따로 집계해 **예측 지평이 길어질수록 오차가 어떻게 열화되는지** 본다.

---

## 6. Conformal 예측구간 — `conformal_band`

점예측에 불확실성을 동반시킨다. **분포 가정 없이** 백테스트 잔차로 구간을 보정:

```
1) 백테스트 각 폴드의 스텝별 '부호 있는 상대잔차' r = (y − ŷ)/ŷ 수집
2) horizon별로 잔차 분포를 경험적으로 모음 → 분위수 추정
3) coverage=0.8 → 하위 10%·상위 90% 분위수
4) lower = ŷ·(1+q_lo),  upper = ŷ·(1+q_hi)
```

- 전체 2단계 파이프라인 오차(**Stage1 exog 예측오차 + Stage2 + 추세**)를 모두 포함.
- horizon이 길수록 잔차 분산이 커져 **구간 폭이 자동으로 넓어진다**.
- 분위수를 **0으로 클램프**(`min(q_lo,0)`, `max(q_hi,0)`)해 모델이 한쪽으로 치우쳐도 `lower ≤ ŷ ≤ upper`를 보장.

---

## 7. 모델 선택 & 배포 — `eval_kati.main()`

향후 12개월에 대해 **후보 3종을 각각 점예측**한 뒤, **백테스트 MAPE가 가장 낮은 모델을 자동 배포**:

| 후보 | 설명 |
|------|------|
| 2단계(전체 exog) | 검색·가격·환율·기온·이벤트 결합 LightGBM |
| SARIMA | 통계, exog 없음 |
| SARIMAX(검색) | 통계 + Stage1 예측 검색 exog |

```
best = argmin(백테스트 MAPE)
점예측 = best의 forecast
구간   = best의 백테스트 잔차로 conformal_band → 80% lower/upper
→ data/processed/forecast_kati.csv  (forecast/lower/upper)
   backtest_kati.json 에 deployed_model 기록
```

이로써 데이터가 바뀌면(매일 cron) 그때그때 가장 잘 맞는 모델이 자동 선택된다.

---

## 8. 글로벌 다계열 모델 — `multi_series.py`

`ForecasterRecursiveMultiSeries`로 여러 관련 시계열을 **하나의 글로벌 모델**로 학습해 계열 간 패턴을 공유한다(계열별 독립 'local' 모델 대비). `differentiation=1`(exog 없어 무방).

`backtest_global_vs_local`로 동일 오리진·동일 회귀기에서 **global vs local** MAPE를 계열별·평균 비교(차이는 '계열 공유' 여부뿐).

> 글로벌 모델은 계열 유사도에 민감하다. **KATI 국가별 수출 패널**(유사 동학)에선 글로벌 공유가 **+1.71%p**, 이질·장기 계열에선 −. → 국가별 검색 exog는 구글 우세 시장(日·泰)만 선택 적용이 정답.

---

## 9. VoC 감성지표를 exog로 — `sentiment_index.py`

리뷰 코퍼스(date,text)에 VoC 파이프라인(aspect 추출 + lexicon 감성)을 적용해 **월별 순감성지수**(net = 평균(+1 pos / −1 neg / 0 neu))를 산출, 검색 baseline 대비 probe로 평가한다.

감성은 미래값 미지 → 검색·가격처럼 **Stage1에서 예측해야 하는 stochastic exog**(이벤트 더미 같은 known-future 아님). 실 리뷰 코퍼스(`data/raw/voc_reviews.csv`)가 없으면 데모 합성으로 '연결(plumbing)'만 검증한다(수치 무의미).

---

## 10. 핵심 설계 원칙 요약

1. **2단계 예측** — 미래 미지 exog는 먼저 예측해 결합.
2. **선형 detrend 트릭** — 차분 대신 추세 분리로 exog 활용 + 추세 외삽 동시 달성.
3. **롤링 백테스트** — 단일 홀드아웃 분산 회피, 폴드 증설로 추정 안정화.
4. **항상 베이스라인 비교** — naive·SARIMA를 넘지 못하는 ML은 배포하지 않는다.
5. **백테스트 승자 자동 배포** — 데이터 변화에 모델 선택이 적응.
6. **conformal 구간** — 점예측에 분포가정 없는 불확실성 동반.

> 수치·근거의 상세는 [`README.md`](../README.md), 데이터 출처는 [`04`](04-monthly-data-sources.md), 평가 결과는 [`03`](03-real-data-evaluation.md) 참조.
</content>
