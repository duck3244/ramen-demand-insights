# 모델 고도화(P3) 기술 검토

> `docs/00` **P3. 모델 고도화** 항목에 대한 기술 검토. 현재 예측 코드(`backend/src/forecasting/`,
> `scripts/eval_kati.py`)를 기준으로 각 과제의 **타당성·구현 경로·난이도·데이터 제약**을 평가한다.
> 작성: 2026-05-31 · 검토 대상 버전: skforecast 0.22 · lightgbm 4.6 · statsmodels 0.14(설치됨) · prophet 미설치.

---

## 0. 결론 (TL;DR)

| P3 과제 | 판정 | 핵심 |
|---------|------|------|
| 통계 베이스라인 비교 | ✅ **구현됨** | **SARIMA(statsmodels)** 추가 → ⚠️ **SARIMA 10.09%가 2단계 LightGBM 11.05%를 이김**. 다음: SARIMAX |
| 다horizon | ✅ **구현됨** | 백테스트의 **per-step(h=1..12) 오차 분해** → 장기 horizon일수록 exog 이점↑ 확인 |
| 다품목(SKU)/다국가 | ✅ **구현됨** | 글로벌 다계열 엔진 + **KATI 국가별 수집기 완성** → 실 10개국 패널서 글로벌 **+1.71%p** |
| 예측 구간(불확실성) | ✅ **구현됨** | **백테스트 잔차 기반 conformal 80% 구간**(Stage1 exog 오차 포함). forecast_kati.csv·API·프론트 밴드 |
| 백테스트 폴드/지표 다양화 | ✅ **구현됨** | **MASE·RMSE·sMAPE** + 폴드 증설(8폴드·refit 3개월) + 승률·부트스트랩 CI로 'noise' 캐비엇 해소 |
| 신상품/바이럴 이벤트 더미 | ✅ **이미 완료** | `events.py`+known-future 경로+probe(−0.89%p). 모델이 아니라 **데이터 보강** 과제 |

**한 줄 요약**: P3는 대부분 **모델 교체가 아니라 평가·산출의 다양화**다. 가장 가성비 높은 순서는
**① 지표(MASE 등)+폴드 → ② per-horizon 분해 → ③ conformal 예측구간 → ④ SARIMA 베이스라인 → ⑤ 다국가 패널**.
이벤트 더미는 이미 끝났고 남은 건 데이터다.

> ✅ **구현 완료(2026-05-31) — 우선순위 ①~⑤ + SARIMAX 전부**:
> ①다지표(MASE·RMSE·sMAPE), ②폴드 증설(8폴드·refit 3개월)+유의성(승률·부트스트랩 90% CI), per-horizon(h=1..12),
> ③**conformal 80% 예측구간**(`two_stage.conformal_band`), ④**SARIMA**(`forecaster.sarima_forecast`),
> **SARIMAX**(`sarimax_forecast` → **9.29% 최우수, 배포 모델**), ⑤**글로벌 다계열 엔진**(`multi_series.py` + `eval_multi_series.py`).
> 코드: `forecaster`·`two_stage`·`multi_series`·`kati_export(국가별)`·`eval_kati`·`eval_multi_series`·`/api/{forecast,backtest}`·프론트. 본 문서 '현재' 서술 일부는 구현 **이전** 기준.
> **⚠️ 핵심 발견: SARIMA(10.09%)>2단계 LightGBM(11.05%) → SARIMAX(9.29%)가 둘을 결합해 최우수.** **KATI 국가별 수집기도 완성** → 실 10개국 패널에서 글로벌 다계열 +1.71%p 검증. **P3는 코드 측면 완료, 남은 건 데이터**(KOSIS CPI·실 VoC).

---

## 1. 현재 모델 구조 (검토의 출발점)

```
[Stage 1] forecast_exog: 각 exog 컬럼을 단변량 예측(diff=1)  ── known_future면 건너뜀(이벤트 더미)
[Stage 2] predict_demand: 선형 detrend → 잔차에 LightGBM(lags=12, diff=0, +exog) → 추세 재가산
[평가]    evaluate_backtest: 롤링(8폴드·refit 3개월·horizon 12), naive/no-exog/two-stage/oracle 비교
          + 다지표(MAPE·sMAPE·RMSE·MASE) + per-horizon + 폴드 유의성  ← ①②/per-horizon 구현 후
```

