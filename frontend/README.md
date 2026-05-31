# frontend — 라면 수요·VoC 인사이트 (단일 사용자 MVP)

React + Vite 5 + Tailwind 3, **Node 18 고정**. 기술 검토: [`../docs/05-frontend-tech-review.md`](../docs/05-frontend-tech-review.md).

## 빠른 시작

```bash
nvm use            # .nvmrc → Node 18 (engine-strict로 18 외 버전은 install 거부)
npm install
npm run dev        # http://localhost:5173  (/api 요청은 FastAPI :8000으로 프록시)
```

백엔드(FastAPI)를 먼저 띄워야 데이터가 보인다:

```bash
cd ../backend && conda activate py311_pt
python -m scripts.eval_kati          # 최초 1회: forecast_kati.csv 생성
uvicorn app.main:app --reload --port 8000
```

## 구성

- `vite.config.js` — `/api` → `http://localhost:8000` 프록시
- `src/App.jsx` — 3개 패널:
  - **수요예측** — 월별 수출 라인차트 + 80% conformal 예측구간 밴드(`/api/forecast`)
  - **VoC 측면별 감성** — 측면별 긍/중/부 스택바(`/api/voc/summary`)
  - **백테스트 ablation** — SARIMA/SARIMAX 행 · MAPE/MASE/승률 · 유의성 · per-horizon 차트 · probe(`/api/backtest`)
  - 헤더 **↻ 예측 재생성** 버튼(`POST /api/forecast/refresh` + 폴링)
- 버전 고정: `.nvmrc`, `package.json` engines `>=18 <19`, `.npmrc` engine-strict

> Node 18은 EOL(2025-04)입니다. 공개 배포 전 Node 20 LTS + Vite 7 / Tailwind 4 승격을 권장합니다(검토 §8).
