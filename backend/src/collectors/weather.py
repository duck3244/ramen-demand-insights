"""기온 외생변수 수집기.

소스: Open-Meteo Historical Weather API (https://open-meteo.com) — 무료·키 불필요.
  - 라면(특히 국물라면)은 겨울철 수요가 높다 → 월평균 기온은 계절 수요 신호 후보.
  - 타깃이 '수출'이라 직접 연관은 약하나, 다변량 exog 한계효과 검증용으로 포함한다.
  - 서울(대표 지점) 일별 평균기온을 월평균으로 집계.
  - 네트워크 실패 시 빈 DataFrame 반환(graceful degradation) → 호출부에서 캐시로 대체.

배경: docs/00-project-status.md §2 P1(기온·겨울 수요) 참고.
"""
from __future__ import annotations

import pandas as pd
import requests

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
# 서울(대표 관측 지점)
SEOUL_LAT, SEOUL_LON = 37.5665, 126.9780


def fetch_kr_temperature(
    from_year: int = 2014,
    to_year: int = 2024,
    lat: float = SEOUL_LAT,
    lon: float = SEOUL_LON,
    timeout: int = 30,
) -> pd.DataFrame:
    """서울 월평균 기온(°C)을 DataFrame으로 반환.

    반환: index=월초(MS), 컬럼=[temp_c]
    네트워크/파싱 오류 시 빈 DataFrame(경고만 출력).
    """
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": f"{from_year}-01-01",
        "end_date": f"{to_year}-12-31",
        "daily": "temperature_2m_mean",
        "timezone": "Asia/Seoul",
    }
    try:
        resp = requests.get(ARCHIVE_URL, params=params, timeout=timeout)
        resp.raise_for_status()
        daily = resp.json().get("daily", {})
    except Exception as exc:  # noqa: BLE001 - 네트워크/JSON 오류 폭넓게 흡수
        print(f"[weather] 기온 수집 실패: {exc} — 건너뜀.")
        return pd.DataFrame()

    times, temps = daily.get("time", []), daily.get("temperature_2m_mean", [])
    if not times or not temps:
        print("[weather] 기온 응답에 데이터 없음 — 건너뜀.")
        return pd.DataFrame()

    s = pd.Series(temps, index=pd.to_datetime(times)).sort_index()
    monthly = s.resample("MS").mean()             # 일별 → 월평균
    return monthly.rename("temp_c").to_frame()
