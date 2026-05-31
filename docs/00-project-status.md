# 프로젝트 진행 현황 & 로드맵

> 라면 수요예측 & 고객 니즈 분석 자동화 프로젝트의 현 상태와 남은 과제 정리.
> 최종 업데이트: 2026-05-31 · 이 문서는 docs 폴더의 인덱스 역할을 한다.

> 📁 **2026-05-31 모노레포 재구성**: 기존 Python 코드는 모두 `backend/`로 이동(`backend/src`, `backend/scripts`, `backend/data`, `backend/requirements.txt`). 신규 `backend/app/`(FastAPI) + `frontend/`(React+Vite+Tailwind, **Node 18 고정**) 추가. **스크립트·API는 `backend/`를 cwd로 실행**한다(경로는 파일 기준 상대라 코드 무수정 동작). 풀스택 기술 검토: [`05-frontend-tech-review.md`](05-frontend-tech-review.md).

---

## 0. 한눈에 보기

| 영역 | 상태 | 비고 |
|------|------|------|
| 방법론·데이터·법적 조사 | ✅ 완료 | docs 01~04 |
| 수요예측 엔진(skforecast) | ✅ 완료 | `forecaster.py` |
| 2단계 외생변수 결합 | ✅ 완료 | `two_stage.py` (검증됨) |
| 구글 트렌드 수집 | ✅ 완료 | `google_trends.py` |
| **KATI 라면 월별 수출 실데이터 수집** | ✅ 완료 | `kati_export.py` (132개월) |
| 실데이터 재평가(라면 수출/Walmart) | ✅ 완료 | `eval_kati.py`, `eval_real.py` |
| 네이버 데이터랩 수집 | 🟡 코드 보유·미활성 | `naver_datalab.py` (phase 2) |
| **가격 외생변수 수집** | 🟡 코드 완료·CPI 키 대기 | `kr_price.py` (KOSIS CPI + 수출 단가 proxy) |
| **환율·기온 외생변수 수집** | ✅ 완료(무료·키 불필요) | `fx_rate.py`(USD/KRW), `weather.py`(서울 기온) |
| **신상품/바이럴 이벤트 더미** | ✅ 코드 완료(효과는 음) | `events.py` + two_stage '미래값 기지' 경로 |
| **다변량 외생변수 2단계(검색·가격·환율·기온·이벤트)** | ✅ 완료(재평가됨) | `eval_kati.py` 누적 ablation + probe |
| **VoC(리뷰 aspect·감성) 파이프라인** | 🟡 PoC 완료·Claude 키 대기 | `backend/src/voc/*`, `scripts/voc_poc.py` (규칙 baseline 동작) |
| **백엔드 API (FastAPI)** | ✅ MVP 동작 | `backend/app/main.py` (health·forecast·backtest·voc + dist SPA 서빙) |
| **프론트엔드 (React+Vite+Tailwind, Node18 고정)** | ✅ MVP 동작 | `frontend/` 차트·ablation표, StaticFiles 단일 프로세스. 검토: docs/05 |
| 국내 소매 판매량 데이터 | ⬜ 미확보 | 라이선스 제약(닐슨)·내부 ERP 필요 |
| 자동화·대시보드 | 🟡 cron 매일 + 대시보드 동작 | cron 스케줄러·React 대시보드 완료, Airflow는 미착수 |

범례: ✅ 완료 · 🟡 부분/대기 · ⬜ 미착수

---

## 1. 완료된 작업

