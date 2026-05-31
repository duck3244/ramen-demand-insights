# ramen-demand-insights

라면 산업을 대상으로 **웹데이터 기반 상품 수요예측 + 고객 니즈(VoC) 분석**을 자동화하는 프로젝트.

> 마케팅 의사결정(신상품 기획, 수요 대응, 니즈 파악)을 위해 검색트렌드·리뷰·공공데이터를 수집하고 자동 분석하는 파이프라인. 조사 근거는 [`docs/01-research-report.md`](docs/01-research-report.md) 참고.

---

## 대시보드

![라면 수요·VoC 인사이트 대시보드](demo.png)

> **수요예측**(월별 수출 + 80% conformal 예측구간) · **VoC 측면별 감성** · **백테스트 ablation**(SARIMA/SARIMAX · MAPE/MASE · 폴드 유의성 · per-horizon). React + Vite + Tailwind 프론트 ↔ FastAPI 백엔드. 실행: `npm run dev`(프론트) + `uvicorn app.main:app`(API).

---

## 현재 범위

**수요예측 (구현 완료)**
- **다변량 2단계 외생변수**(검색·가격·환율·기온·이벤트)를 Stage1에서 예측 → Stage2 수요예측에 결합. 검색이 지배적·통계적으로 유의한 신호(+3.63%p, 부트스트랩 90% CI가 0 제외).
- **모델 비교**: naive · **SARIMA** · **SARIMAX** · no-exog/2단계 LightGBM. **SARIMAX(통계+검색)가 9.29% MAPE로 최우수** → `eval_kati`가 **백테스트 승자를 자동 배포**.
- **견고한 평가**: 8폴드·refit 3개월 롤링 백테스트 · 다지표(MAPE·RMSE·sMAPE·MASE) · 폴드 승률·부트스트랩 CI 유의성 · per-horizon 오차 분해 · **80% conformal 예측구간**.
- **국가별 확장**: KATI 국가별 수출 패널 + 글로벌 다계열 모델(`ForecasterRecursiveMultiSeries`) — 실 10개국에서 글로벌이 local 대비 **+1.71%p**.

**VoC (PoC 완료)**: aspect 추출(규칙 baseline / Claude[키 시]) + 감성 분류 + 한국어 라면 도메인 정확도 측정.

**산출**: FastAPI REST API + React 대시보드(예측·conformal 밴드 · VoC 감성 · 백테스트 ablation · per-horizon 차트) + **cron 매일 자동 재생성**.

🔜 **남은 건 대부분 데이터·인증 과제**: 네이버 데이터랩 키(내수 검색), KOSIS CPI 키(국내 가격), 실 VoC 리뷰 코퍼스, 바이두 쿠키(중국 검색), Airflow DAG.

> 📌 네이버 데이터랩 API는 별도 키·일일 쿼터·상대값 제약으로 MVP에서 제외(코드는 `src/collectors/naver_datalab.py`에 보유, phase 2 활성화).

---

## 프로젝트 구조

> 📁 **모노레포 구조(2026-05-31 재구성)**: Python 코드는 `backend/`, 웹 UI는 `frontend/`. 풀스택 기술 검토는 [`docs/05-frontend-tech-review.md`](docs/05-frontend-tech-review.md).

```
ramen-demand-insights/
├── docs/                          # 조사·검토 보고서 (01~06; 06=모델 고도화 기술검토)
├── backend/                       # Python — 수집·예측·VoC·API
│   ├── app/main.py                #   FastAPI (health·forecast[+conformal]·backtest·voc·refresh + dist 서빙)
│   ├── src/
│   │   ├── config.py              #   경로·API 키 설정
│   │   ├── collectors/            #   google_trends·kati_export(전체+국가별 패널)·baidu_index(중국)·kr_price·fx_rate·weather·events·naver_*
│   │   ├── forecasting/           #   forecaster(LightGBM·SARIMA·SARIMAX) · two_stage(2단계 exog·백테스트·conformal) · multi_series(글로벌 다계열)
│   │   ├── voc/                   #   aspects·aspect_claude·aspect_rule·sentiment·evaluate·sentiment_index
│   │   └── utils/io.py
│   ├── scripts/                   #   run_mvp · eval_kati(다변량+SARIMAX+배포) · eval_real · eval_multi_series · eval_panel_sarimax · voc_poc
│   ├── data/{raw,processed}/      #   수집·결과 데이터(git 제외)
│   └── requirements.txt           #   + fastapi·uvicorn
├── frontend/                      # [신규] React+Vite5+Tailwind3, Node 18 고정
│   ├── .nvmrc(18) .npmrc(engine-strict) package.json(engines>=18<19)
│   ├── vite.config.js             #   /api → :8000 프록시
│   └── src/{main.jsx, App.jsx, index.css}
└── README.md
```