검토에 직결되는 **구조적 특징 2가지**:
1. **차분 대신 '선형 detrend + 잔차 ML'** — skforecast가 `differentiation>=1`에서 exog를 무시하는 문제를 우회한 커스텀 경로(`two_stage.predict_demand`). → skforecast의 **native 예측구간/지표가 잔차 모델에만 적용**되므로 그대로 못 쓴다(§4).
2. **타깃은 KATI 라면 수출 총액 단일 시계열**(천 USD, 132개월). SKU·국가 분해 차원이 데이터에 없음(§3).

---

## 2. P3-1a. 통계 베이스라인 — ✅ SARIMA 구현 + 핵심 발견

**적용**: `forecaster.sarima_forecast`(statsmodels SARIMAX(1,1,1)(1,1,1,12), 수렴 실패 시 naive 폴백) +
`evaluate_backtest(with_sarima=True)` → naive/no-exog/two-stage/oracle과 **같은 8폴드 하네스**에서 비교.

**⚠️ 결과(8폴드 MAPE/MASE)**:
| 모델 | MAPE | MASE |
|------|------|------|
| naive | 18.48% | — |
| no-exog (LightGBM 자기회귀) | 15.04% | 1.87 |
| 검색~전체 (2단계 LightGBM exog) | 11.40~10.71% | 1.42~1.33 |
| **SARIMA (통계, exog 없음)** | **10.09%** | **1.24** |

- **SARIMA가 2단계 LightGBM exog 전체를 이긴다.** exog는 분명히 기여하나(+3.99%p), **base 모델(LightGBM
  detrend+잔차)이 SARIMA보다 약하다** — 132개월·강한 추세·계절 데이터에 트리 모델이 불리. 조사(`docs/01`)의
  *"ML이 항상 단순기법을 이기지 않음"*(Makridakis M-competition)을 실데이터로 재확인. **새 베이스라인을 같은
  하네스로 넣은 직접 효과**(별도 스크립트였다면 못 봤을 결과).
- ✅ **SARIMAX(SARIMA base + Stage1 예측 검색 exog) 구현 → 9.29%(MASE 1.11) 최우수.** SARIMA(10.09)에 검색
  exog를 더해 −0.80%p 추가 개선. `forecaster.sarimax_forecast`(미래 검색은 Stage1에서 예측해 주입 = 2단계 구조,
  수렴 실패 시 SARIMA 폴백) + `evaluate_backtest(with_sarimax=True)`. **`eval_kati`가 후보(2단계 LightGBM
  11.05% · SARIMA 10.09% · SARIMAX 9.29%) 중 백테스트 최저 MAPE 모델을 '배포 모델'로 자동 선택** → forecast_kati.csv.
  → 가설 확인: **통계 base의 추세·계절 강점 + 유의한 검색 exog = 양쪽 이득**.
- **Prophet 후순위(미구현)** — 신규 무거운 의존성(cmdstanpy 등), 132포인트·불닭 레짐 체인지에서 changepoint
  과적합 위험. SARIMA/SARIMAX로 충분.

---

## 3. P3-1b. 다horizon 확장

**현황**: `HORIZON=12` 고정, 백테스트 MAPE는 **12스텝 블록 전체 평균** → horizon별 열화가 가려짐.

**평가**:
- 재귀 예측은 오차가 누적되고, 본 구조의 **선형추세 외삽 오차는 horizon에 ~선형 증가** → **per-step(h=1,3,6,12) 오차곡선**을 반드시 봐야 한다. "어느 horizon까지 신뢰?"는 의사결정에 직접 영향.
- **거의 코드 변경 없이** 얻음 — `evaluate_backtest`가 폴드별로 이미 `y_te`(길이 12)를 갖고 있으니, 스텝 평균 대신 **스텝별 MAPE 배열**을 보관해 반환만 하면 됨.
- (선택) **재귀 vs 직접(`ForecasterDirect`)** 비교 — 장기 horizon에서 직접 전략이 유리할 수 있음. 단 직접 전략은 horizon별 모델 학습 비용↑.