### 1-1. 조사 (docs/)
- **[01-research-report.md](01-research-report.md)** — 수요예측·VoC 방법론, 데이터 소스, 크롤링 법적 고려, 아키텍처 종합 조사(26소스→검증).
- **[02-open-questions-data-sources.md](02-open-questions-data-sources.md)** — 네이버 데이터랩/구글 트렌드 API 약관·쿼터·접근법.
- **[03-real-data-evaluation.md](03-real-data-evaluation.md)** — Walmart 실데이터로 2단계 exog 파이프라인 검증.
- **[04-monthly-data-sources.md](04-monthly-data-sources.md)** — 라면 월별 실데이터 수집 가능성 + KATI 수집기 + 실데이터 재평가.
- **[05-frontend-tech-review.md](05-frontend-tech-review.md)** — 단일 사용자 MVP 풀스택(Node18 고정 React+Vite+Tailwind+FastAPI) 기술 검토 + 검증 로그.
- **[06-model-enhancement-review.md](06-model-enhancement-review.md)** — P3 모델 고도화(통계 베이스라인·다horizon·다SKU·예측구간·폴드/지표) 기술 검토 + 우선순위.

### 1-2. 코드 (구현·검증 완료)
- **수집**: `google_trends.py`(구글 트렌드), `kati_export.py`(KATI 라면 월별 수출, agcd=16231; **국가별 패널 `fetch_export_panel`**·`nations`=ISO코드·`list_nations`), `kr_price.py`(통계청 KOSIS 라면 CPI[키 필요] + KATI 수출 단가 proxy[키 불필요]), `fx_rate.py`(USD/KRW 월평균, Frankfurter/ECB·무료), `weather.py`(서울 월평균기온, Open-Meteo·무료), `events.py`(신상품/바이럴 이벤트 더미, 큐레이션 캘린더·지수감쇠), `baidu_index.py`(중국 바이두 지수, 쿠키 게이트·복호화·graceful).
- **예측**: `forecaster.py`(LightGBM·naive·**SARIMA·SARIMAX**·MAPE/RMSE/sMAPE/MASE), `two_stage.py`(Stage1 외생변수 예측 → Stage2 수요예측 + 롤링 백테스트[8폴드·다지표·per-horizon·유의성·**conformal 구간**], 다컬럼 exog 지원), `multi_series.py`(글로벌 다계열 모델 global vs local).
- **실행**: `run_mvp.py`(합성 데모), `eval_kati.py`(실 라면 수출 다변량 + SARIMA/SARIMAX + **백테스트 승자 배포** + conformal 구간, 라이브 실패 시 캐시 fallback), `eval_real.py`(Walmart), `eval_multi_series.py`(글로벌 다계열 엔진), `eval_panel_sarimax.py`(국가별 수출×국가별 검색 SARIMAX).
- **VoC(P2)**: `src/voc/`(aspects 분류체계 · `aspect_claude` LLM 추출[키 필요, 강제 tool use+프롬프트 캐싱] · `aspect_rule` 규칙 baseline · `sentiment` lexicon 분류 · `evaluate` P/R/F1·감성정확도 · `sentiment_index` 월별 감성지표→exog 브리지), `naver_shopping.py`(제품 탐색, 키 필요), `scripts/voc_poc.py`(end-to-end PoC). `eval_kati`가 VoC 감성을 Stage1 예측 exog로 연결(probe).

### 1-3. 핵심 검증 결과 — 2단계 외생변수 순효과
| 데이터셋 | exog 효과 | 의미 |
|----------|-----------|------|
| 합성 라면(매끄러운 검색) | +0.29%p | 자기회귀 lag가 흡수 |
| **실 라면 수출 + 해외 검색** | **+3.63%p**(검색 단독) | 해외 검색(불닭 바이럴)이 수출 선행정보 보유 (다변량 전체 순효과 +3.99%p) |
| Walmart 실매출 + 실외생변수 | +3.30%p | 외부 요인이 매출을 강하게 구동 |
→ **외생변수는 자기회귀로 설명 안 되는 실질·선행 정보를 담을수록 기여가 크다**(합성 ≪ 실데이터 라면·Walmart).

