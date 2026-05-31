"""KATI(농식품수출정보) 라면 월별 수출 실데이터 수집기.

소스: 한국농수산식품유통공사 KATI '기간별 실적'(무역통계, 한국무역통계진흥원 제공).
  - 무료·로그인 불필요·월별·장기(2000~현재) → 라면 월별 '실데이터' 타깃으로 적합.
  - 라면 품목코드(agcd) = 16231 (분류별(소)).
  - 엔드포인트: POST /statistics/periodPerformanceExcel.do  (xlsx 반환)
  - 핵심 파라미터: classification=3, products=16231 (이게 없으면 '품목전체'가 나옴)

reverse-engineering 으로 확정한 폼 파라미터를 사용하므로, KATI가 화면/파라미터를 바꾸면
갱신이 필요할 수 있다(자세한 배경: docs/04 참조).
"""
from __future__ import annotations

from io import BytesIO

import pandas as pd
import requests

BASE = "https://www.kati.net"
PAGE_URL = f"{BASE}/statistics/periodPerformance.do"
EXCEL_URL = f"{BASE}/statistics/periodPerformanceExcel.do"
NATION_JSON_URL = f"{BASE}/statistics/listNationJson.do"
RAMEN_AGCD = "16231"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"

# 라면 주요 수출 대상국(2자리 ISO 코드 = KATI nations 값). 전체 목록은 list_nations() 참고.
TOP_NATIONS: dict[str, str] = {
    "US": "미국", "CN": "중국", "NL": "네덜란드", "JP": "일본", "VN": "베트남",
    "MY": "말레이시아", "TW": "대만", "GB": "영국", "TH": "태국", "PH": "필리핀",
}


def fetch_ramen_export(
    from_year: int = 2015,
    to_year: int = 2024,
    from_month: int = 1,
    to_month: int = 12,
    agcd: str = RAMEN_AGCD,
    nations: str | None = None,
    timeout: int = 60,
) -> pd.DataFrame:
    """라면 월별 수출입 실적을 수집해 월별 DataFrame으로 반환.

    nations: 2자리 ISO 국가코드(예: "US","CN"). None이면 국가전체.
        지정 시 nationSearchType=4(국가 모드) + nations=코드 로 해당국만 필터.

    반환: index=월초(MS), 컬럼=
        export_weight_t      수출 중량(t)
        export_value_kusd    수출 금액(천 USD)
        import_weight_t      수입 중량(t)
        import_value_kusd    수입 금액(천 USD)
    """
    session = requests.Session()
    session.headers.update({"User-Agent": UA})
    # 세션 쿠키(jsessionid) 워밍 — KATI는 첫 GET으로 세션을 잡아야 안정적이다.
    session.get(PAGE_URL, timeout=timeout)

    params = {
        "useTodt": "FD",          # 식품
        "productType": "P",        # 품목
        "products": agcd,          # ★ 라면 필터(없으면 품목전체)
        "itemAgCd": agcd,
        "selectedAgcd": agcd,
        "selectedAgName": "라면",
        "classification": "3",     # ★ 분류별(소) 단위 선택
        "nationSearchType": "4",   # 4=국가 모드(nations 없으면 전체, 있으면 해당국)
        "unit": "t",               # 중량 단위 t
        "fromYyyy": str(from_year),
        "fromMm": f"{from_month:02d}",
        "toYyyy": str(to_year),
        "toMm": f"{to_month:02d}",
        "basisYearMonth": f"{to_year}{to_month:02d}",
    }
    if nations:
        params["nations"] = nations    # ★ 국가코드 지정 → 해당국만(없으면 국가전체)
    resp = session.post(EXCEL_URL, data=params, timeout=timeout)
    resp.raise_for_status()
    if not resp.content:
        raise RuntimeError("KATI가 빈 응답을 반환했습니다(파라미터/품목코드/국가코드 확인 필요).")
    return _parse_excel(resp.content)


def list_nations(timeout: int = 30) -> dict[str, str]:
    """KATI 국가코드 전체 목록(2자리 ISO 코드 → 한글명)을 listNationJson.do에서 수집."""
    session = requests.Session()
    session.headers.update({"User-Agent": UA})
    session.get(PAGE_URL, timeout=timeout)
    data = session.post(NATION_JSON_URL, timeout=timeout).json()
    return {n["code"]: n["name"] for n in data.get("nationList", []) if n.get("code")}


def fetch_export_panel(
    nations: dict[str, str] | None = None,
    from_year: int = 2015,
    to_year: int = 2024,
    value_col: str = "export_value_kusd",
    timeout: int = 60,
) -> pd.DataFrame:
    """국가별 라면 월별 수출 패널을 수집 → wide DataFrame[월 × 국가].

    nations: {코드: 표시명}. 기본은 TOP_NATIONS(주요 수출국). 글로벌 다계열 모델
        (multi_series.py)의 실 입력 패널로 사용한다. 일부 국가 수집 실패 시 건너뛴다.
    """
    nations = nations or TOP_NATIONS
    cols: dict[str, pd.Series] = {}
    for code, name in nations.items():
        try:
            df = fetch_ramen_export(from_year=from_year, to_year=to_year,
                                    nations=code, timeout=timeout)
            if not df.empty and value_col in df.columns:
                cols[name] = df[value_col]
        except Exception:  # noqa: BLE001 — 개별 국가 실패는 건너뛴다(부분 패널 허용)
            continue
    if not cols:
        return pd.DataFrame()
    return pd.concat(cols, axis=1).sort_index()


def _parse_excel(content: bytes) -> pd.DataFrame:
    """KATI xlsx(년도는 '합' 행에만, 월행은 01~12)를 월별 tidy DataFrame으로 변환."""
    raw = pd.read_excel(BytesIO(content), header=None)
    # 헤더행(년도/월/...) 위치 탐색
    hdr_idx = raw.index[raw[0].astype(str).str.strip() == "년도"]
    if len(hdr_idx) == 0:
        raise RuntimeError("KATI 응답에서 헤더(년도)를 찾지 못했습니다.")
    body = raw.iloc[hdr_idx[0] + 1:]

    records = []
    year: int | None = None
    for _, r in body.iterrows():
        y_raw, m_raw = r[0], r[1]
        y_str = "" if pd.isna(y_raw) else str(y_raw).strip()
        if y_str[:4].isdigit():
            year = int(float(y_raw))
        m_str = "" if pd.isna(m_raw) else str(m_raw).strip()
        if not m_str.isdigit():          # '합'(연합계) 등은 건너뜀
            continue
        if year is None:
            continue
        records.append(
            {
                "period": pd.Timestamp(year=year, month=int(m_str), day=1),
                "export_weight_t": _num(r[2]),
                "export_value_kusd": _num(r[3]),
                "import_weight_t": _num(r[4]),
                "import_value_kusd": _num(r[5]),
            }
        )
    df = pd.DataFrame(records).set_index("period").sort_index()
    df.index.freq = pd.infer_freq(df.index)
    return df


def _num(v) -> float:
    """쉼표 등이 섞인 값을 float로 변환."""
    if pd.isna(v):
        return float("nan")
    return float(str(v).replace(",", "").strip())