---

## 설치 & 실행

```bash
# === 백엔드 (backend/ 를 cwd로) ===
cd backend
conda activate py311_pt
pip install -r requirements.txt

python -m scripts.run_mvp          # MVP 파이프라인 (합성 데모, 키 불필요)
python -m scripts.eval_kati        # 실 라면 수출 다변량 + SARIMA/SARIMAX + 백테스트 승자 배포 (forecast_kati.csv 생성)
python -m scripts.eval_multi_series # 글로벌 다계열(global vs local) 모델 엔진 평가
python -m scripts.eval_panel_sarimax # 국가별 수출 × 국가별 검색 exog SARIMAX
python -m scripts.voc_poc          # VoC aspect·감성 PoC
uvicorn app.main:app --port 8000   # REST API (수요예측·VoC 서빙)

# === 프론트엔드 (frontend/ 를 cwd로, Node 18 고정) ===
cd ../frontend
nvm use && npm install
npm run dev                        # [개발] http://localhost:5173 (/api는 :8000으로 프록시)

# === 단일 프로세스(운영) — 빌드 후 FastAPI가 UI+API를 같은 출처로 서빙 ===
npm run build                      # frontend/dist 생성
cd ../backend && uvicorn app.main:app --port 8000
#   → http://localhost:8000 한 곳에서 대시보드 + API (CORS·프록시 불필요)

# === 매일 자동 재생성 (cron 스케줄러) ===
bash scripts/install_cron.sh             # 매일 04:00 (idempotent)
bash scripts/install_cron.sh "30 3 * * *"  # 스케줄 커스텀
#   로그: backend/data/processed/refresh.log
#   제거: crontab -l | grep -v ramen-forecast-daily | crontab -
```

> cron은 API 서버와 무관하게 별도 프로세스로 `eval_kati`를 돌려 예측·백테스트를 갱신한다(flock 중복방지). 대시보드는 `/api/forecast`의 `generated_at`으로 마지막 생성 시각을 표시한다. cron 데몬이 떠 있어야 하며, 래퍼의 conda 경로(`$HOME/miniconda3`)는 환경에 맞게 조정한다.

**키/실데이터 없이도** 데모 시계열을 합성해 끝까지 동작한다. 실제 사용 시:
- `data/raw/ramen_sales.csv` (index=날짜, 1열=수요)를 넣으면 자동 사용
- 구글 트렌드는 pytrends로 자동 수집(429 발생 시 캐시 fallback/자동 건너뜀)
- KATI 수출(전체·국가별)·환율·기온은 무료·키 불필요로 자동 수집(라이브 실패 시 `data/raw` 캐시 사용)
- 네이버 데이터랩·KOSIS CPI·바이두(중국) 등은 `cp .env.example .env` 후 키/쿠키 입력 시 활성화

### 실행 예시 출력
```
[eval] 6개월 horizon · 롤링 백테스트... (폴드 4개 평균 MAPE)
       naive             : 15.13%
       no-exog (자기회귀) : 7.19%
       two-stage (exog)  : 6.90%   ← 구글 트렌드 2단계 결합
       oracle (상한,참고) : 6.90%
       → 2단계 외생변수 순효과: +0.29%p (소폭 개선)
[forecast] 향후 6개월 2단계 예측 → data/processed/forecast.csv
```
> 데모 수치는 합성 수요 기준. 실데이터(`ramen_sales.csv`) 연결 시 동일 코드로 재평가된다.

**실 라면 데이터 검증** (`python -m scripts.eval_kati`, KATI 라면 월별 수출 + 다변량 외생변수 누적 ablation · **8폴드·refit 3개월**):
```
       naive             : 18.48%
       SARIMA (통계)      : 10.09%   (MASE 1.24, exog 없음)
       SARIMAX (통계+검색): 9.29%    ← ⭐ 최우수 → 배포 모델 (MASE 1.11)
       no-exog (자기회귀) : 15.04%   (MASE 1.87)
       + 검색             : 11.40%   ← 해외 검색트렌드 (+3.63%p, 승률 8/8, 지배적)
       + 가격~+이벤트     : 10.91~11.05%  (가격/환율/기온 미미, 이벤트 −)
       oracle (상한,참고) : 11.22%
       → exog 총 순효과: +3.99%p (검색이 지배적·유의: 90% CI [+2.57,+4.82]%p)
       → 배포: 백테스트 승자 'SARIMAX(9.29%)' 점예측 + 80% conformal 구간 (forecast/lower/upper)
```
> 실 라면 수출(2014~2024, 132개월). exog 다변량 2단계 → **검색 +3.63%p(8/8·CI 0 제외), 총 순효과 +3.99%p**. ⚠️ **SARIMA(10.09)가 2단계 LightGBM(11.05)를 이기고, SARIMAX(검색)가 9.29%로 최우수** → `eval_kati`가 백테스트 승자를 배포(상세: `docs/04`·`docs/00`, 방법론: `docs/06`). Walmart 범용 검증(`eval_real`)은 `+3.30%p`(`docs/03`).