#### 다변량 재평가 — 2026-05-31 (`eval_kati.py`, **8폴드·refit 3개월** 롤링 MAPE, 누적 ablation)
> P3 ①~⑤ 반영: **폴드 증설(겹치는 오리진 8개)** + **다지표(MAPE·sMAPE·RMSE·MASE)** + **per-horizon 분해** + **폴드 유의성** + **SARIMA 통계 베이스라인** + **conformal 예측구간**. (이전 4폴드·비겹침 대비 최근 고성장 구간 비중↑ → no-exog가 더 어려워지고 exog 기여폭↑.)

| 구성(누적) | MAPE | MASE | 승률 | 한계효과 |
|------|------|------|------|------|
| naive | 18.48% | — | — | (베이스라인) |
| **SARIMA (통계, exog 없음)** | **10.09%** | **1.24** | — | ⭐ **최우수 단일 모델** |
| no-exog (자기회귀, LightGBM) | 15.04% | 1.87 | — | — |
| 검색 | 11.40% | 1.42 | 8/8 | **+3.63%p** (개선) |
| +가격(수출 단가 proxy) | 10.91% | 1.36 | 8/8 | +0.49%p |
| +환율(USD/KRW) | 10.89% | 1.36 | 8/8 | +0.02%p |
| +기온(서울) | 10.71% | 1.33 | 8/8 | +0.19%p |
| +신상품/바이럴 더미 | 11.05% | 1.37 | 7/8 | −0.34%p |
→ exog 총 순효과(no-exog→전체) **+3.99%p**, oracle 상한 11.22%.
- ⚠️ **핵심 발견 — SARIMA(10.09%)가 2단계 LightGBM exog(11.05%)를 이긴다.** 즉 외생변수는 분명히 기여하지만(+3.99%p), **LightGBM detrend+잔차 base 모델 자체가 SARIMA보다 약하다**. 조사(`docs/01`)의 *"ML이 항상 단순기법을 이기지 않음"*(Makridakis)을 실데이터로 재확인.
- ✅ **그래서 SARIMAX(SARIMA base + Stage1 예측 검색 exog) 구현 → 9.29%(MASE 1.11)로 전 모델 중 최우수.** SARIMA의 추세·계절 강점 + 검색 exog(+3.63%p·유의)가 결합. `eval_kati`가 이를 **배포 모델로 자동 선택**(forecast_kati.csv).
- **검색이 지배적 유용 신호**(불닭 바이럴) — **폴드 승률 8/8, 부트스트랩 90% CI [+2.57, +4.82]%p로 0 제외 → 통계적으로 유의**(이전 'noise 수준' 캐비엇 해소).
- 가격·환율·기온은 미미하게 기여(±0.5%p 내), 이벤트 더미만 −. ⚠️ 누적 한계효과는 **추가 순서에 의존**.
- **per-horizon**: 검색·전체 exog의 이점은 **horizon이 길수록 커짐**(h=12 MAPE: no-exog 21.6% → 검색 16.7% → 전체 15.5%). no-exog의 추세 외삽 오차가 장기에서 급격히 악화.
- **예측구간(conformal)**: 향후 12개월 점예측에 **백테스트 잔차 기반 80% 구간**을 첨부(`forecast_kati.csv`의 lower/upper, `/api/forecast` band). 전체 2단계 파이프라인 오차(Stage1 exog 예측오차 포함)를 경험적으로 반영. ⚠️ 8폴드 보정이라 구간이 다소 거칢 → STEP↓로 표본 확대 가능.
- **이벤트 더미 공정 평가(probe, 순서 무관)**: 검색+이벤트 12.29% → 검색 단독(11.40%) 대비
  **−0.89%p (개선 없음)**. **인프라(미래값 기지 deterministic 경로 + 이벤트 캘린더)는 완성**됐으나
  수출 예측엔 효과 없음. 인코딩 sweep(2026-05-31)으로 원인 규명:
  - **반감기(6~72개월) 효과 0** — 트리 모델은 단일 피처 단조변환에 불변, max-지수감쇠는
    '최근 이벤트 경과개월' 순위만 담고 그 순위가 반감기와 무관(→ 반감기 튜닝은 무의미).
  - **모양 변형도 무효** — 윈도우·합산·누적카운트·이벤트별 분리(5컬럼) 모두 baseline 못 넘김
    (최선 6개월 윈도우 −0.10%p, noise 수준).
  - **근본 원인: 검색과 중복** — 바이럴 시점엔 검색이 이미 급등 → 검색이 바이럴의 실시간
    proxy라 별도 이벤트 더미가 추가 정보를 못 줌.