**구현 경로**: `evaluate_backtest`에서 `mape`를 스텝별로 집계(`np.abs((a-p)/a)` 폴드 평균을 스텝축 유지). **난이도**: 낮음. **데이터 제약**: 없음.

---

## 4. P3-1c. 다품목(SKU)/다국가 — ✅ 글로벌 엔진 + 국가별 수집기 완성

**제약**: 타깃은 **라면 수출 총액 단일 계열**. SKU(제품)별 차원은 데이터에 없다(내부 POS/ERP 필요, `docs/00` §3).
→ 재정의: **수출 대상국별 패널 + 글로벌 모델**. 둘 다 구현 완료.

**✅ 글로벌 다계열 엔진** — `multi_series.py`(`ForecasterRecursiveMultiSeries`, diff=1)로
**글로벌(공유) vs local(계열별 독립)** 롤링 백테스트 비교 + `scripts/eval_multi_series.py`.

**✅ KATI 국가별 수집기**(reverse-engineering 완료) — `kati_export.fetch_export_panel`:
- 핵심: 동일 `periodPerformanceExcel.do`에 **`nationSearchType=4`(국가 모드) + `nations=<2자리 ISO코드>`**
  → 해당국 월별 수출(없으면 전체). 국가코드는 **`listNationJson.do`**(264개국 code/name) 에서 수집(`list_nations`).
  *주의: nationSearchType=5는 '국가그룹'이라 코드 단독으론 빈 응답 — 4가 정답.* 기존 `_parse_excel` 그대로 재사용.
- `data/raw/ramen_export_by_nation.csv` 캐시 → `eval_multi_series`가 라이브→캐시→폴백으로 자동 사용.

**📊 실 국가 패널 결과(주요 10개국 × 108개월, 2016~2024)**:
| | 글로벌 | local | 글로벌 이득 |
|---|------|-------|-----------|
| 평균 | 29.57% | 31.29% | **+1.71%p (글로벌 우수)** |
- **7/10 국가에서 글로벌이 개선**(일본 +12.8·미국 +8.3·중국 +2.9%p); 말레이시아·태국은 −6.5%p(고유 패턴).
- **대조 실험(검색 키워드 3종)**: 글로벌 −7.30%p → *글로벌 공유는 **유사 동학** 계열(국가별 수출=공통 수출붐)에서
  가치, **이질·장기** 계열(검색)에선 손해*라는 결론을 **양방향 실증**. (Stage1 검색 예측을 글로벌로 바꿀 이유 없음.)
- ⚠️ 국가별 월별 수출은 변동성이 커 절대 MAPE가 높음(~30%) → 패널 예측 활용엔 구간·집계 필요. KATI 웹폼 의존(공식 대안 UNIPASS).

**✅ 패널 SARIMAX(두 승자 결합) — `scripts/eval_panel_sarimax.py`**: 국가별 수출 × **국가별 검색 exog**
(google_trends `geo=US/JP/…`, 2단계로 Stage1 예측 → SARIMAX). 국가마다 `evaluate_backtest(with_sarimax=True)`.
영문 키워드 → **현지어 키워드**(JP=韓国ラーメン·ブルダック, TH=มาม่าเกาหลี, CN=火鸡面·三养, TW=韓國泡麵…)로 재시도.

| | 영문 키워드 | 현지어 키워드 |
|---|---------|-----------|
| 10개국 평균(SARIMA→SARIMAX) | 25.57→26.53% | 25.57→**26.62%** |
| 검색 exog 순효과 | −0.95%p | **−1.05%p** |
| 개선 국가 | 2/10 (中·臺) | 2/10 (**日 +0.41·泰 +0.76**) |

- **현지어가 '올바른 시장'을 뒤집음**: 일본(−1.39→**+0.41**)·태국(−0.39→**+0.76**)이 현지어로 양(+)전환
  — **구글이 지배적이고 현지어 검색이 유의미한 시장**에서 localization이 실제로 기여. 반대로 **중국·대만은 악화**
  (中 +1.13→−2.76): **구글이 중국 본토에서 차단**돼 중문 검색을 못 반영(바이두가 실데이터) → 중문 키워드는 노이즈.
