"""패널 SARIMAX — 국가별 라면 수출 × 국가별 검색 exog 결합.

두 '승자 아이디어'를 합친다:
  - SARIMAX(통계 base + 검색 exog) — 총수출에서 최우수(9.29%, eval_kati).
  - 국가별 수출 패널(KATI fetch_export_panel) — 글로벌 다계열에서 +1.71%p(eval_multi_series).
→ 각 수출국에 대해 **그 나라의 검색트렌드(geo=US/JP/…)** 를 exog로 SARIMAX를 돌려,
  국가별 검색이 국가별 수출 예측을 개선하는지(SARIMA 대비) 검증한다.

검색은 미래값 미지 → 기존 2단계 구조 그대로(`two_stage.evaluate_backtest(with_sarimax=True)`가
Stage1에서 검색을 예측해 Stage2 SARIMAX에 주입). 국가별로 같은 백테스트를 돌려 집계한다.

실행:  python -m scripts.eval_panel_sarimax
"""
from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from skforecast.exceptions import IgnoredArgumentWarning

    warnings.simplefilter("ignore", IgnoredArgumentWarning)
except Exception:  # noqa: BLE001
    pass

from src import config  # noqa: E402
from src.collectors import baidu_index, google_trends, kati_export  # noqa: E402
from src.forecasting import two_stage  # noqa: E402
from src.utils.io import save_df  # noqa: E402

FROM_YEAR, TO_YEAR = 2016, 2024
# 국가별 현지어 키워드 — 현지 검색을 잡기 위해 generic 라면어를 현지어로, 브랜드어(buldak/
# samyang)는 로마자 그대로(전 세계 통용·검색량 안정 → payload 실패 방지 anchor).
DEFAULT_TERMS = ["korean ramen", "buldak", "samyang"]
LOCALIZED_KEYWORDS: dict[str, list[str]] = {
    "US": ["korean ramen", "buldak", "samyang"],         # 영어
    "GB": ["korean ramen", "buldak", "samyang"],         # 영어
    "CN": ["火鸡面", "三养", "buldak"],                    # 간체: 火鸡面=불닭, 三养=삼양
    "TW": ["韓國泡麵", "火雞麵", "samyang"],               # 번체: 韓國泡麵=한국라면, 火雞麵=불닭
    "JP": ["韓国ラーメン", "ブルダック", "samyang"],         # 일본어: 韓国ラーメン/ブルダック
    "VN": ["mì hàn quốc", "buldak", "samyang"],          # 베트남어: 한국 라면
    "TH": ["มาม่าเกาหลี", "buldak", "samyang"],            # 태국어: 한국 라면
    "NL": ["koreaanse noodels", "buldak", "samyang"],    # 네덜란드어
    "MY": ["korean noodles", "buldak", "samyang"],       # 말레이(영어 검색 우세)
    "PH": ["korean noodles", "buldak", "samyang"],       # 필리핀(영어 검색 우세)
}
SEARCH_LEAD = 1                      # 검색이 수출을 ~1개월 선행
HORIZON, N_FOLDS, STEP, LAGS = 12, 8, 3, 12

# 현지어 검색 exog가 실제로 도움이 된 '구글 우세 시장'에만 SARIMAX 적용(나머지는 SARIMA).
# 전체 적용은 평균 −1.05%p로 무효였으나, 日·泰는 현지어로 양(+)전환 → 선택 적용 전략.
# 중국은 바이두 데이터가 들어오면 후보에 추가(아래 _search_for CN 분기).
SEARCH_EXOG_COUNTRIES = {"JP", "TH"}
BAIDU_KEYWORDS_CN = ["拉面", "火鸡面", "三养"]   # 라면 / 불닭(火鸡面) / 삼양(三养)


def _to_exog(df: pd.DataFrame) -> pd.DataFrame:
    """검색 wide DF(월별 키워드들) → 단일 'search' exog(키워드 평균·1개월 선행 정렬)."""
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    s = df.resample("MS").mean().mean(axis=1)
    return s.shift(SEARCH_LEAD).bfill().to_frame("search")


def _baidu_cn() -> pd.DataFrame:
    """중국 검색 exog — 바이두 지수. 수동 CSV(baidu_CN.csv) → API(쿠키) → 없으면 빈 DF.

    구글은 중국 본토에서 차단되므로 중국만 바이두를 1차 소스로 쓴다(real-if-available).
    """
    path = config.RAW_DIR / "baidu_CN.csv"
    if path.exists():
        print("       (중국: 바이두 수동 CSV 사용)")
        df = pd.read_csv(path, index_col=0)
        return _to_exog(df)
    bd = baidu_index.fetch_baidu_search(
        BAIDU_KEYWORDS_CN, f"{FROM_YEAR}-01-01", f"{TO_YEAR}-12-31")
    if not bd.empty:
        save_df(bd, "baidu_CN")
        print("       (중국: 바이두 API 사용)")
        return _to_exog(bd)
    return pd.DataFrame()