- 후속: 국내 라면 CPI(KOSIS 키) 등 '실질·선행 정보'가 큰 신호 위주로 보강.

### 1-4. 구현 중 확정한 기술 결정(재현 위해 기록)
- `differentiation>=1`이면 skforecast가 **exog를 무시** → exog 경로는 '선형 detrend + 잔차예측 + 추세 재가산'으로 해결.
- 단일 홀드아웃은 분산 큼 → **롤링 4폴드 백테스트**로 평가.
- 검색트렌드는 미래값 미지 → **2단계 예측** 필수. 검색을 수요 **선행(lead) 정렬**하면 기여↑.
- KATI 수출 필터: `products=16231` + `classification=3` 필수(없으면 품목전체).
- **미래값 기지(known-future) exog 경로**: 이벤트 더미·캘린더처럼 미래값이 확정적인 변수는
  Stage1 재예측을 건너뛰고 그대로 사용(`two_stage.forecast_exog(known_future=...)`,
  `evaluate_backtest(deterministic_cols=...)`). 재예측 노이즈를 피하는 구조.

---

## 2. 남은 과제 (우선순위 순)

### P1. 데이터 확장
- [~] **국내 소비자가격 외생변수 추가** — `kr_price.py`로 통계청 KOSIS 라면 CPI 수집기 구현(키 발급 대기). 키 없는 동안 KATI 수출 단가 proxy로 다변량 파이프라인 검증 완료. → KOSIS 키 발급 후 CPI로 재평가 필요.
- [x] **다변량 외생변수 통합(검색·가격·환율·기온·이벤트)** — `eval_kati.py`가 누적 ablation + probe로 각 신호 한계효과 분리. 환율(`fx_rate.py`)·기온(`weather.py`)은 무료·키 불필요로 즉시 동작.
- [x] **신상품/바이럴 이벤트 더미** — `events.py`(큐레이션 캘린더) + two_stage '미래값 기지' 경로 구현. 단, 현 캘린더로는 수출 예측에 효과 없음(−0.89%p) → 이벤트 정의 보강 필요.
- [ ] **국내 소매 판매량 확보(선택)** — 무료 불가(닐슨 라이선스). 내부 ERP/POS 또는 유료 데이터 필요. 미확보 시 '수출+검색' 중심 유지.
- [ ] (phase 2) **네이버 데이터랩 활성화** — 내수 검색·쇼핑 트렌드. `naver_datalab.py` 코드 보유, 키 발급 필요.

### P2. VoC(고객 니즈·감성) 분석 — 파이프라인 PoC 완료(2026-05-31)
- [~] 네이버쇼핑 라면 **리뷰 수집** — `naver_shopping.py`로 제품 탐색 구현(키 필요). ⚠️ 네이버 공식 API는 리뷰 '본문' 미제공 → 리뷰는 제휴/내부 데이터 또는 robots.txt·법적(docs/01 §2-1) 준수 크롤링 필요. PoC는 큐레이션 gold 샘플(16건) 사용.
- [x] **하이브리드 aspect 추출 + 감성 분류** — `aspect_claude`(LLM, 키 발급 시) / `aspect_rule`(규칙 baseline) + `sentiment`(lexicon). aspect 추출과 감성 분류 단계 분리(조사 결정 준수).
- [x] **한국어 라면 도메인 정확도 직접 측정** — `evaluate` + gold 샘플. **규칙 baseline 실측: aspect F1=0.96, 감성정확도 0.72**(`scripts/voc_poc.py`). ⚠️ 키워드가 소규모 gold에 맞춰져 검출 F1은 낙관적; 감성(lexicon)이 약점(매운맛·건강 evidence 모호). → Claude 추출 + held-out 확대로 재측정 필요.
- [x] 니즈 트렌드 ↔ 수요예측 연계 — `sentiment_index.monthly_sentiment`로 월별 순감성지수 산출 → `eval_kati`가 **Stage1 예측 exog로 연결**(감성=미래 미지 stochastic, probe로 평가). ⚠️ 2014~2024 월별 실 리뷰 코퍼스 부재 → 현재는 데모 합성으로 '연결(plumbing)'만 검증(수치 무의미). 실 코퍼스(`data/raw/voc_reviews.csv`: date,text) 투입 시 자동 실측 전환.

