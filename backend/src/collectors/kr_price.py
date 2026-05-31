"""라면 가격 외생변수 수집기.

두 가지 가격 신호를 제공한다.

1) 국내 소비자물가지수(CPI) — 통계청 KOSIS OpenAPI (월별·무료·장기, 키 필요)
   - 소스: KOSIS 소비자물가지수 '품목별' 통계표의 '라면' 품목.
   - 무료지만 kosis.kr/openapi 에서 apiKey 발급이 필요하다(google_trends 처럼
     키/쿼터 제약이 있어 phase 2 활성화). 키가 없으면 빈 DataFrame을 반환하고
     경고만 출력한다(graceful degradation) → eval 은 수출 단가 proxy로 대체한다.
   - tblId/itmId/objL1(라면 품목코드)는 KOSIS 통계표마다 다르므로 기본값을 두되,
     실제 값은 kosis.kr 통계표 메타에서 확인 후 교체한다(아래 상수 주석 참고).

2) 수출 단가(USD/ton) — KATI 실데이터에서 도출(키 불필요, 즉시 사용 가능)
   - export_value_kusd*1000 / export_weight_t = 평균 수출 단가.
   - 국내 CPI를 못 받는 동안에도 쓸 수 있는 '실데이터 기반' 가격지표이며,
     수출 가격/믹스 변동을 담는다(docs/04 §가격·수출지표 외생변수).

배경: docs/04-monthly-data-sources.md, docs/02-open-questions-data-sources.md 참고.
"""
from __future__ import annotations

import pandas as pd
import requests

from src import config

# --- KOSIS OpenAPI ---
KOSIS_URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"
# 소비자물가지수(품목별) 통계표. 통계표 개편 시 변경될 수 있으므로 메타에서 확인 권장.
KOSIS_ORG_ID = "101"          # 통계청
KOSIS_TBL_ID = "DT_1J22042"   # 소비자물가지수 품목별
KOSIS_ITM_ID = "T+"           # 지수(2020=100)
KOSIS_RAMEN_OBJ_L1 = "0010402"  # ★ '라면' 품목코드 — KOSIS 통계표 메타에서 확인 후 교체


def fetch_ramen_cpi(
    from_year: int = 2014,
    to_year: int = 2024,
    api_key: str | None = None,
    tbl_id: str = KOSIS_TBL_ID,
    itm_id: str = KOSIS_ITM_ID,
    obj_l1: str = KOSIS_RAMEN_OBJ_L1,
    timeout: int = 30,
) -> pd.DataFrame:
    """통계청 KOSIS 라면 소비자물가지수(월별)를 DataFrame으로 반환.

    반환: index=월초(MS), 컬럼=[ramen_cpi]
    키 미설정/네트워크 오류 시 빈 DataFrame 반환(경고만 출력) → 호출부에서 대체.
    """
    key = api_key or config.KOSIS_API_KEY
    if not key:
        print("[kr_price] KOSIS_API_KEY 미설정 — CPI 수집 건너뜀(수출 단가 proxy 사용).")
        return pd.DataFrame()

    params = {
        "method": "getList",
        "apiKey": key,
        "orgId": KOSIS_ORG_ID,
        "tblId": tbl_id,
        "itmId": itm_id,
        "objL1": obj_l1,
        "prdSe": "M",                         # 월별
        "startPrdDe": f"{from_year}01",
        "endPrdDe": f"{to_year}12",
        "format": "json",
        "jsonVrb": "Y",
    }
    try:
        resp = requests.get(KOSIS_URL, params=params, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001 - 네트워크/JSON 오류 폭넓게 흡수
        print(f"[kr_price] KOSIS 수집 실패: {exc} — 건너뜀.")
        return pd.DataFrame()

    # KOSIS 오류는 {"err":..,"errMsg":..} 형태의 dict로 온다.
    if isinstance(payload, dict):
        print(f"[kr_price] KOSIS 오류 응답: {payload.get('errMsg', payload)} — 건너뜀.")
        return pd.DataFrame()
    return _parse_kosis(payload)


def _parse_kosis(rows: list[dict]) -> pd.DataFrame:
    """KOSIS getList 응답(레코드 리스트)을 월별 tidy DataFrame으로 변환.

    각 레코드: PRD_DE='YYYYMM', DT=값(지수). 그 외 메타(ITM_NM 등)는 무시.
    """
    records = []
    for r in rows:
        prd = str(r.get("PRD_DE", "")).strip()
        dt = r.get("DT")
        if len(prd) != 6 or not prd.isdigit() or dt in (None, ""):
            continue
        records.append(
            {
                "period": pd.Timestamp(year=int(prd[:4]), month=int(prd[4:6]), day=1),
                "ramen_cpi": float(str(dt).replace(",", "")),
            }
        )
    if not records:
        print("[kr_price] KOSIS 응답에 유효 레코드 없음 — 건너뜀.")
        return pd.DataFrame()
    df = pd.DataFrame(records).set_index("period").sort_index()
    return df[~df.index.duplicated(keep="last")].asfreq("MS")


def export_unit_price(kati_df: pd.DataFrame) -> pd.DataFrame:
    """KATI 수출 실데이터에서 평균 수출 단가(USD/ton)를 도출.

    단가 = export_value_kusd * 1000 / export_weight_t.
    국내 CPI(KOSIS 키)를 못 받는 동안에도 쓸 수 있는 실데이터 기반 가격지표.
    반환: index=월초(MS), 컬럼=[export_unit_price_usd_per_t]
    """
    if kati_df is None or kati_df.empty:
        return pd.DataFrame()
    weight = kati_df["export_weight_t"].replace(0, pd.NA)
    price = (kati_df["export_value_kusd"] * 1000.0 / weight).astype(float)
    out = price.rename("export_unit_price_usd_per_t").to_frame()
    return out.ffill().bfill()