> 세 데이터셋 비교 — exog(검색) 순효과: 합성 검색 **+0.29%p** ≪ 라면 수출+해외검색 **+3.63%p** · Walmart+실외생변수 **+3.30%p**. **외생변수는 자기회귀로 설명 안 되는 실질·선행 정보를 담을수록 기여가 크다.**

---

## 핵심 설계 노트 (조사 + 구현 검증)

- **외생변수는 미래값을 알아야** skforecast 입력 가능 → 검색트렌드는 **2단계 예측**(Stage1: 검색 예측 → Stage2: 수요 예측)으로 결합. `src/forecasting/two_stage.py`.
- **⚠️ `differentiation>=1` 이면 skforecast가 exog를 무시**(feature importance 0, 구현 중 진단으로 확인). 그래서 exog 경로는 **차분 대신 '선형 detrend + 잔차예측 + 추세 재가산'** 으로 추세 외삽과 exog 활용을 동시에 달성(`two_stage.predict_demand`).
- **단일 홀드아웃은 분산이 큼** → **롤링 백테스트(8폴드·refit 3개월, 겹치는 오리진)** + **다지표(MASE 등)·폴드 승률·부트스트랩 CI 유의성·per-horizon 분해**로 평가. 외생변수 순효과는 `no-exog`와 동일 파이프라인 대비로 분리.
- **매끄러운 월별 검색신호는 자기회귀 lag가 대부분 흡수** → exog 한계기여는 작다(데모 +0.29%p). 외생변수는 **변동성 큰 선행신호(바이럴·신상품)** 일수록 가치가 커진다 → 검색을 `SEARCH_LEAD_MONTHS` 만큼 **lead 정렬**해 사용.
- **ML이 항상 단순기법을 이기지 않음** → naive·**SARIMA/SARIMAX 통계 모델**과 항상 비교. (실측: SARIMA 10.09% < 2단계 LightGBM exog 11.05% → base 모델 약점 노출 → **SARIMAX(통계+검색)가 9.29%로 최우수 → 배포**. `forecaster.sarima_forecast`·`sarimax_forecast`.)
- **예측에 불확실성 동반** → 점예측에 **백테스트 잔차 기반 conformal 80% 구간**(`two_stage.conformal_band`, Stage1 exog 예측오차까지 포함) 첨부.
- **글로벌 다계열 모델은 계열 유사도에 민감** → KATI 국가별 수출 패널(유사 동학)에선 글로벌 공유가 +1.71%p, 이질·장기 계열(검색 키워드)에선 −. 국가별 검색 exog는 구글 우세 시장(日·泰)만 선택 적용이 정답. `multi_series.py`·`eval_panel_sarimax`.
- **크롤링은 공식 API 우선** → 형사 무죄와 별개로 부정경쟁방지법 민사 리스크 존재(`docs/01` 2-1).

---

## 다음 단계 (로드맵)

**모델 고도화(P3) — ✅ 구현 완료**: SARIMA/SARIMAX(배포 승자) · conformal 예측구간 · 다지표(MASE 등) · 폴드 유의성 · per-horizon · 국가별 패널 + 글로벌 다계열 모델. 상세·기술검토: [`docs/06`](docs/06-model-enhancement-review.md).

**남은 과제 — 대부분 데이터·인증 확보**:
1. 식약처 '식품 등 생산실적' + 내부 판매데이터를 기준 수요로 연결(`data/raw/ramen_sales.csv`)
2. **실 VoC 리뷰 코퍼스**(`data/raw/voc_reviews.csv`) → 감성지표 실측 + `ANTHROPIC_API_KEY`로 Claude aspect 추출
3. **KOSIS 키** → 국내 라면 CPI 가격 외생변수 재평가
4. **바이두 쿠키/CSV**(`data/raw/baidu_CN.csv`) → 중국 검색 패널 SARIMAX 평가(인프라 완성, 인증만 대기)
5. **네이버 데이터랩**(내수 검색·쇼핑 트렌드) 활성화 + **Airflow DAG** 주기 자동화
