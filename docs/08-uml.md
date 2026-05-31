# 08 · UML 다이어그램

> ramen-demand-insights 의 구조·동작을 UML(Mermaid)로 표현한 문서.
> 코드 기준(2026-05-31). 텍스트 아키텍처 설명은 [`07-architecture.md`](07-architecture.md) 참조.
> GitHub·대부분의 마크다운 뷰어에서 Mermaid 블록이 자동 렌더링된다.

---

## 1. 컴포넌트 다이어그램

레이어 간 의존 관계. API는 산출물을 *읽기만* 하고, 배치(scripts)만 산출물을 *쓴다*.

```mermaid
flowchart TB
    subgraph FE["Presentation · frontend/"]
        APP["App.jsx<br/>(React + recharts)"]
    end

    subgraph API["API · backend/app/main.py (FastAPI)"]
        H["/api/health/"]
        FC["/api/forecast/"]
        BT["/api/backtest/"]
        VOC["/api/voc/summary/"]
        RF["/api/forecast/refresh (+status)/"]
        ST["StaticFiles → frontend/dist"]
    end

    subgraph PROC["Artifacts · data/processed/"]
        FCSV["forecast_kati.csv"]
        BJSON["backtest_kati.json"]
    end

    subgraph BATCH["Batch · backend/scripts/"]
        EK["eval_kati (배포 파이프라인)"]
        EM["eval_multi_series"]
        EP["eval_panel_sarimax"]
        RM["run_mvp · eval_real · voc_poc"]
    end

    subgraph DOM["Domain · backend/src/"]
        COL["collectors/"]
        FORE["forecasting/"]
        VMOD["voc/"]
        UTIL["utils · config"]
    end

    subgraph EXT["External & cache · data/raw/"]
        KATI["KATI 수출"]
        GT["Google Trends"]
        FX["Frankfurter FX"]
        OM["Open-Meteo"]
        OPT["(옵션) KOSIS·Naver·Baidu·Claude"]
    end

    APP -->|HTTP /api/*| API
    ST -.serves.-> APP
    FC --> FCSV
    BT --> BJSON
    VOC --> VMOD
    RF -->|background thread| EK
    EK -->|writes| FCSV & BJSON
    EK & EM & EP & RM --> FORE & COL & VMOD
    FORE & VMOD --> UTIL
    COL --> EXT
    COL -.cache fallback.-> KATI
```

---

## 2. 클래스/모듈 다이어그램 (forecasting 핵심)

함수형 모듈이므로 모듈을 «module» 스테레오타입으로, 주요 함수를 멤버로 표현.

```mermaid
classDiagram
    class forecaster {
        <<module>>
        +build_forecaster(lags, differentiation) ForecasterRecursive
        +fit_and_predict(y, steps, exog, exog_future, diff) Series
        +sarima_forecast(y, steps, seasonal) Series
        +sarimax_forecast(y, steps, exog, exog_future) Series
        +naive_forecast(y, steps, seasonal_period) Series
        +mape() rmse() smape() mase()
        +all_metrics(actual, pred, y_train) dict
        -_future_index(index, steps) Index
    }

    class two_stage {
        <<module>>
        +to_monthly_exog(trend_df) DataFrame
        +align(y, exog) tuple
        +forecast_exog(exog, steps, known_future) DataFrame  «Stage1»
        +predict_demand(y, steps, exog_train, exog_future) Series  «Stage2»
        +two_stage_forecast(y, exog, steps) tuple
        +evaluate_backtest(y, exog, horizon, n_folds) dict
        +conformal_band(resid_2d, point, coverage) tuple
        -_origins() _step_ape() _step_rel_resid()
    }

    class multi_series {
        <<module>>
        +forecast_global(panel, steps) DataFrame
        +backtest_global_vs_local(panel, horizon) dict
        -_series_dict() _to_wide() _regressor()
    }

    class sentiment_index {
        <<module>>
        +monthly_sentiment(reviews) DataFrame
        +load_corpus() build_demo_corpus()
    }

    two_stage ..> forecaster : fit_and_predict / sarima(x) / metrics
    multi_series ..> forecaster : fit_and_predict / mape
    two_stage ..> sentiment_index : VoC exog (검색 baseline probe)
```

---

## 3. 시퀀스 — 배치 예측 파이프라인 (`eval_kati`)

cron 또는 `/api/forecast/refresh`가 트리거. 백테스트 승자를 자동 배포한다.

