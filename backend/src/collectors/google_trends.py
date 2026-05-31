"""구글 트렌드 수집기 (pytrends 기반).

⚠️ 주의:
  - pytrends 는 비공식 라이브러리로 2025-04-17 GitHub 아카이브됨(유지보수 종료).
    구글이 내부 API를 바꾸면 수정되지 않으며, 429(Too Many Requests)가 빈번하다.
  - 2025-07 구글이 공식 Trends API(alpha)를 발표했으나 승인된 소수만 사용 가능.
  - 따라서 한국 시장 MVP에서는 '네이버 데이터랩'을 1차 소스로,
    구글 트렌드는 '수출/해외 수요' 외생변수 보조 용도로만 사용 권장.
  - 자세한 내용은 docs/02-open-questions-data-sources.md 참고.
"""
from __future__ import annotations

import pandas as pd


def fetch_interest_over_time(
    keywords: list[str],
    timeframe: str = "today 5-y",
    geo: str = "KR",
    hl: str = "ko",
) -> pd.DataFrame:
    """구글 트렌드 관심도(interest over time)를 DataFrame으로 반환.

    pytrends 미설치 또는 429 발생 시 빈 DataFrame을 반환하고 경고만 출력한다
    (MVP가 네이버 데이터만으로도 동작하도록 graceful degradation).
    """
    try:
        from pytrends.request import TrendReq
    except ImportError:
        print("[google_trends] pytrends 미설치 — 건너뜀. `pip install pytrends`")
        return pd.DataFrame()

    try:
        pytrends = TrendReq(hl=hl, tz=540)  # tz=540 → KST
        # 구글 트렌드는 한 번에 최대 5개 키워드 비교 가능
        pytrends.build_payload(keywords[:5], timeframe=timeframe, geo=geo)
        df = pytrends.interest_over_time()
        if "isPartial" in df.columns:
            df = df.drop(columns=["isPartial"])
        return df
    except Exception as exc:  # noqa: BLE001 - 429 등 네트워크 오류 폭넓게 흡수
        print(f"[google_trends] 수집 실패(429/네트워크 가능): {exc} — 건너뜀.")
        return pd.DataFrame()
