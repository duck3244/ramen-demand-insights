# 프론트엔드/풀스택 기술 검토 — 단일 사용자 MVP

> Node 18(고정) · React + Vite + Tailwind(프론트) + FastAPI(백엔드)로 단일 사용자용
> 라면 수요·VoC 인사이트 MVP를 구현하기 위한 기술 검토. 작성·검증: 2026-05-31.
> 결론 요약 + 실제 스캐폴드/엔드포인트 검증 결과를 함께 기록한다.

---

## 0. 결론 (TL;DR)

- **스택 확정**: React 18 + **Vite 5** + **Tailwind 3** + FastAPI. Node를 18로 고정하면
  최신 Vite 7/Tailwind 4는 **쓸 수 없고**(Node 20+ 요구), 5/3 라인이 정답이다(아래 §2).
- **단일 사용자**라 인증·DB·멀티테넌시 불필요 → FastAPI는 **오프라인 산출물(예측 CSV)을
  읽어 서빙** + **가벼운 VoC 요약**만 담당. 무거운 재계산은 요청 경로에서 하지 않는다.
- **검증 완료**: 모노레포 재구성(backend/ frontend/) 후 ① 백엔드 코드 무수정 동작,
  ② FastAPI 3개 엔드포인트 정상, ③ 프론트 `npm install`+`npm run build` Node 18에서 성공.
- **주의**: Node 18은 **2025-04 EOL**. 사용자의 '고정' 요구를 따르되 보안 리스크로 명시(§8).

---

## 1. 목표·범위

단일 사용자(분석가 본인)가 로컬에서 **수요예측 결과**와 **VoC(측면별 감성) 요약**을
한 화면에서 보는 경량 대시보드. 기존 백엔드(`backend/src`의 수요예측 2단계 파이프라인 +
VoC 파이프라인)를 **REST로 노출**하고 React UI로 시각화한다. 운영 배포·다중 사용자·실시간
수집은 범위 밖(phase 2+).

---

## 2. 스택 결정 — Node 18 고정이 만드는 제약 (핵심)

Node 버전을 18로 **고정**하면 빌드 도구 메이저 버전이 자동으로 묶인다. 검토·검증 결과:

| 도구 | 선택 | 이유 / Node 18 제약 |
|------|------|----------------------|
| **Vite** | **5.4.x** | Vite 5는 Node 18 지원. **Vite 7은 Node 20.19+ 필수 → 사용 불가**. Vite 6도 가능하나 5.4가 가장 안정. |
| **Tailwind** | **3.4.x** | Tailwind v4(신규 엔진)는 Node 20+ 툴체인 지향 → Node 18 환경에선 **v3.4 고정**. |
| **React** | **18.3.x** | 19도 Node 18 빌드 가능하나, 생태계 안정성 위해 18 고정(추후 19 업그레이드 용이). |
| **recharts** | **2.15.x** | 차트(예측 라인 + 감성 스택바). React18/Node18 검증. v3 권고 경고 있으나 2.x 안정 — Node 20 승격 시 v3 동반. ~525kB(gzip 150kB) 별도 vendor 청크 분리. |
| **@vitejs/plugin-react** | 4.x | Vite 5 대응. |
| **FastAPI / uvicorn** | fastapi≥0.110 / uvicorn[standard]≥0.29 | Python 3.11(`py311_pt`)에서 동작. Node 버전과 무관. |

**고정 강제 장치(이미 적용)**:
- `frontend/.nvmrc` = `18` (`nvm use`로 자동 전환)
- `frontend/package.json` → `"engines": { "node": ">=18 <19" }`
- `frontend/.npmrc` → `engine-strict=true` (engines 벗어나면 `npm install` 실패)

**검증**: 현재 머신 Node `v18.20.8`(nvm) / npm `10.8.2`에서 `npm install`(129 pkgs, 10s) →
`npm run build` **성공**(Vite 5.4.21, Tailwind 3.4.19, React 18.3.1; CSS 컴파일·dist 생성, 0.5s).

---

## 3. 아키텍처

```
[브라우저]  ──5173──>  [Vite dev server]
                          │  /api/* 프록시
                          ▼
                      [FastAPI :8000]  ── 읽기 ──>  data/processed/forecast_kati.csv
                          │                         (오프라인: scripts.eval_kati가 생성)
                          └── 즉석 실행(가벼움) ──>  VoC 규칙 baseline 요약
```

