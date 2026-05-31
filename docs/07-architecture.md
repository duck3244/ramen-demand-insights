# 07 · 시스템 아키텍처

> ramen-demand-insights 의 구조·구성요소·데이터 흐름을 정리한 문서.
> 코드 기준(2026-05-31 모노레포 구조). 관련: 진행현황 [`00`](00-project-status.md) · 풀스택 검토 [`05`](05-frontend-tech-review.md) · 모델 고도화 [`06`](06-model-enhancement-review.md).

---

## 1. 한눈에 보기

라면 산업 대상 **웹데이터 기반 수요예측 + 고객 니즈(VoC) 분석** 자동화 파이프라인. 단일 사용자(localhost) MVP로 인증·DB·멀티테넌시가 없다.

핵심 설계 원칙:

- **오프라인 산출 / 온라인 서빙 분리** — 무거운 백테스트·예측은 배치(`scripts.eval_kati`)로 미리 계산해 `data/processed/`에 떨궈두고, API는 그 산출물을 *읽어서만* 서빙한다. 요청 경로에서 재계산하지 않는다.
- **Graceful degradation** — 외부 API 키·라이브 수집이 실패해도 `data/raw/` 캐시 또는 합성 데이터로 끝까지 동작한다.
- **검증 가능한 모델링** — 단일 홀드아웃 대신 롤링 백테스트(8폴드)로 평가하고, 백테스트 승자 모델을 자동 배포한다.

---

## 2. 레이어 구조

```
┌──────────────────────────────────────────────────────────────┐
│  Presentation — frontend/ (React + Vite + Tailwind, Node 18)   │
│    App.jsx : 예측·conformal 밴드 · VoC 감성 · 백테스트 ablation │
│              · per-horizon 차트 (recharts)                      │
└───────────────────────────┬──────────────────────────────────┘
                            │  HTTP /api/*  (dev: Vite 프록시→:8000 / prod: 동일 출처)
┌───────────────────────────▼──────────────────────────────────┐
│  API — backend/app/main.py (FastAPI)                           │
│    GET  /api/health · /api/forecast · /api/backtest            │
│    GET  /api/voc/summary                                       │
│    POST /api/forecast/refresh (+ /status) — 백그라운드 재생성   │
│    StaticFiles 마운트로 frontend/dist 서빙(운영 단일 프로세스)  │
└───────────┬─────────────────────────────────┬────────────────┘
            │ 읽기(read-only)                  │ 트리거(background thread)
┌───────────▼───────────┐         ┌────────────▼────────────────┐
│  Processed artifacts   │◀────────│  Batch — backend/scripts/    │
│  data/processed/       │  쓰기   │    eval_kati (배포 파이프라인)│
│   forecast_kati.csv    │         │    eval_multi_series         │
│   backtest_kati.json   │         │    eval_panel_sarimax        │
│   forecast_*.csv       │         │    run_mvp · eval_real · voc │
└────────────────────────┘         └────────────┬────────────────┘
                                                │ 사용
┌───────────────────────────────────────────────▼──────────────┐
│  Domain — backend/src/                                         │
│    collectors/  수집 (google_trends·kati_export·fx_rate·…)     │
│    forecasting/ 예측 (forecaster·two_stage·multi_series)       │
│    voc/         감성·aspect (aspect_rule·sentiment·…)          │
│    utils/io.py  CSV 저장/로드 · config.py 경로·키              │
└───────────┬───────────────────────────────────────────────────┘
            │ 수집 / 캐시 fallback
┌───────────▼───────────────────────────────────────────────────┐
│  External & cache — data/raw/ + 외부 소스                      │
│    KATI 수출 · Google Trends · Frankfurter(FX) · Open-Meteo     │
│    (옵션: KOSIS CPI · Naver DataLab · Baidu Index · Claude)     │
└────────────────────────────────────────────────────────────────┘
```

---

## 3. 구성요소

### 3.1 Collectors (`backend/src/collectors/`)

각 수집기는 동일한 graceful 패턴을 따른다: **라이브 수집 시도 → 실패/429/키 없음이면 빈 DataFrame 반환** → 호출부(`_with_cache`)가 `data/raw/` 캐시로 fallback.

| 모듈 | 소스 | 키 필요 | 역할 |
|------|------|:---:|------|
| `kati_export.py` | KATI 무역통계 (xlsx) | ✕ | **타깃 y** = 라면 월별 수출(전체 + 국가별 패널) |
| `google_trends.py` | pytrends | ✕ | 해외 검색트렌드 exog (수출 선행 신호) |
| `fx_rate.py` | Frankfurter/ECB | ✕ | USD/KRW 환율 exog |
| `weather.py` | Open-Meteo | ✕ | 서울 월평균기온 exog |
| `events.py` | (내부 생성) | ✕ | 신상품/바이럴 더미 (미래값 확정 = deterministic) |
| `kr_price.py` | KOSIS / 수출단가 proxy | △ | 가격 exog (CPI 키 없으면 단가 proxy) |
| `naver_datalab.py`·`naver_shopping.py` | Naver | ○ | 내수 검색·쇼핑 (phase 2, 코드만 보유) |
| `baidu_index.py` | 百度指数 | ○(쿠키) | 중국 검색 (인프라 완성, 인증 대기) |

### 3.2 Forecasting (`backend/src/forecasting/`)