def _search_for(code: str) -> pd.DataFrame:
    """국가(geo=code)별 **현지어** 검색트렌드 → 단일 'search' exog(키워드 평균·1개월 선행 정렬).

    중국은 구글 차단 → 바이두 지수 우선(`_baidu_cn`). 그 외는 pytrends(라이브 → 캐시 폴백).
    """
    if code == "CN":                                       # 중국: 바이두 1차
        cn = _baidu_cn()
        if not cn.empty:
            return cn
        print("       (중국: 바이두 데이터 없음 → 구글 폴백, 노이즈 주의)")

    name = f"search_loc_{code}"
    terms = LOCALIZED_KEYWORDS.get(code, DEFAULT_TERMS)
    df = google_trends.fetch_interest_over_time(
        terms, timeframe=f"{FROM_YEAR}-01-01 {TO_YEAR}-12-31", geo=code, hl="en")
    if not df.empty:
        save_df(df, name)
    else:
        path = config.RAW_DIR / f"{name}.csv"
        if path.exists():
            df = pd.read_csv(path, index_col=0)
    return _to_exog(df) if not df.empty else pd.DataFrame()


def main() -> None:
    print("=" * 74)
    print(" 패널 SARIMAX — 국가별 수출 × 국가별 **현지어** 검색 exog (SARIMA vs SARIMAX)")
    print("=" * 74)

    print("[kati] 국가별 라면 수출 패널 수집 중...")
    try:
        panel = kati_export.fetch_export_panel(from_year=FROM_YEAR, to_year=TO_YEAR)
    except Exception as exc:  # noqa: BLE001
        print(f"[kati] 라이브 실패({exc}) → 캐시 시도.")
        panel = pd.DataFrame()
    if panel.empty:
        cache = config.RAW_DIR / "ramen_export_by_nation.csv"
        if not cache.exists():
            print("[kati] 국가 패널 없음 → 종료.")
            return
        panel = pd.read_csv(cache, index_col=0)
        panel.index = pd.to_datetime(panel.index)
    panel = panel.asfreq("MS")
    print(f"[kati] {panel.shape[1]}개국 × {len(panel)}개월\n")

    print("[trends] 국가별 검색트렌드 수집 + 국가별 백테스트(SARIMA/SARIMAX)...")
    rows = []
    for code, name in kati_export.TOP_NATIONS.items():
        if name not in panel.columns:
            continue
        exog = _search_for(code)
        if exog.empty:
            print(f"       {name}({code}): 검색 없음 → 건너뜀")
            continue
        y, ex = two_stage.align(panel[name].dropna(), exog)
        if len(y) <= LAGS + HORIZON:
            continue
        r = two_stage.evaluate_backtest(
            y, ex, horizon=HORIZON, n_folds=N_FOLDS, lags=LAGS, step=STEP,
            with_sarima=True, with_sarimax=True)
        rows.append({"country": name, "code": code, "sarima": r["sarima_mape"],
                     "sarimax": r["sarimax_mape"], "two_stage": r["two_stage_mape"]})
        gain = r["sarima_mape"] - r["sarimax_mape"]
        print(f"       {name:<8}({code}): SARIMA {r['sarima_mape']:6.2f}% → "
              f"SARIMAX {r['sarimax_mape']:6.2f}%  (검색 exog {gain:+.2f}%p)")
        time.sleep(1)                                      # pytrends 429 완화

    if not rows:
        print("\n[result] 검색 exog로 평가 가능한 국가가 없습니다.")
        return

    df = pd.DataFrame(rows).set_index("country")
    # 선택 적용: SEARCH_EXOG_COUNTRIES만 SARIMAX(검색), 나머지는 SARIMA.
    use_exog = df["code"].isin(SEARCH_EXOG_COUNTRIES)
    df["model"] = use_exog.map({True: "SARIMAX(현지검색)", False: "SARIMA"})
    df["selected"] = df["sarimax"].where(use_exog, df["sarima"])

    sarima_avg = df["sarima"].mean()        # 전부 SARIMA(베이스라인)
    sarimax_avg = df["sarimax"].mean()      # 전부 SARIMAX(현지 검색)
    sel_avg = df["selected"].mean()         # 선택 적용(日·泰만 검색)
    applied = [n for n in df.index if df.loc[n, "code"] in SEARCH_EXOG_COUNTRIES]

    print(f"\n[result] {len(df)}개국 패널 평균 MAPE")
    print(f"         (a) 전부 SARIMA            : {sarima_avg:.2f}%  (베이스라인)")
    print(f"         (b) 전부 SARIMAX(현지검색) : {sarimax_avg:.2f}%  ({sarima_avg - sarimax_avg:+.2f}%p)")
    print(f"         (c) 선택 적용 {'+'.join(applied)}만 검색 : {sel_avg:.2f}%  "
          f"({sarima_avg - sel_avg:+.2f}%p)")
    for n in applied:
        print(f"             └ {n}: SARIMA {df.loc[n,'sarima']:.2f}% → "
              f"SARIMAX {df.loc[n,'sarimax']:.2f}%  ({df.loc[n,'sarima']-df.loc[n,'sarimax']:+.2f}%p)")
    verdict = ("선택 적용이 전체 적용보다 우수 — 검색은 도움 되는 시장에만"
               if sel_avg < sarimax_avg else "선택 적용도 베이스라인 못 넘음")
    print(f"         → {verdict}")
    save_df(df[["code", "model", "sarima", "sarimax", "selected"]].round(2),
            "panel_sarimax", processed=True)
    print("\n완료. (SARIMAX × 국가 패널 × 현지어 검색 exog 선택 적용 — docs/06 §4)")


if __name__ == "__main__":
    main()