- **개발**: Vite dev 서버가 `/api`를 FastAPI(:8000)로 프록시 → CORS 없이 단일 출처로 개발
  (프록시는 `vite.config.js`에 설정). 운영용으로는 FastAPI가 CORS로 5173만 허용(설정됨).
- **운영(단일 사용자) — 구현됨**: `npm run build` 후 FastAPI가 `frontend/dist/`를
  `StaticFiles(html=True)`로 `/`에 마운트(`/api/*` 라우트 뒤). `uvicorn app.main:app` **단일
  프로세스**가 `:8000`에서 UI+API를 같은 출처로 서빙 → CORS·프록시 불필요. dist 없으면
  마운트 생략(개발 모드: Vite dev + uvicorn 2-프로세스).
- **무거운 재계산은 요청 경로 밖**: skforecast/LightGBM 예측은 오프라인(`eval_kati`)에서
  CSV로 떨어뜨리고 API는 읽기만 → 응답 빠르고 단일 사용자에 적합.

---

## 4. API 계약 (구현·검증됨)

| 메서드·경로 | 응답(요약) |
|-------------|------------|
| `GET /api/health` | `{ "status": "ok" }` |
| `GET /api/forecast` | `{ available, unit, points: [{period:"YYYY-MM", forecast_kusd}] }` — 캐시된 12개월 수출 예측 |
| `GET /api/backtest` | `{ available, horizon, n_folds, n_months, naive_mape, noexog_mape, steps:[{label,mape,marginal}], probes:[{label,mape,delta_vs_search,note}], total_net, oracle_mape }` — 롤링 ablation |
| `GET /api/voc/summary` | `{ available, engine, n_reviews, metrics:{aspect_f1, sentiment_accuracy,...}, aspects:[{aspect,count,pos,neg,neutral}] }` |
| `POST /api/forecast/refresh` | 예측 재생성을 백그라운드 시작(비블로킹) → `{ state:"running", message }` |
| `GET /api/forecast/refresh/status` | `{ state: idle\|running\|done\|error, started_at, finished_at, elapsed_sec, error }` |

검증(TestClient): forecast 12 points, voc metrics(aspect F1 0.96 / 감성 0.72) + 8개 aspect 반환.
확장 후보: `/api/backtest`(ablation 지표), `/api/forecast/refresh`(재생성 트리거), `/api/voc/reviews`.

---

## 5. 프로젝트 구조 (재구성 후)

```
ramen-demand-insights/
├── backend/                     # ← 기존 Python 코드 전부 이동
│   ├── app/main.py              #   [신규] FastAPI (health·forecast·voc)
│   ├── src/{config,collectors,forecasting,voc,utils}/
│   ├── scripts/                 #   eval_kati·voc_poc·run_mvp·eval_real
│   ├── data/{raw,processed}/
│   └── requirements.txt         #   + fastapi·uvicorn
├── frontend/                    # ← [신규] Node 18 고정 React+Vite+Tailwind
│   ├── .nvmrc(18) .npmrc(engine-strict) package.json(engines)
│   ├── vite.config.js           #   /api → :8000 프록시
│   ├── tailwind.config.js  postcss.config.js  index.html
│   └── src/{main.jsx, App.jsx, index.css}
├── docs/                        # 조사·검토 문서(이 파일 포함)
└── README.md
```

경로 영향: `config.ROOT_DIR = parent.parent`(파일 기준 상대경로)라 `src`·`scripts`·`data`를
함께 옮기면 **코드 수정 없이** 동작(`ROOT_DIR=backend/`). 단, 실행 cwd가 `backend/`로 바뀐다.

---

## 6. 개발 워크플로

```bash
# 터미널 A — 백엔드(API)
cd backend
conda activate py311_pt
pip install -r requirements.txt          # fastapi·uvicorn 포함
python -m scripts.eval_kati              # (최초 1회) forecast_kati.csv 생성
uvicorn app.main:app --reload --port 8000

# 터미널 B — 프론트엔드
cd frontend
nvm use                                  # .nvmrc → Node 18
npm install
npm run dev                              # http://localhost:5173 (/api는 :8000으로 프록시)
```

---