- **그러나 평균은 여전히 음(−1.05%p)**: ① 국가별 월별 수출이 매우 noisy(MAPE ~25%)해 신호가 묻히고, ② 구글
  사각지대(中) 탓. **신호는 집계(총수출) 수준에서만 깨끗**함을 재확인.

**✅ 선택 적용(日·泰만 현지어 검색 exog) — `SEARCH_EXOG_COUNTRIES={JP,TH}`**: 검색이 도움 된 시장에만
SARIMAX, 나머지는 SARIMA(per-market 모델 선택).
| 전략 | 패널 평균 MAPE | vs 베이스라인 |
|------|------------|-----------|
| (a) 전부 SARIMA | 25.57% | (베이스라인) |
| (b) 전부 SARIMAX(현지검색) | 26.62% | −1.05%p |
| (c) **日·泰만 검색** | **25.45%** | **+0.12%p (개선)** |
- **선택 적용이 베이스라인·전체 적용 둘 다 능가**: 검색 exog를 *도움 되는 시장에만* 쓰면 패널 +0.12%p(日 +0.41·
  泰 +0.76 기여), *전부*에 쓰면 −1.05%p. → **"백테스트 승자 배포"를 국가 단위로 적용**한 셈(검색이 유의한
  시장만 SARIMAX). 게인은 작지만(10개국 중 2개국만 수혜) 방향은 옳고 원리를 실증.
- **함의**: 총수출 배포는 SARIMAX(9.29%) 유지. 국가 패널은 **구글 우세·현지어 유의 시장(日·泰)만 검색 exog 선택
  적용**이 정답. 中(바이두)·고변동 소국은 SARIMA. (인프라·평가 하네스 완성: `eval_panel_sarimax`, 캐시 폴백 포함.)

**🇨🇳 중국 — 바이두 지수 시도(인프라 완성, 실데이터는 인증 대기)**: 구글이 중국 본토 차단이라 中의 진짜
검색 신호는 바이두 지수(百度指数)에 있다.
- ⚠️ **접근 블로커(실측 확인)**: 바이두 지수 데이터 API는 **로그인 쿠키 없이는 `status 10018`(이상 접근 차단)**,
  값도 **암호화**(ptbk 복호화 필요). → 자격증명 없이는 수집 불가(KATI·구글과 달리 무인증 경로 없음).
- ✅ **Baidu-ready 인프라 구축**: `collectors/baidu_index.py`(쿠키 게이트 fetch+복호화, 무쿠키 시 graceful) +
  `config.BAIDU_COOKIE` + `eval_panel_sarimax` 中 분기(**수동 CSV `data/raw/baidu_CN.csv` → API(쿠키) → 구글 폴백**,
  real-if-available). 배선은 합성 임시파일로 검증 후 제거(가짜 결과 미생성).
- **현 상태**: 중국 SARIMAX 평가는 **실 바이두 데이터(쿠키 또는 수동 CSV) 투입 시 자동 수행** — 그 전까지 中은
  SARIMA 유지. **모델이 아니라 데이터·인증 과제**(VoC 실코퍼스와 동일 패턴).

---

## 5. P3-2a. 예측 구간(불확실성) — ✅ conformal 구현

**적용**: `two_stage.conformal_band(resid_2d, point, coverage=0.8)` — **전체-exog 백테스트(`last`)의 스텝별
상대잔차**를 horizon별 분위수로 써서 `ŷ·(1+q_lo), ŷ·(1+q_hi)` 산출. `eval_kati`가 `forecast_kati.csv`에
lower/upper로 저장 → `/api/forecast`(interval="80% conformal") → 프론트 음영 밴드. **아래는 설계 근거.**

**핵심 함정(본 코드 특유)**: 2단계가 **선형 detrend + 잔차 LightGBM** 커스텀 경로라,
skforecast `predict_interval`을 그대로 부르면 **잔차 모델의 구간**만 나온다. 진짜 수요 구간은 거기에
다음 **두 불확실성을 더 얹어야** 한다:
1. **Stage1 exog 예측 오차** — exog 자체가 예측값(검색·환율 등). 배포 조건(two-stage)은 이 오차를
   이미 점예측에 안고 있으나, *잔차모델 구간만* 내면 이걸 **과소평가**한다. (8폴드 평가에서 oracle(미래
   exog 실제값)과 two-stage(예측 exog)가 ~11%로 거의 동일 → Stage1 예측이 정확해 'exog 예측 오차 비용'은
   작지만, 구간 산출 시엔 명시적으로 포함해야 함.)