### P3. 모델 고도화 — 기술 검토 완료([06-model-enhancement-review.md](06-model-enhancement-review.md))
- [x] **백테스트 폴드/지표 다양화** — **MASE·RMSE·sMAPE** 추가(`forecaster.py`) + **폴드 증설(8폴드·refit 3개월, 겹치는 오리진)** + **폴드 승률·부트스트랩 90% CI**로 유의성 산출 → '한계효과 noise' 캐비엇 종결(검색 8/8·CI 0 제외).
- [x] **다horizon(per-step 오차 분해)** — `evaluate_backtest`가 스텝별 MAPE(h=1..12)를 산출, `eval_kati`·`/api/backtest`·프론트 차트로 노출. **장기 horizon일수록 exog 이점↑** 확인.
- [x] **예측 구간(불확실성)** — **백테스트 잔차 기반 conformal 80% 구간** 구현(`two_stage.conformal_band`). 전체 2단계 오차(Stage1 exog 예측오차 포함) 경험 반영 → `forecast_kati.csv`(lower/upper)·`/api/forecast`·프론트 밴드.
- [x] **통계 베이스라인(SARIMA) + SARIMAX** — `forecaster.sarima_forecast`·`sarimax_forecast`(statsmodels) + `evaluate_backtest(with_sarima/with_sarimax=True)`. **SARIMA 10.09% > 2단계 LightGBM 11.05%**, **SARIMAX(검색) 9.29%로 최우수** → `eval_kati`가 백테스트 승자를 배포.
- [x] **다품목(SKU)/다국가 — 글로벌 모델 + 국가별 수집기** — `multi_series.py`(`ForecasterRecursiveMultiSeries`, global vs local 백테스트) + `eval_multi_series.py` + **KATI 국가별 수집기 완성**(`kati_export.fetch_export_panel`, `nationSearchType=4`+`nations=ISO코드`, `listNationJson.do`로 코드). **실 국가 패널(주요 10개국×108개월)에서 글로벌 모델이 +1.71%p 우수**(7/10 국가 개선; 일본 +12.8·미국 +8.3%p). 반면 이질·장기 검색 키워드에선 글로벌 −7.30%p → *글로벌 공유는 유사 동학 계열에서 가치*라는 결론을 실데이터로 양방향 실증.
- [ ] (후순위) **Prophet** — 신규 무거운 의존성·132포인트엔 과함. SARIMA로 충분.
- [x] **신상품·바이럴 이벤트 더미** — `events.py`+known-future 경로+probe로 **구현·공정평가 완료**(−0.89%p, 검색과 중복). 남은 건 모델이 아니라 데이터(실 출시일·국가별 바이럴) → P1/데이터 과제로 이관.
- 우선순위: ✅① 지표+폴드 → ✅② per-horizon → ✅③ conformal 구간 → ✅④ SARIMA → ✅ SARIMAX(승자 배포) → ✅⑤ 글로벌 다계열(+KATI 국가별 수집기, 실 패널서 글로벌 +1.71%p). **P3 모델 고도화 전부 구현 완료(2026-05-31).** 남은 건 **데이터**: KOSIS CPI · 실 VoC 코퍼스. 상세: docs/06.

