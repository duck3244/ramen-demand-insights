"""바이두 지수(百度指数) 수집기 — 중국 본토 검색 신호.

배경: 구글이 중국 본토에서 차단돼 Google Trends가 중국 검색을 반영하지 못한다
  (`eval_panel_sarimax`에서 중국이 검색 exog로 오히려 악화한 근본 원인). 중국의 실 검색
  수요는 바이두 지수가 담는다.

⚠️ 접근 제약(실측 확인):
  - 비공식 API + **로그인 쿠키 필수**: `index.baidu.com`의 데이터 API는 인증 쿠키(BDUSS 포함)가
    없으면 `status 10018`(이상 접근 차단)을 반환한다. → `config.BAIDU_COOKIE`(.env `BAIDU_COOKIE`)에
    index.baidu.com 로그인 후 브라우저 Cookie 헤더 전체를 넣어야 한다.
  - 지수 값은 **암호화**돼 있어 ptbk 키로 복호화해야 한다(`_decrypt`).
  - 쿠키 없음/실패 시 **빈 DataFrame**(graceful). 수동 대안: index.baidu.com에서 CSV로 내려받아
    `data/raw/baidu_<코드>.csv`(date,value)로 투입 → `eval_panel_sarimax`가 real-if-available로 사용.
"""
from __future__ import annotations

import json

import pandas as pd
import requests

from src import config

BASE = "https://index.baidu.com"
INDEX_URL = f"{BASE}/api/SearchApi/index"
PTBK_URL = f"{BASE}/Interface/ptbk"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"


def _decrypt(ptbk: str, data: str) -> str:
    """바이두 지수 암호화 값 복호화 — ptbk 앞 절반=원문자, 뒤 절반=치환표."""
    n = len(ptbk) // 2
    table = {ptbk[i]: ptbk[n + i] for i in range(n)}
    return "".join(table.get(ch, ch) for ch in data)


def fetch_baidu_index(
    keyword: str,
    start_date: str,
    end_date: str,
    cookie: str | None = None,
    timeout: int = 30,
) -> pd.DataFrame:
    """바이두 지수(검색 관심도)를 월별 DataFrame[월 × keyword]으로 반환.

    cookie 없음/차단/실패 시 빈 DataFrame을 반환한다(graceful — 호출부가 폴백하도록).
    """
    cookie = cookie or config.BAIDU_COOKIE
    if not cookie:
        print("[baidu] BAIDU_COOKIE 미설정 — 건너뜀(수동: data/raw/baidu_<코드>.csv).")
        return pd.DataFrame()

    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Referer": f"{BASE}/", "Cookie": cookie})
    try:
        word = json.dumps([[{"name": keyword, "wordType": 1}]], ensure_ascii=False)
        r = session.get(INDEX_URL, params={
            "area": 0, "word": word, "startDate": start_date, "endDate": end_date},
            timeout=timeout)
        j = r.json()
        if j.get("status") != 0:
            print(f"[baidu] API status={j.get('status')} ({j.get('message','')[:30]}) "
                  "— 쿠키/권한 확인.")
            return pd.DataFrame()
        enc = j["data"]["userIndexes"][0]["all"]["data"]
        uniqid = j["data"]["uniqid"]
        ptbk = session.get(PTBK_URL, params={"uniqid": uniqid}, timeout=timeout).json()["data"]
        vals = _decrypt(ptbk, enc).split(",")
        idx = pd.date_range(start_date, end_date, freq="D")[:len(vals)]
        ser = pd.to_numeric(pd.Series(vals[:len(idx)], index=idx), errors="coerce")
        return ser.resample("MS").mean().to_frame(keyword)
    except Exception as exc:  # noqa: BLE001 — 차단/스키마 변동/네트워크 폭넓게 흡수
        print(f"[baidu] 수집 실패: {exc} — 건너뜀.")
        return pd.DataFrame()


def fetch_baidu_search(
    keywords: list[str],
    start_date: str,
    end_date: str,
    cookie: str | None = None,
) -> pd.DataFrame:
    """여러 키워드의 바이두 지수를 모아 wide DataFrame[월 × 키워드]으로 반환(가능한 것만)."""
    cols = {}
    for kw in keywords:
        df = fetch_baidu_index(kw, start_date, end_date, cookie=cookie)
        if not df.empty:
            cols[kw] = df[kw]
    return pd.concat(cols, axis=1) if cols else pd.DataFrame()