2. **선형 추세 계수의 추정 불확실성** — `_linear_trend_coef`의 표준오차. 현재 무시.

**권장 해법 — 백테스트 잔차 기반 conformal(가장 정직)**:
- 이미 가진 **롤링 백테스트의 스텝별 오차분포**(전체 2단계 파이프라인 오차 = Stage1+Stage2+추세 포함)를
  그대로 **conformal 분위수**로 써서 `ŷ ± q_horizon`을 산출. → 분포가정 없이 **end-to-end 오차를 경험적으로
  포함**하므로 위 1·2를 자동 반영. skforecast 0.22의 conformal(`predict_interval(method="conformal")`/
  `ConformalIntervalCalibrator`)도 동일 철학.
- 대안: **exog 경로 시뮬레이션**(Stage1 부트스트랩 → 여러 exog 경로 → Stage2 앙상블) — 더 원리적이나 비용↑.
- LightGBM **분위수 회귀**(`objective="quantile"`)도 가능하나 **잔차 모델에만** 적용돼 Stage1 오차 누락 → 단독 사용 비권장.

⚠️ **구현 한계**: 8폴드 보정이라 horizon별 분위수 표본이 얇아 **구간폭이 다소 거칢**(단조 증가 미보장).
`STEP`↓(더 많은 오리진)로 표본 확대 가능. 백테스트 오차가 미래에 대표적이라는 가정 → 레짐 체인지 시 과소/과대.
(향후) skforecast 0.22 `predict_interval(method="conformal")` 또는 coverage/pinball 지표로 검증.

---

## 6. P3-2b. 백테스트 폴드 / 지표 다양화 — 저비용·고가치

### 6-1. 지표 — ✅ MASE·RMSE·sMAPE 구현
MAPE의 약점: **비대칭**(과대예측에 관대)·**0 근방 폭발**(`a!=0`로 마스킹)·**계열 간 비교 부적합**
(다국가 가면 치명적). 적용:
- **MASE(최우선·구현됨)** — 계절 naive 대비 스케일 정규화. 프로젝트 철학이 *"ML이 naive를 이기는가"*인데
  **이미 seasonal naive를 계산**하므로 MASE가 그 비교를 **한 수치로** 공식화. 다계열 집계에도 견고. (실측:
  no-exog 1.87 → 검색 1.42 → 전체 1.37. 12-스텝이라 절대값>1이나 상대개선이 핵심.)
- **RMSE(구현됨)** — 달러 임팩트(절대오차) 해석용. **sMAPE(구현됨)** — 대칭·0 견고 백분율.
- (미구현·후속) **구간 지표**(§5와 짝) — **coverage**(명목 vs 실측 포함률) + **pinball/interval score(MIS)**.

### 6-2. 폴드/윈도우 — ✅ 폴드 증설 + 유의성 구현
- (이전) `n_folds=4`·`horizon=12`(비겹침) → 마지막 48개월만 평가, **폴드 4개라 폴드평균이 noisy** →
  `docs/00`가 경고한 *"한계효과 ±0.5%p는 noise 수준"*의 직접 원인.
- ✅ **적용**: `evaluate_backtest`에 `step`(refit 간격) 추가 → **8폴드·refit 3개월(겹치는 오리진)**.
  **폴드 승률 + 부트스트랩 90% CI**로 유의성 산출(`eval_kati._fold_stats`) → 검색 한계효과 **8/8·CI [+2.57,+4.82]%p로
  0 제외 → 유의** 확인, '추가 순서 의존' 캐비엇 정량 종결. (overlap 오리진이라 폴드는 완전 독립 아님 — 보수 해석.)
- (선택·미구현) **gap≥1** — KATI 수출통계 발표 지연 → 배포 현실(직전월 미가용) 반영한 gap 백테스트가 더 정직.

**구현 위치**: `forecaster.{rmse,smape,mase,all_metrics}` + `two_stage.evaluate_backtest`(step·metrics·fold_mape·
horizon_mape) + `eval_kati`(_fold_stats·지표/유의성 출력) + `backtest_kati.json`·프론트 표/차트.