### P4. 자동화·산출
- [ ] **Airflow DAG** — 수집(KATI·트렌드·가격·리뷰) → 분석 → 예측 주기 실행.
- [ ] **대시보드** — 수요 forecast + 니즈/감성 트렌드 + 신상품 신호.
- [ ] 데이터 검증·이상치 처리·증분 적재(데이터 레이크).

---

## 3. 알려진 한계·리스크
- **타깃이 '수출'**(국내 소매 판매량 아님). 국내 수요는 별도 데이터 필요.
- **KATI 수집기는 웹폼 파라미터 의존** → 사이트 변경 시 취약. 공식 대안: 관세청 UNIPASS Open API.
- **해외 구글 트렌드**는 일본 라멘 등 노이즈 포함 → 한국 라면 수출과 부분적 연결.
- **LLM 감성분석의 한국어 라면 도메인 성능 미검증**(외삽 상태) — VoC PoC는 규칙 baseline 실측(F1 0.96/감성 0.72)까지. Claude 경로·held-out 확대 전까지 수치는 잠정.
- **VoC 리뷰 데이터 부재** — 네이버 공식 API는 리뷰 본문 미제공. 현 PoC는 큐레이션 16건 gold(소규모·키워드 적합) → 일반화 한계, 실리뷰 확보 필요.
- **크롤링**은 형사 무죄와 별개로 부정경쟁방지법 민사 리스크 — 공식 API 우선.
- pytrends(2025-04 아카이브)·라이브러리 버전 변동성 → 정기 점검 필요.
- **환율·기온 외부 API**(Frankfurter/ECB, Open-Meteo)는 무료·키 불필요지만 가용성·스키마 변동 가능 → `eval_kati`는 라이브 실패 시 `data/raw` 캐시로 자동 대체.
- **다변량 한계효과는 ablation 추가 순서에 의존**(조건부 효과) → 신호 우선순위 단정 금지.
- **배포 forecast 모델 = 백테스트 승자(SARIMAX 9.29%)** — `eval_kati`가 후보(2단계 전체exog 11.05% · SARIMA 10.09% · SARIMAX검색 9.29%) 중 최저 MAPE 모델을 자동 선택해 `forecast_kati.csv` 생성. 구간도 해당 모델의 잔차로 보정.
- **conformal 예측구간은 8폴드 보정** — 표본이 얇아 horizon별 구간폭이 다소 거칢(단조 증가 미보장). 모델이 체계적 편향(SARIMAX는 장기 과소예측)이면 하한이 점예측에 붙어(한쪽 위험만 표시) — 0 클램프로 점예측은 항상 구간 안. STEP↓로 표본 확대 가능. 백테스트 오차가 미래에 대표적이라는 가정 의존.
- **글로벌 다계열 모델은 계열 유사도에 민감** — 실 국가 패널(10개국)에선 글로벌이 +1.71%p 우수하나, 이질·장기 계열(검색 키워드)에선 −7.30%p. 국가별 월별 수출은 변동성이 커 절대 MAPE 자체가 높음(평균 ~30%) → 패널 forecast를 의사결정에 쓰려면 구간·집계 필요. **국가별 수집은 KATI 웹폼 의존**(사이트 변경 시 취약, 공식 대안 UNIPASS).
- **패널 SARIMAX — 검색 exog는 '전부 적용' 시 무효, '선택 적용' 시 유효**. 현지어 검색을 *전 국가*에 쓰면 −1.05%p(국가별 수출이 noisy·中은 구글 차단)이나, **도움 되는 시장(日·泰)에만 선택 적용**하면 패널 +0.12%p로 베이스라인·전체적용 모두 능가(日 −1.39→+0.41, 泰 −0.39→+0.76; 현지어 전환 효과). → **per-market 모델 선택**(검색 유의 시장만 SARIMAX, 나머지 SARIMA)이 정답. 총수출 배포는 SARIMAX(9.29%) 유지.
- **중국 — 바이두 지수 인프라 완성, 실데이터는 인증 대기**. 구글이 중국 본토 차단이라 中 검색은 바이두 지수에 있으나, **바이두 API는 로그인 쿠키 없이 status 10018(차단)+값 암호화** → 무인증 수집 불가(실측 확인). `baidu_index.py`(쿠키 게이트 fetch+복호화) + `eval_panel_sarimax` 中 분기(수동 CSV `baidu_CN.csv` → API → 구글 폴백, 배선 검증 완료) 구축. **쿠키/CSV 투입 시 中 SARIMAX 자동 평가** — 모델이 아니라 데이터·인증 과제.

