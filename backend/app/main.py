"""FastAPI 백엔드 — 단일 사용자 라면 수요·VoC 인사이트 MVP API.

설계(단일 사용자 MVP, docs/05-frontend-tech-review.md):
  - 인증·DB·멀티테넌시 없음(localhost 단일 사용자).
  - 무거운 재계산을 요청 경로에서 하지 않는다 — 예측은 오프라인(scripts.eval_kati)에서
    `data/processed/forecast_kati.csv`로 산출해 두고, API는 그 결과를 '읽어서' 서빙한다.
  - 백테스트 ablation도 오프라인 산출물(backtest_kati.json)을 읽어 서빙.
  - VoC 요약은 가벼운 규칙 baseline 파이프라인을 즉석 실행(가벼움).
  - CORS는 Vite 개발 서버(localhost:5173)만 허용.

실행(backend/ 에서):
    uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import datetime
import json
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# backend/ 를 import 경로에 추가(cwd와 무관하게 `from src ...` 동작)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402

app = FastAPI(title="Ramen Demand & VoC Insights API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# 예측 재생성(무거움: 백테스트 + 네트워크 수집) 상태 — 백그라운드 스레드로 실행, 폴링으로 조회.
_refresh_lock = threading.Lock()
_refresh: dict = {"state": "idle", "started_at": None, "finished_at": None, "error": None}


def _run_refresh() -> None:
    """scripts.eval_kati.main()을 실행해 forecast_kati.csv·backtest_kati.json 재생성."""
    try:
        from scripts import eval_kati  # 무거운 import는 호출 시점에만

        eval_kati.main()
        _refresh.update(state="done", finished_at=time.time(), error=None)
    except Exception as exc:  # noqa: BLE001
        _refresh.update(state="error", finished_at=time.time(), error=str(exc))


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/forecast")
def forecast() -> dict:
    """오프라인 산출된 수출 수요예측(data/processed/forecast_kati.csv)을 서빙."""
    path = config.PROCESSED_DIR / "forecast_kati.csv"
    if not path.exists():
        return {"available": False, "points": [],
                "hint": "backend에서 `python -m scripts.eval_kati` 실행 후 생성됩니다."}
    df = pd.read_csv(path, index_col=0)
    df.index = pd.to_datetime(df.index)
    fcol = "forecast" if "forecast" in df.columns else df.columns[0]
    has_band = {"lower", "upper"}.issubset(df.columns)
    points = []
    for d, row in df.iterrows():
        pt = {"period": d.strftime("%Y-%m"), "forecast_kusd": round(float(row[fcol]), 1)}
        if has_band:
            pt["lower_kusd"] = round(float(row["lower"]), 1)
            pt["upper_kusd"] = round(float(row["upper"]), 1)
        points.append(pt)
    generated_at = datetime.datetime.fromtimestamp(
        path.stat().st_mtime).isoformat(timespec="seconds")
    return {"available": True, "unit": "천 USD", "generated_at": generated_at,
            "interval": "80% conformal" if has_band else None, "points": points}


@app.get("/api/backtest")
def backtest() -> dict:
    """오프라인 산출된 롤링 백테스트 ablation 결과(backtest_kati.json)를 서빙."""
    path = config.PROCESSED_DIR / "backtest_kati.json"
    if not path.exists():
        return {"available": False,
                "hint": "backend에서 `python -m scripts.eval_kati` 실행 후 생성됩니다."}
    data = json.loads(path.read_text(encoding="utf-8"))
    data["available"] = True
    return data


@app.get("/api/voc/summary")
def voc_summary() -> dict:
    """VoC 규칙 baseline 파이프라인을 즉석 실행해 측면별 감성 요약 + 정확도 반환."""
    from src.voc import aspect_rule, evaluate, sentiment
    from src.voc.aspects import ASPECT_KEYS

    sample = config.RAW_DIR / "voc_sample_reviews.json"
    if not sample.exists():
        return {"available": False, "aspects": []}
    rows = json.loads(sample.read_text(encoding="utf-8"))["reviews"]

    pred: dict[str, dict[str, str]] = {}
    freq: Counter = Counter()
    dist: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        amap: dict[str, str] = {}
        for it in aspect_rule.extract_aspects(r["text"]):
            s = sentiment.classify(it.get("evidence") or r["text"])
            amap[it["aspect"]] = s
            freq[it["aspect"]] += 1
            dist[it["aspect"]][s] += 1
        pred[r["id"]] = amap

    gold = {r["id"]: r["labels"] for r in rows}
    metrics = evaluate.evaluate(pred, gold)
    aspects = [
        {"aspect": a, "count": freq[a],
         "pos": dist[a]["pos"], "neg": dist[a]["neg"], "neutral": dist[a]["neutral"]}
        for a in ASPECT_KEYS if freq[a]
    ]
    return {
        "available": True,
        "engine": "rule-baseline",
        "n_reviews": len(rows),
        "metrics": {k: round(v, 3) if isinstance(v, float) else v
                    for k, v in metrics.items()},
        "aspects": aspects,
    }


@app.post("/api/forecast/refresh")
def forecast_refresh() -> dict:
    """예측 재생성을 백그라운드로 시작(비블로킹). 진행 상황은 status로 폴링."""
    with _refresh_lock:
        if _refresh["state"] == "running":
            return {"state": "running", "message": "이미 재생성 중입니다."}
        _refresh.update(state="running", started_at=time.time(),
                        finished_at=None, error=None)
    threading.Thread(target=_run_refresh, daemon=True).start()
    return {"state": "running", "message": "예측 재생성을 시작했습니다."}


@app.get("/api/forecast/refresh/status")
def forecast_refresh_status() -> dict:
    """재생성 상태(idle/running/done/error) + 시각·소요시간."""
    s = dict(_refresh)
    if s["started_at"]:
        end = s["finished_at"] or time.time()
        s["elapsed_sec"] = round(end - s["started_at"], 1)
    return s


# 프론트엔드 SPA(빌드 산출물) 서빙 — /api/* 라우트 '뒤에' 마운트해야 가려지지 않는다.
# frontend/dist 가 있으면(=`npm run build` 후) 단일 프로세스로 UI+API를 같은 출처에서 제공.
# (dist 없으면 마운트 생략 → 개발 모드: Vite dev 서버 + uvicorn 2-프로세스)
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_DIST), html=True), name="frontend")