## 7. 단일 사용자 단순화(의도적 비범위)

- **인증/세션 없음** — localhost 단일 사용자. 공개 배포 시 최소한 reverse-proxy basic-auth 추가.
- **DB 없음** — 상태는 `data/processed`의 CSV/JSON 파일이 곧 저장소.
- **멀티테넌시·동시성 없음** — 단일 프로세스 uvicorn으로 충분.
- **실시간 수집 없음** — 수집·예측은 오프라인 스크립트, UI는 결과 조회 전용.

---

## 8. 리스크·한계

- **Node 18 EOL(2025-04-30)** — 보안 패치 종료된 런타임에 고정. 사용자 요구를 따르되,
  로컬 단일 사용자·비공개라 노출면이 작다는 전제. 공개 배포 전 Node 20 LTS 승격 권장
  (그때 Vite 7 / Tailwind 4로 동반 업그레이드).
- **버전 고정의 양면성** — 재현성↑이지만 보안/기능 업데이트는 수동. `engine-strict`로 드리프트 차단.
- **예측 신선도** — API는 캐시 CSV를 읽음. 수동 갱신은 `POST /api/forecast/refresh`(백그라운드
  스레드)+폴링+UI 자동 새로고침. **주기 갱신은 cron(매일 04:00)** 으로 자동화(API 서버 생존과
  무관하게 별도 프로세스로 실행). UI는 `generated_at`로 마지막 생성 시각 표시.
  ⚠️ cron 데몬이 떠 있어야 발화하며, conda 경로(`$HOME/miniconda3`)는 환경에 맞게 조정 필요.
- **재생성 비용** — refresh는 백테스트+네트워크 수집이라 수~수십 초. 동시 실행은 막음(running 가드).
  최초 호출 시 skforecast/LightGBM을 lazy import(메모리↑) — 단일 사용자 MVP엔 허용.
- **VoC 수치 잠정** — 규칙 baseline + 소규모 gold(16건). Claude 추출·실 리뷰 코퍼스 전까지 참고용.
- **무거운 의존성** — 일반 조회 엔드포인트(import 경로)엔 skforecast/LightGBM 미포함; refresh 스레드에서만 로드.

---

## 9. 단계별 구현 계획

1. **[완료·검증]** 모노레포 재구성(backend/frontend) + FastAPI 골격 3엔드포인트 +
   Node 18 고정 React/Vite/Tailwind 스캐폴드 + 최소 대시보드. (install/build/endpoint 검증)
2. **[완료]** recharts 예측 **라인차트** + 감성 **스택 바차트** + `/api/backtest` **ablation 표**
   (누적 한계효과 + probe) 노출. `eval_kati`가 `backtest_kati.json` 산출 → API가 서빙(빌드·엔드포인트 검증).
3. **[완료]** 단일 프로세스화 — `npm run build` → FastAPI `StaticFiles`로 `dist` 서빙.
   `uvicorn app.main:app` 하나가 `:8000`에서 UI+API 제공(검증: `/`=SPA, `/assets/*`·`/api/*` 200).
4. **[완료]** 데이터 신선도 — (a) 수동: `POST /api/forecast/refresh`(백그라운드 스레드)+`/status`
   폴링+헤더 ↻ 버튼 자동 새로고침. (b) 자동: **cron 매일 04:00**(`scripts/cron_refresh.sh` +
   `install_cron.sh`, flock 중복방지·로그 `data/processed/refresh.log`). UI는 `/api/forecast`의
   `generated_at`(파일 mtime)로 최종 생성 시각 표시 → 누가 갱신했든 신선도 확인 가능.
5. **VoC 고도화 연계** — `ANTHROPIC_API_KEY` 시 Claude 추출, 실 리뷰 코퍼스 투입(docs/00 §4).

---

## 10. 검증 로그 (2026-05-31)

- 재구성 후 `backend/`에서 `config.ROOT_DIR=backend/`, `data` 인식, `scripts.voc_poc` 정상.
- FastAPI(TestClient): `/api/health`·`/api/forecast`(12 points)·`/api/voc/summary`(metrics+8 aspects) OK.
- 프론트(Node v18.20.8): `npm install` 129 pkgs → `npm run build` 성공(Vite 5.4.21 / Tailwind 3.4.19 / React 18.3.1).
