"""라면 실데이터 재평가 — KATI 월별 수출 + 다변량 2단계 exog(검색·가격·환율·기온).

데이터(모두 실데이터):
  - 타깃 y : KATI 라면 월별 수출금액(천 USD), 2014-01 ~ 2024-12 (132개월)
             출처: 한국농수산식품유통공사 KATI(무역통계). src/collectors/kati_export.py
  - exog   : (1) 검색  — 해외 구글 트렌드 'korean ramen / buldak / samyang'(수출 선행 후보)
             (2) 가격  — KOSIS 라면 CPI(키 발급 시) 또는 KATI 수출 단가(USD/ton) proxy
             (3) 환율  — USD/KRW 월평균(Frankfurter/ECB). src/collectors/fx_rate.py
             (4) 기온  — 서울 월평균기온(Open-Meteo). src/collectors/weather.py

핵심: skforecast exog는 미래값을 알아야 하므로, 각 외생변수를 Stage1에서 먼저 예측하고
      Stage2에서 수요(수출)예측에 결합한다(src/forecasting/two_stage.py, 다컬럼 exog 지원).
      검색→+가격→+환율→+기온 순서로 '누적' 백테스트해 각 신호의 한계효과를 분리한다.

실행:
    python -m scripts.eval_kati
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from skforecast.exceptions import IgnoredArgumentWarning

    warnings.simplefilter("ignore", IgnoredArgumentWarning)
except Exception:  # noqa: BLE001
    pass

from src import config  # noqa: E402
from src.collectors import (  # noqa: E402
    events,
    fx_rate,
    google_trends,
    kati_export,
    kr_price,
    weather,
)
from src.forecasting import forecaster as F  # noqa: E402
from src.forecasting import two_stage  # noqa: E402
from src.utils.io import save_df  # noqa: E402
from src.voc import sentiment_index  # noqa: E402

FROM_YEAR, TO_YEAR = 2014, 2024
SEARCH_TERMS = ["korean ramen", "buldak", "samyang"]
SEARCH_LEAD_MONTHS = 1     # 해외 검색이 수출을 ~1개월 선행한다고 가정
HORIZON = 12               # 12개월 예측
N_FOLDS = 8                # 폴드 증설(겹치는 오리진) — skill 추정 분산↓
STEP = 3                   # refit 간격(개월). horizon보다 작아 오리진이 겹침
LAGS = 12
COVERAGE = 0.8             # conformal 예측구간 명목 커버리지(80%)


def _fold_stats(noexog_folds: list[float], model_folds: list[float]) -> dict:
    """검색/exog 모델 vs no-exog 의 폴드별 개선(%p) 분포·유의성.

    승률(폴드 중 개선 비율) + 부트스트랩 90% CI 로 '한계효과가 noise인지'를 정량화한다.
    (overlap 오리진이라 폴드는 완전 독립은 아님 — 보수적으로 해석.)
    """
    base = np.asarray(noexog_folds, float)
    mod = np.asarray(model_folds, float)
    deltas = base - mod                      # +면 개선(MAPE 감소)
    if len(deltas) == 0:
        return {}
    rng = np.random.default_rng(0)           # 결정론적
    boot = rng.choice(deltas, size=(2000, len(deltas)), replace=True).mean(axis=1)
    return {
        "mean": round(float(deltas.mean()), 2),
        "std": round(float(deltas.std()), 2),
        "winrate": f"{int((deltas > 0).sum())}/{len(deltas)}",
        "ci90": [round(float(np.percentile(boot, 5)), 2),
                 round(float(np.percentile(boot, 95)), 2)],
    }


def _load_cache(name: str) -> pd.DataFrame:
    """data/raw/<name>.csv 캐시를 월별(MS) 인덱스로 로드(없으면 빈 DF)."""
    path = config.RAW_DIR / f"{name}.csv"
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, index_col=0)
    df.index = pd.to_datetime(df.index)
    return df.asfreq("MS")


def _with_cache(name: str, df: pd.DataFrame) -> pd.DataFrame:
    """라이브 결과가 있으면 캐시에 저장, 비어 있으면 캐시에서 로드(graceful)."""
    if not df.empty:
        save_df(df, name)
        return df
    cached = _load_cache(name)
    if not cached.empty:
        print(f"[cache] {name} 라이브 실패 → 캐시 사용.")
    return cached


def _collect_export() -> pd.DataFrame:
    """KATI 라면 수출 수집(실패 시 캐시 fallback)."""
    print("[kati] 라면 월별 수출 수집 중...")
    try:
        exp = kati_export.fetch_ramen_export(from_year=FROM_YEAR, to_year=TO_YEAR)
    except Exception as exc:  # noqa: BLE001
        print(f"[kati] 라이브 수집 실패({exc}).")
        exp = pd.DataFrame()
    exp = _with_cache("kati_ramen_export", exp)
    if exp.empty:
        raise RuntimeError("KATI 수출 데이터를 라이브/캐시 어디서도 얻지 못했습니다.")
    return exp


def _collect_search() -> pd.DataFrame:
    """해외 구글 트렌드 수집(실패/429 시 캐시 fallback) + lead 정렬."""
    print("[trends] 해외 라면 검색트렌드 수집 중...")
    tr = google_trends.fetch_interest_over_time(
        keywords=SEARCH_TERMS, timeframe=f"{FROM_YEAR}-01-01 {TO_YEAR}-12-31", geo="")
    tr = _with_cache("global_ramen_trend", tr)
    if tr.empty:
        return pd.DataFrame()
    tr.index = pd.to_datetime(tr.index)
    tr = tr.asfreq("MS")
    # 검색이 수출을 SEARCH_LEAD_MONTHS개월 선행 → lead 정렬(표준적 feature engineering)
    return tr.shift(SEARCH_LEAD_MONTHS).bfill()


def _collect_price(exp: pd.DataFrame) -> pd.DataFrame:
    """가격 외생변수: KOSIS 라면 CPI(키 있으면) 우선, 없으면 KATI 수출 단가 proxy."""
    print("[price] 가격 외생변수 수집 중...")
    cpi = kr_price.fetch_ramen_cpi(from_year=FROM_YEAR, to_year=TO_YEAR)
    if not cpi.empty:
        save_df(cpi, "ramen_cpi")
        print("[price] KOSIS 라면 소비자물가지수 사용.")
        return cpi
    price = kr_price.export_unit_price(exp)
    if not price.empty:
        save_df(price, "export_unit_price")
        print("[price] KATI 수출 단가(USD/ton) proxy 사용(국내 CPI는 KOSIS 키 발급 시 대체).")
    return price


def _collect_voc() -> tuple[pd.DataFrame, bool]:
    """VoC 월별 감성지표 exog. 실 코퍼스(voc_reviews.csv) 있으면 사용, 없으면 데모 합성."""
    print("[voc] 월별 감성지표 산출 중...")
    path = config.RAW_DIR / "voc_reviews.csv"
    if path.exists():
        corpus, real = sentiment_index.load_corpus(path), True
        print("[voc] 실 리뷰 코퍼스 사용 → 월별 감성지표.")
    else:
        corpus, real = sentiment_index.build_demo_corpus(FROM_YEAR, TO_YEAR), False
        print("[voc] 실 리뷰 코퍼스 없음 → 데모 합성으로 '연결'만 검증(수치 무의미).")
    return sentiment_index.monthly_sentiment(corpus), real


def collect() -> tuple[pd.Series, list[tuple[str, pd.DataFrame, bool]], pd.DataFrame]:
    """타깃(수출) + 외생변수 그룹(검색·가격·환율·기온·이벤트) 수집.

    반환: (y, groups, deterministic_future)
      - groups: 누적 ablation 순서대로 (이름, DataFrame, deterministic?)
      - deterministic_future: 미래값이 확정적인 컬럼(이벤트 더미)의 전체 시계열
        (예측 horizon 구간을 known_future 로 공급하는 데 사용).
    """
    exp = _collect_export()
    y = exp["export_value_kusd"].rename("ramen_export_kusd")
    print(f"[kati] {len(y)}개월 | {y.index.min():%Y-%m} ~ {y.index.max():%Y-%m} "
          f"| 최근 월 수출 ${y.iloc[-1]/1000:.1f}M")

    print("[fx] USD/KRW 환율 수집 중...")
    fx = _with_cache("usdkrw", fx_rate.fetch_usdkrw(FROM_YEAR, TO_YEAR))
    print("[temp] 서울 월평균기온 수집 중...")
    temp = _with_cache("kr_temperature", weather.fetch_kr_temperature(FROM_YEAR, TO_YEAR))
    print("[events] 신상품/바이럴 이벤트 더미 생성 중...")
    # 예측 horizon(다음 해)까지 미리 생성 — 미래값이 확정적이므로 안전.
    viral = events.build_viral_dummy(FROM_YEAR, TO_YEAR + 1)
    save_df(viral, "viral_event")

    groups = [
        ("검색", _collect_search(), False),
        ("가격", _collect_price(exp), False),
        ("환율", fx, False),
        ("기온", temp, False),
        ("신상품/바이럴", viral, True),
    ]
    groups = [(name, df, det) for name, df, det in groups if not df.empty]
    return y, groups, viral


def main() -> None:
    print("=" * 74)
    print(" 라면 실데이터 재평가 — KATI 수출 + 다변량 2단계 exog(검색·가격·환율·기온·이벤트)")
    print("=" * 74)

    y, groups, viral = collect()
    if not groups:
        print("[data] 사용 가능한 외생변수가 없습니다 → 평가 불가.")
        return

    # 전체 결합 후 공통 구간으로 정렬(모든 백테스트가 동일 표본을 쓰도록)
    exog_all = pd.concat([df for _, df, _ in groups], axis=1).asfreq("MS")
    y, exog_all = two_stage.align(y, exog_all)
    det_cols_all = [c for _, df, det in groups if det for c in df.columns]
    print(f"\n[data] 정렬 후 {len(y)}개월 | exog={list(exog_all.columns)}")
    print(f"       (미래값 기지 컬럼=확정적 더미: {det_cols_all})\n")

    print(f"[eval] {HORIZON}개월 horizon · 롤링 백테스트({N_FOLDS}폴드·refit {STEP}개월, 겹치는 오리진)")
    print("       누적 ablation: 검색 → +가격 → +환율 → +기온 → +이벤트 (각 단계 한계효과)\n")

    first_cols = list(groups[0][1].columns)
    # 기준선·통계 모델(검색 그룹 백테스트에서 함께 산출 = 첫 누적 step). SARIMA(exog 없음)·
    # SARIMAX(SARIMA + Stage1 예측 검색 exog)는 검색 베이스 위에서 base 한 번만 계산.
    base = two_stage.evaluate_backtest(
        y, exog_all[first_cols], horizon=HORIZON, n_folds=N_FOLDS, lags=LAGS,
        step=STEP, with_sarima=True, with_sarimax=True)
    print(f"       {'naive':<18}: {base['naive_mape']:.2f}%")
    print(f"       {'SARIMA (통계)':<16}: {base['sarima_mape']:.2f}%   ← 통계 베이스라인(exog 없음)")
    print(f"       {'SARIMAX (통계+검색)':<16}: {base['sarimax_mape']:.2f}%   ← SARIMA + Stage1 예측 검색 exog")
    print(f"       {'no-exog (자기회귀)':<16}: {base['noexog_mape']:.2f}%")

    # 프론트(/api/backtest)·기록용 결과 누적
    bt: dict = {
        "horizon": HORIZON, "n_folds": base["folds"], "step": STEP, "lags": LAGS,
        "n_months": int(len(y)),
        "naive_mape": round(base["naive_mape"], 2),
        "sarima_mape": round(base["sarima_mape"], 2),
        "sarimax_mape": round(base["sarimax_mape"], 2),
        "noexog_mape": round(base["noexog_mape"], 2),
        "steps": [], "probes": [],
    }

    cols: list[str] = []
    prev = base["noexog_mape"]
    last = base
    for name, df, _ in groups:
        cols += list(df.columns)
        step_det = [c for c in det_cols_all if c in cols]
        # 첫 step(검색)은 base와 동일 → 재계산 생략(비용 절감)
        s = base if cols == first_cols else two_stage.evaluate_backtest(
            y, exog_all[cols], horizon=HORIZON, n_folds=N_FOLDS, lags=LAGS,
            deterministic_cols=step_det, step=STEP)
        delta = prev - s["two_stage_mape"]
        label = f"+{name}" if cols != first_cols else name
        # 폴드 분포(개선이 noise인지) — no-exog 대비 승률·표준편차
        fst = _fold_stats(s["fold_mape"]["noexog"], s["fold_mape"]["two_stage"])
        print(f"       {label:<18}: {s['two_stage_mape']:.2f}%   "
              f"한계효과 {delta:+.2f}%p ({'개선' if delta > 0 else '개선 없음'})")
        bt["steps"].append({
            "label": label, "mape": round(s["two_stage_mape"], 2),
            "marginal": round(delta, 2),
            "rmse": round(s["metrics"]["two_stage"]["rmse"], 1),
            "smape": round(s["metrics"]["two_stage"]["smape"], 2),
            "mase": round(s["metrics"]["two_stage"]["mase"], 2),
            "winrate": fst.get("winrate"), "std": fst.get("std"),
        })
        prev = s["two_stage_mape"]
        last = s

    total = base["noexog_mape"] - last["two_stage_mape"]
    bt["total_net"] = round(total, 2)
    bt["oracle_mape"] = round(last["oracle_mape"], 2)
    print(f"\n       → 외생변수 총 순효과(no-exog→전체): {total:+.2f}%p")
    print(f"       (oracle 상한 참고: {last['oracle_mape']:.2f}%)")

    # ── [지표 다양화] SARIMA / SARIMAX / no-exog / 검색 / 전체 의 MAPE 외 지표 ──
    cfg = {"SARIMA": ("sarima", base), "SARIMAX": ("sarimax", base),
           "no-exog": ("noexog", base), "검색": ("two_stage", base),
           "전체": ("two_stage", last)}
    print("\n[지표] (SARIMA / SARIMAX / no-exog / 검색 / 전체)")
    for mk, fmt, unit in [("mape", "{:.2f}", "%"), ("smape", "{:.2f}", "%"),
                          ("rmse", "{:.0f}", " kUSD"), ("mase", "{:.2f}", "")]:
        vals = " / ".join(fmt.format(r["metrics"][m][mk]) for m, r in cfg.values())
        note = "  (<1 = 계절 naive보다 우수)" if mk == "mase" else ""
        print(f"       {mk.upper():<6}: {vals}{unit}{note}")
    bt["metrics"] = {
        name: {k: round(r["metrics"][m][k], 2) for k in ("mape", "rmse", "smape", "mase")}
        for name, (m, r) in cfg.items()
    }

    # ── [per-horizon] 스텝별(h=1/3/6/12) MAPE 열화 ──────────────────────────
    hidx = [h for h in (1, 3, 6, 12) if h <= HORIZON]
    print(f"\n[per-horizon MAPE]  h= {' / '.join(str(h) for h in hidx)}")
    hz = {"noexog": base["horizon_mape"]["noexog"],
          "search": base["horizon_mape"]["two_stage"],
          "full": last["horizon_mape"]["two_stage"]}
    for name, arr in zip(("no-exog", "검색", "전체"), hz.values()):
        cells = " / ".join(f"{arr[h - 1]:.1f}" for h in hidx)
        print(f"       {name:<8}: {cells} %")
    bt["horizon_mape"] = {"horizons": hidx, **hz}

    # ── [유의성] 검색 한계효과(vs no-exog)가 noise인지 ──────────────────────
    sig = _fold_stats(base["fold_mape"]["noexog"], base["fold_mape"]["two_stage"])
    if sig:
        print(f"\n[유의성] 검색 vs no-exog 폴드별 개선: 평균 {sig['mean']:+.2f}%p · "
              f"표준편차 {sig['std']}%p · 승률 {sig['winrate']} · "
              f"부트스트랩 90% CI [{sig['ci90'][0]:+.2f}, {sig['ci90'][1]:+.2f}]%p")
        bt["search_significance"] = sig

    # 누적 순서는 효과를 가리므로, 더미를 '깨끗한 검색 baseline' 위에서 공정 평가(순서 무관).
    if det_cols_all:
        probe_cols = first_cols + det_cols_all
        probe = two_stage.evaluate_backtest(
            y, exog_all[probe_cols], horizon=HORIZON, n_folds=N_FOLDS, lags=LAGS,
            deterministic_cols=det_cols_all, step=STEP)
        pdelta = base["two_stage_mape"] - probe["two_stage_mape"]
        print(f"\n       [probe] 검색+이벤트: {probe['two_stage_mape']:.2f}%   "
              f"이벤트 단독 기여(검색 대비) {pdelta:+.2f}%p "
              f"({'개선' if pdelta > 0 else '개선 없음'})")
        bt["probes"].append({
            "label": "검색+이벤트", "mape": round(probe["two_stage_mape"], 2),
            "delta_vs_search": round(pdelta, 2), "note": "",
        })

    # VoC 감성지표를 Stage1 예측 exog로 연결(검색 baseline 대비 probe). 감성=미래 미지 → stochastic.
    voc_df, voc_real = _collect_voc()
    if not voc_df.empty:
        vy, vex = two_stage.align(
            y, pd.concat([exog_all[first_cols], voc_df], axis=1).asfreq("MS"))
        vs = two_stage.evaluate_backtest(
            vy, vex, horizon=HORIZON, n_folds=N_FOLDS, lags=LAGS, step=STEP)
        vdelta = base["two_stage_mape"] - vs["two_stage_mape"]
        tag = "VoC감성" if voc_real else "VoC감성(데모·합성)"
        print(f"\n       [probe] 검색+{tag}: {vs['two_stage_mape']:.2f}%   "
              f"감성 기여(검색 대비) {vdelta:+.2f}%p "
              f"({'개선' if vdelta > 0 else '개선 없음'})")
        if not voc_real:
            print("       ⚠️ 데모 합성 감성 — 2단계 연결(Stage1 예측→Stage2) 검증용, 수치는 무의미.")
            print("          실 리뷰 코퍼스(data/raw/voc_reviews.csv: date,text) 투입 시 실측 전환.")
        bt["probes"].append({
            "label": f"검색+{tag}", "mape": round(vs["two_stage_mape"], 2),
            "delta_vs_search": round(vdelta, 2),
            "note": "" if voc_real else "데모 합성 — 연결 검증용, 수치 무의미",
        })

    # ablation 결과 저장(/api/backtest가 읽음)
    bt["interval_coverage"] = COVERAGE
    bt_path = config.PROCESSED_DIR / "backtest_kati.json"
    bt_path.write_text(json.dumps(bt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[eval] ablation 결과 저장 → {bt_path}")

    # ── 향후 예측 — '백테스트 승자 배포': 후보(2단계 전체exog · SARIMA · SARIMAX검색) 중
    #    백테스트 MAPE가 가장 낮은 모델로 점예측 + 그 모델의 잔차로 conformal 구간 산출.
    print(f"\n[forecast] 향후 {HORIZON}개월 예측 (백테스트 승자 모델 배포)...")
    future_index = pd.date_range(
        y.index[-1] + pd.offsets.MonthBegin(1), periods=HORIZON, freq="MS")
    known_future = viral.reindex(future_index) if det_cols_all else None

    # 2단계(전체 exog) — 점예측 + Stage1 예측 exog
    fc_ts, exog_future = two_stage.two_stage_forecast(
        y, exog_all, steps=HORIZON, lags=LAGS, known_future=known_future)
    # SARIMA(통계, exog 없음)
    fc_sarima = F.sarima_forecast(y, HORIZON, seasonal_period=LAGS)
    # SARIMAX(통계 + Stage1 예측 검색 exog)
    search_future = two_stage.forecast_exog(exog_all[first_cols], steps=HORIZON, lags=LAGS)
    fc_sarimax = F.sarimax_forecast(
        y, HORIZON, exog=exog_all[first_cols], exog_future=search_future, seasonal_period=LAGS)

    candidates = {  # 이름: (백테스트 MAPE, 잔차[폴드×스텝], 점예측)
        "2단계(전체exog)": (last["two_stage_mape"], last["step_resid"]["two_stage"], fc_ts),
        "SARIMA": (base["sarima_mape"], base["step_resid"]["sarima"], fc_sarima),
        "SARIMAX(검색)": (base["sarimax_mape"], base["step_resid"]["sarimax"], fc_sarimax),
    }
    best = min(candidates, key=lambda k: candidates[k][0])
    best_mape, best_resid, fc = candidates[best]
    fc = fc.rename("forecast")
    print(f"[forecast] 후보 백테스트 MAPE: " +
          " · ".join(f"{k} {v[0]:.2f}%" for k, v in candidates.items()))
    print(f"[forecast] → 배포 모델: '{best}' ({best_mape:.2f}%)")
    bt["deployed_model"] = best
    bt["deployed_mape"] = round(best_mape, 2)

    # conformal 예측구간 — 배포 모델의 백테스트 스텝별 상대잔차로 보정.
    lower, upper = two_stage.conformal_band(best_resid, fc, coverage=COVERAGE)
    out_df = pd.concat([fc, lower, upper], axis=1)
    out = save_df(out_df, "forecast_kati", processed=True)
    save_df(exog_future, "forecast_exog_future", processed=True)
    # ablation 결과에 배포 모델 기록 후 재저장
    bt_path.write_text(json.dumps(bt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[forecast] 저장 완료 → {out}  (점예측 + {int(COVERAGE*100)}% conformal 구간)")
    band = pd.concat([(fc / 1000).round(1).rename("예측($M)"),
                      (lower / 1000).round(1).rename("하한"),
                      (upper / 1000).round(1).rename("상한")], axis=1)
    print(band.to_string())
    print("\n완료. (실 라면 수출 + 검색·가격·환율·기온·이벤트 다변량 — docs/04 참조)")


if __name__ == "__main__":
    main()