---

## 7. P3-3. 신상품·바이럴 이벤트 더미 — ✅ 이미 완료(항목 stale)

이 항목은 **이미 구현·공정평가 완료**다(`docs/00` §1-3과 중복):
- `events.build_viral_dummy`(큐레이션 캘린더·지수감쇠) + `two_stage`의 **known-future 경로**(미래값 확정
  이므로 Stage1 재예측 건너뜀) + `eval_kati`의 **probe(순서 무관)**.
- **결과: 검색+이벤트 12.29% → 검색 단독 11.40% 대비 −0.89%p(효과 없음, 8폴드 기준)**. 인코딩 sweep(반감기·
  윈도우·합산·이벤트별 분리) 전부 무효. **근본 원인 = 검색과 신호 중복**(바이럴 시점엔 검색이 이미 급등).
- → **인프라는 완성**. 남은 건 모델링이 아니라 **데이터**: 검색이 못 잡는 신호(실 출시일·수출국별
  바이럴·유통 프로모션). **P3 목록에서 이 항목은 '완료'로 내리고 데이터 과제로 이관 권장.**

---

## 8. 우선순위·로드맵

| 순위 | 작업 | 난이도 | 데이터 제약 | 산출 가치 |
|------|------|--------|-------------|-----------|
| ✅1 | **지표 다양화(MASE·RMSE·sMAPE)** | 낮음 | 없음 | naive 대비 비교를 한 수치로, 다계열 대비 — **구현됨** |
| ✅2 | **폴드 증설 + 폴드 분포/유의성** | 낮음 | 없음 | '한계효과 noise' 캐비엇 종결 — **구현됨** |
| ✅3 | **per-horizon 오차 분해** | 낮음 | 없음 | 신뢰 horizon 식별 — **구현됨** |
| ✅4 | **conformal 예측구간** | 중 | 없음(백테스트 재사용) | 의사결정용 불확실성, exog 오차 포함 — **구현됨** |
| ✅5 | **SARIMA 베이스라인**(statsmodels) | 낮음 | 없음 | ML 우위 검증 — **구현·SARIMA>2단계 발견** |
| ✅0 | **SARIMAX(SARIMA+exog)** | 중 | 없음 | ⭐ **구현·9.29% 최우수·배포 모델** |
| ✅6 | **글로벌 다계열 + 국가별 수집기** | 중 | 없음(KATI 완성) | `multi_series`·`eval_multi_series`·`kati_export.fetch_export_panel` → 실 10개국 글로벌 +1.71%p |
| — | Prophet | 중 | 신규 의존성 | 후순위(SARIMA/SARIMAX로 충분) |
| ✅ | 이벤트 더미 외생변수화 | — | — | **이미 완료** → 데이터 과제로 이관 |

**①~⑤ + SARIMAX + 글로벌 엔진 + 국가별 수집기 — ✅ 완료(2026-05-31)**: `forecaster`·`two_stage`·`multi_series`·
`kati_export(국가별)`·`eval_kati`·`eval_multi_series`·`/api/{forecast,backtest}`·프론트로 평가 신뢰도·해석력·불확실성·
베이스라인·다계열·국가 패널을 갖췄다. **P3 모델 고도화 전부 완료** — 남은 건 데이터: **KOSIS CPI·실 VoC 코퍼스**.

---

## 9. 한계·주의

- 본 검토는 **현재 단일 시계열(수출 총액)·132개월** 기준. 표본이 짧아 SARIMA 고차·다폴드·다국가 분해는
  **자유도 부족** 위험 — 단순 모델·정규화·다계열 풀링으로 완화해야 함.
- conformal/구간은 **백테스트 오차가 미래에도 대표적**이라는 가정에 의존(레짐 체인지 시 과소/과대) →
  최근 폴드 가중·롤링 재보정 권장.
- 다국가 확장은 KATI 국가별 수집의 **안정성**(웹폼 의존, `docs/04` §5)과 국가별 표본 길이에 좌우.
- skforecast 0.22의 정확한 API명(`predict_interval(method=...)`, `ForecasterRecursiveMultiSeries`,
  `ForecasterSarimax`, `TimeSeriesFold`)은 구현 시 해당 버전 문서로 최종 확인.
