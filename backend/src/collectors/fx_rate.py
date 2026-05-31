"""환율(USD/KRW) 외생변수 수집기.

소스: Frankfurter API (https://www.frankfurter.app) — ECB 기준환율 기반, 무료·키 불필요.
  - 원화 약세(USD/KRW↑)는 한국 라면 수출 가격경쟁력·수출금액에 영향 → 수출 선행/동행 지표 후보.
  - 영업일 단위 일별을 월평균으로 집계해 월별 외생변수로 만든다.
  - 네트워크 실패 시 빈 DataFrame 반환(graceful degradation) → 호출부에서 캐시로 대체.

배경: docs/04-monthly-data-sources.md(가격·수출지표 외생변수) 참고.
"""
from __future__ import annotations

import pandas as pd
import requests

FRANKFURTER_URL = "https://api.frankfurter.app"


def fetch_usdkrw(
    from_year: int = 2014,
    to_year: int = 2024,
    timeout: int = 30,
) -> pd.DataFrame:
    """USD/KRW 월평균 환율을 DataFrame으로 반환.

    반환: index=월초(MS), 컬럼=[usdkrw]
    네트워크/파싱 오류 시 빈 DataFrame(경고만 출력).
    """
    url = f"{FRANKFURTER_URL}/{from_year}-01-01..{to_year}-12-31"
    try:
        resp = requests.get(url, params={"from": "USD", "to": "KRW"}, timeout=timeout)
        resp.raise_for_status()
        rates = resp.json().get("rates", {})
    except Exception as exc:  # noqa: BLE001 - 네트워크/JSON 오류 폭넓게 흡수
        print(f"[fx_rate] USD/KRW 수집 실패: {exc} — 건너뜀.")
        return pd.DataFrame()

    if not rates:
        print("[fx_rate] USD/KRW 응답에 데이터 없음 — 건너뜀.")
        return pd.DataFrame()

    daily = pd.Series(
        {pd.Timestamp(day): vals["KRW"] for day, vals in rates.items() if "KRW" in vals}
    ).sort_index()
    monthly = daily.resample("MS").mean()         # 일별(영업일) → 월평균
    return monthly.rename("usdkrw").to_frame()