---

## 4. 바로 다음에 할 일 (추천)
> ✅ **P3 모델 고도화 완료** — ①~⑤ + SARIMAX(9.29% 배포) + 글로벌 다계열 + **KATI 국가별 수집기**(글로벌 +1.71%p) + **패널 SARIMAX**(국가별 검색 exog 결합·검증). **남은 건 모두 데이터 확보**:
> ⭐ **다음(전부 데이터·인증 과제) — KOSIS CPI 키**(국내 가격 exog) · **실 VoC 코퍼스**(감성지표 실측) · **바이두 쿠키/CSV**(중국 검색 → 패널 SARIMAX 中 자동 평가). 패널 SARIMAX 모델링은 영문·현지어·선택적용까지 검증 완료, 바이두 인프라도 완성(인증만 대기).

1. **KOSIS 키 발급 → 국내 라면 CPI로 가격 외생변수 재평가**. 현재 수출 단가 proxy는 순기여가 음(−)이었으므로, 내수 가격 신호로 실제 가치를 검증. (`KOSIS_API_KEY` 설정 → `eval_kati` 자동 사용. 라면 품목코드 `objL1`는 `kr_price.py` 상수에서 KOSIS 메타로 확인 후 교체.)
2. **이벤트 더미 보강** — 현 캘린더는 수출 예측에 무효(−0.89%p). 인코딩 튜닝(반감기·윈도우·합산·이벤트별 분리)은 모두 무효로 확인됨 → 원인이 '검색과의 신호 중복'이므로, **검색이 못 잡는 이벤트 신호**(실 출시일·수출국별 바이럴·유통 프로모션)를 확보해야 효과 기대. (인프라는 완성: `events.py` + 미래값 기지 경로.)
3. **VoC 고도화** — 파이프라인 PoC + 2단계 exog 연결까지 완료(`scripts/voc_poc.py`, `eval_kati` VoC probe). 다음: ① **날짜 있는 실 리뷰 코퍼스 확보**(제휴/합법적 수집) → `data/raw/voc_reviews.csv`로 데모 합성을 실측 감성지표로 전환(현재 최우선 블로커), ② `ANTHROPIC_API_KEY` 설정 → Claude aspect 추출로 baseline 대비 정확도 개선 측정, ③ 감성 lexicon → 한국어 fine-tuned 모델로 교체.

4. **프론트엔드 MVP 구현** — 스캐폴드·기술검토(docs/05) + recharts 차트 + `/api/backtest` ablation 표 + StaticFiles 단일 프로세스화 + 수동 재생성(`POST /api/forecast/refresh` + ↻ 버튼) + **cron 매일 자동 재생성**(`scripts/cron_refresh.sh`·`install_cron.sh`, flock·로깅, UI `generated_at` 표시) 완료. **MVP 기능 완비.** 다음: 실 리뷰 코퍼스 연계, KOSIS 키 → CPI 재평가.

상세 실행/결과는 각 docs 파일 참조. **실행은 `backend/`에서**: `python -m scripts.eval_kati`(실데이터 예측), `python -m scripts.voc_poc`(VoC), `uvicorn app.main:app`(API). 프론트는 `frontend/`에서 `nvm use && npm run dev`.