- **`forecaster.py`** — 모델 카탈로그 + 지표. LightGBM 재귀예측(skforecast), SARIMA/SARIMAX(statsmodels), naive 베이스라인. 지표: MAPE·RMSE·sMAPE·MASE. 모든 모델은 `_future_index`로 미래 인덱스 생성, 수렴 실패 시 단계적 폴백(SARIMAX→SARIMA→naive).
- **`two_stage.py`** — **2단계 외생변수 결합**의 핵심.
  - Stage1 `forecast_exog`: exog 자체를 향후 N기간 예측(미래값 확정 컬럼은 건너뜀).
  - Stage2 `predict_demand`: **선형 detrend → 잔차+exog 예측(diff=0) → 추세 재가산**. (`differentiation>=1`이면 skforecast가 exog를 무시하는 문제 회피.)
  - `evaluate_backtest`: 롤링 오리진 백테스트(naive/no-exog/two-stage/oracle/SARIMA/SARIMAX) — 폴드별 다지표·per-horizon·conformal용 잔차 산출.
  - `conformal_band`: 백테스트 잔차 기반 분포가정 없는 80% 예측구간.
- **`multi_series.py`** — 글로벌 다계열 모델(`ForecasterRecursiveMultiSeries`). global(공유) vs local(독립) 백테스트 비교. 국가별 수출 패널 확장 엔진.

### 3.3 VoC (`backend/src/voc/`)

- `aspects.py` — 라면 aspect 8종(맛·매운맛·면식감·국물·가격·양·조리편의·건강) 단일 정의 소스.
- `aspect_rule.py` / `aspect_claude.py` — aspect 추출 (규칙 baseline / Claude[키 시]).
- `sentiment.py` — lexicon 기반 pos/neg/neutral 분류.
- `evaluate.py` — gold 대비 검출 P/R/F1 + 감성 정확도.
- `sentiment_index.py` — VoC↔수요 브리지: 리뷰 코퍼스 → **월별 순감성지수** exog (stochastic, Stage1 예측 대상).

### 3.4 API (`backend/app/main.py`)

읽기 엔드포인트는 `data/processed/` 산출물을 그대로 직렬화한다. `/api/voc/summary`만 가벼운 규칙 baseline을 즉석 실행. `/api/forecast/refresh`는 `eval_kati.main()`을 **데몬 스레드**로 돌리고 모듈 전역 dict(`_refresh`) + lock으로 상태를 폴링 제공한다. 운영 모드에서는 `frontend/dist`를 `/`에 StaticFiles로 마운트(반드시 `/api/*` 라우트 뒤).

### 3.5 Frontend (`frontend/src/App.jsx`)

단일 파일 React SPA. `useApi(path, nonce)` 훅으로 각 패널이 `/api/*`를 fetch, `RefreshButton`이 재생성 트리거 후 폴링→완료 시 nonce를 올려 전 패널 새로고침. recharts로 ComposedChart(예측+밴드)·BarChart(VoC 감성)·ablation 표 시각화.

---

## 4. 데이터 흐름 (배포 파이프라인 `eval_kati`)

```
collect()  ─ 타깃 수출 + exog 그룹(검색·가격·환율·기온·이벤트) 수집·정렬
   │
   ├─▶ 누적 ablation 백테스트 (검색 → +가격 → +환율 → +기온 → +이벤트)
   │       각 단계 한계효과(%p) + 폴드 승률·부트스트랩 CI 유의성
   │
   ├─▶ 다지표(MAPE·RMSE·sMAPE·MASE) · per-horizon(h=1/3/6/12)
   │
   ├─▶ probe: 이벤트 단독 · VoC 감성 (검색 baseline 대비, 순서 무관 공정평가)
   │       └─▶ backtest_kati.json  (──→ /api/backtest)
   │
   └─▶ 향후 12개월 예측: 후보 3종(2단계 전체exog · SARIMA · SARIMAX검색) 중
           백테스트 MAPE 최소 모델 자동 배포 + conformal 80% 구간
           └─▶ forecast_kati.csv  (──→ /api/forecast)
```

---

## 5. 기술 스택

| 영역 | 스택 |
|------|------|
| 예측 | skforecast(LightGBM 재귀), statsmodels(SARIMA/SARIMAX), numpy/pandas |
| 수집 | requests, pytrends, openpyxl(xlsx) |
| VoC | 규칙 + lexicon, (옵션) Anthropic Claude |
| API | FastAPI, uvicorn |
| Frontend | React 18, Vite 5, Tailwind 3, recharts (Node 18 고정) |
| 운영 | cron(`install_cron.sh`, flock 중복방지), conda `py311_pt` |

---

## 6. 배포·운영

- **개발**: `uvicorn app.main:app`(:8000) + `npm run dev`(:5173, `/api`→:8000 프록시) — 2 프로세스.
- **운영**: `npm run build` → `frontend/dist` 생성 후 uvicorn 단일 프로세스가 UI+API를 **같은 출처**에서 서빙(CORS·프록시 불필요).
- **자동 재생성**: cron이 API와 무관하게 별도 프로세스로 `eval_kati`를 매일 실행(`cron_refresh.sh`, flock). 대시보드는 `/api/forecast`의 `generated_at`(파일 mtime)으로 최신성 표시.

## 7. 주요 설계 결정 (요약)

- exog는 미래값을 알아야 함 → **2단계 예측**으로 검색트렌드 결합.
- `differentiation>=1`이면 exog 무시 → **선형 detrend + 잔차예측 + 추세 재가산**.
- 단일 홀드아웃 분산 큼 → **롤링 백테스트(8폴드·refit 3개월·겹치는 오리진)**.
- ML이 항상 이기지 않음 → naive·SARIMA/SARIMAX 항상 비교, **백테스트 승자 자동 배포**.
- 예측에 불확실성 동반 → **conformal 80% 구간**(Stage1 exog 예측오차까지 포함).

> 상세 근거는 [`README.md` 핵심 설계 노트](../README.md) 및 [`docs/06`](06-model-enhancement-review.md) 참조.
</content>
</invoke>