```mermaid
sequenceDiagram
    autonumber
    participant Cron as cron / refresh
    participant EK as eval_kati.main()
    participant COL as collectors
    participant TS as two_stage
    participant F as forecaster
    participant FS as data/processed

    Cron->>EK: 실행
    EK->>COL: collect() 수출 y + exog(검색·가격·환율·기온·이벤트)
    COL-->>EK: y, groups (라이브 실패 시 캐시 fallback)

    loop 누적 ablation (검색→+가격→…→+이벤트)
        EK->>TS: evaluate_backtest(y, exog[:cols])
        TS->>F: Stage1 forecast_exog → Stage2 predict_demand
        TS->>F: + SARIMA / SARIMAX 비교
        F-->>TS: 폴드별 예측
        TS-->>EK: 다지표 · 한계효과 · per-horizon · 잔차
    end

    EK->>FS: backtest_kati.json 저장

    Note over EK,F: 향후 12개월 — 후보 3종 점예측
    EK->>TS: two_stage_forecast (전체 exog)
    EK->>F: sarima_forecast · sarimax_forecast
    EK->>EK: 백테스트 MAPE 최소 모델 선정(승자)
    EK->>TS: conformal_band(승자 잔차, 점예측)
    TS-->>EK: lower / upper (80%)
    EK->>FS: forecast_kati.csv 저장 (+ deployed_model 기록)
```

---

## 4. 시퀀스 — 대시보드 로딩 & 재생성

```mermaid
sequenceDiagram
    autonumber
    participant U as 사용자
    participant FE as App.jsx
    participant API as FastAPI
    participant FS as data/processed
    participant TH as background thread

    U->>FE: 대시보드 접속
    par 패널 병렬 로드
        FE->>API: GET /api/forecast
        API->>FS: read forecast_kati.csv
        API-->>FE: points + conformal 밴드 + generated_at
    and
        FE->>API: GET /api/backtest
        API->>FS: read backtest_kati.json
        API-->>FE: ablation · 지표 · per-horizon
    and
        FE->>API: GET /api/voc/summary
        API->>API: 규칙 baseline 즉석 실행
        API-->>FE: 측면별 감성 + 정확도
    end
    FE-->>U: recharts 차트 렌더

    U->>FE: ↻ 예측 재생성 클릭
    FE->>API: POST /api/forecast/refresh
    API->>TH: Thread(eval_kati.main) 시작 (state=running)
    API-->>FE: {state: running}
    loop 2초 폴링
        FE->>API: GET /api/forecast/refresh/status
        API-->>FE: state (running/done/error)
    end
    Note over FE: done → nonce++ → 전 패널 재요청
```

---

## 5. 시퀀스 — Collector graceful degradation

모든 수집기에 공통인 라이브→캐시 폴백 패턴.

```mermaid
sequenceDiagram
    autonumber
    participant EK as eval_kati
    participant WC as _with_cache(name, df)
    participant COL as collector.fetch_*
    participant EXT as 외부 API
    participant RAW as data/raw/*.csv

    EK->>COL: fetch (라이브 시도)
    COL->>EXT: HTTP 요청
    alt 성공
        EXT-->>COL: 데이터
        COL-->>EK: DataFrame (비어있지 않음)
        EK->>WC: save_df → 캐시 갱신
    else 실패 / 429 / 키 없음
        EXT-->>COL: 오류
        COL-->>EK: 빈 DataFrame
        EK->>WC: 캐시 로드
        WC->>RAW: read csv
        RAW-->>EK: 캐시 데이터 (graceful)
    end
```

---

## 6. 상태 다이어그램 — 예측 재생성 (`_refresh` state machine)

`backend/app/main.py`의 모듈 전역 `_refresh` dict + lock으로 관리.

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> running : POST /refresh (lock 획득)
    running --> running : 중복 POST (이미 실행 중, 무시)
    running --> done : eval_kati 성공
    running --> error : 예외 발생
    done --> running : 재트리거
    error --> running : 재시도
    done --> [*]
```

---

## 7. 2단계 예측 데이터 흐름 (활동 다이어그램)

```mermaid
flowchart LR
    Y["수요 y<br/>(KATI 수출)"] --> DT["선형 detrend"]
    DT --> R["잔차 resid"]
    EX["exog<br/>(검색·가격·…)"] --> S1["Stage1<br/>forecast_exog"]
    KF["known_future<br/>(이벤트 더미)"] -.미래값 확정.-> S1
    S1 --> EXF["예측된 exog"]
    R --> S2["Stage2<br/>fit_and_predict diff=0"]
    EXF --> S2
    S2 --> RP["잔차 예측"]
    DT --> TR["추세 외삽"]
    RP --> ADD(("+"))
    TR --> ADD
    ADD --> FC["수요 예측"]
    FC --> CB["conformal_band<br/>(백테스트 잔차)"]
    CB --> OUT["forecast / lower / upper"]
```

---

> 다이어그램은 코드 구조를 단순화해 표현한 것이다. 정확한 시그니처·동작은 해당 소스(`backend/src/forecasting/`, `backend/app/main.py`, `backend/scripts/eval_kati.py`)를 기준으로 한다.
</content>
